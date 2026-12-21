from decimal import Decimal

import requests
from django.core.exceptions import ImproperlyConfigured

PAYU_URLS = {
	"sandbox": "https://secure.snd.payu.com",
	"production": "https://secure.payu.com",
}


class BladPayU(Exception):
	"""PayU odpowiedziało, ale nie potwierdziło operacji (status.statusCode różny od SUCCESS)."""


def _sprawdz_status(dane, operacja):
	kod = ((dane or {}).get("status") or {}).get("statusCode")
	if kod != "SUCCESS":
		opis = ((dane or {}).get("status") or {}).get("statusDesc") or ""
		raise BladPayU(f"{operacja}: PayU zwróciło {kod!r} {opis}".strip())
	return dane


class PayUClient:
	def __init__(self):
		from .konfiguracja import payu

		konf = payu()
		env = konf["ENV"]
		if env not in PAYU_URLS:
			raise ImproperlyConfigured(f"Środowisko PayU musi być 'sandbox' albo 'production', jest {env!r}")
		self.base_url = PAYU_URLS[env]
		self.client_id = konf["CLIENT_ID"]
		self.client_secret = konf["CLIENT_SECRET"]
		self.pos_id = konf["POS_ID"]
		self._token = None

	def get_token(self):
		if self._token:
			return self._token
		r = requests.post(
			f"{self.base_url}/pl/standard/user/oauth/authorize",
			data={
				"grant_type": "client_credentials",
				"client_id": self.client_id,
				"client_secret": self.client_secret,
			},
			timeout=10,
		)
		r.raise_for_status()
		self._token = r.json()["access_token"]
		return self._token

	def _naglowki(self):
		return {
			"Authorization": f"Bearer {self.get_token()}",
			"Content-Type": "application/json",
			"Accept": "application/json",
		}

	def create_order(self, *, kwota, opis, email, notify_url, continue_url, customer_ip=None,
					ext_order_id=None, imie=None, nazwisko=None, telefon=None):
		grosze = int((Decimal(kwota) * 100).quantize(Decimal("1")))

		buyer = {"email": email, "language": "pl"}
		if imie:
			buyer["firstName"] = imie
		if nazwisko:
			buyer["lastName"] = nazwisko
		if telefon:
			buyer["phone"] = telefon

		data = {
			"notifyUrl": notify_url,
			"continueUrl": continue_url,
			"customerIp": customer_ip or "127.0.0.1",
			"merchantPosId": self.pos_id,
			"description": opis[:4000],
			"currencyCode": "PLN",
			"totalAmount": grosze,
			"buyer": buyer,
			"products": [
				{
					"name": opis[:255],
					"unitPrice": grosze,
					"quantity": 1,
				}
			],
		}
		if ext_order_id:
			data["extOrderId"] = ext_order_id

		# PayU odpowiada 302 z JSON-em (redirectUri), więc bez podążania za przekierowaniem
		r = requests.post(
			f"{self.base_url}/api/v2_1/orders",
			json=data,
			headers=self._naglowki(),
			allow_redirects=False,
			timeout=10,
		)
		r.raise_for_status()
		dane = _sprawdz_status(r.json(), "założenie zamówienia")
		if not dane.get("orderId") or not dane.get("redirectUri"):
			raise BladPayU("założenie zamówienia: brak orderId lub redirectUri w odpowiedzi")
		return dane

	def get_order(self, order_id):
		r = requests.get(
			f"{self.base_url}/api/v2_1/orders/{order_id}",
			headers=self._naglowki(),
			timeout=10,
		)
		r.raise_for_status()
		dane = r.json()
		if not (dane.get("orders") or []):
			raise BladPayU(f"zamówienie {order_id}: brak danych w odpowiedzi")
		return dane

	def cancel_order(self, order_id):
		"""Anuluje zamówienie, którego uczestnik jeszcze nie opłacił."""
		r = requests.delete(
			f"{self.base_url}/api/v2_1/orders/{order_id}",
			headers=self._naglowki(),
			timeout=10,
		)
		r.raise_for_status()
		return _sprawdz_status(r.json(), "anulowanie zamówienia")

	def capture_order(self, order_id):
		"""Odbiór płatności WAITING_FOR_CONFIRMATION (gdy punkt nie ma autoodbioru)."""
		r = requests.put(
			f"{self.base_url}/api/v2_1/orders/{order_id}/status",
			json={"orderId": order_id, "orderStatus": "COMPLETED"},
			headers=self._naglowki(),
			timeout=10,
		)
		r.raise_for_status()
		return _sprawdz_status(r.json(), "odbiór płatności")
