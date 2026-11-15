from decimal import Decimal

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

PAYU_URLS = {
	"sandbox": "https://secure.snd.payu.com",
	"production": "https://secure.payu.com",
}


class PayUClient:
	def __init__(self):
		env = settings.PAYU["ENV"]
		if env not in PAYU_URLS:
			raise ImproperlyConfigured(f"PAYU_ENV musi być 'sandbox' albo 'production', jest {env!r}")
		self.base_url = PAYU_URLS[env]
		self.client_id = settings.PAYU["CLIENT_ID"]
		self.client_secret = settings.PAYU["CLIENT_SECRET"]
		self.pos_id = settings.PAYU["POS_ID"]

	def get_token(self):
		r = requests.post(
			f"{self.base_url}/pl/standard/user/oauth/authorize",
			data={
				"grant_type": "client_credentials",
				"client_id": self.client_id,
				"client_secret": self.client_secret,
			},
			timeout=5,
		)
		r.raise_for_status()
		return r.json()["access_token"]

	def create_order(self, *, kwota, opis, email, notify_url, continue_url, customer_ip=None):
		token = self.get_token()
		grosze = int((Decimal(kwota) * 100).quantize(Decimal("1")))

		data = {
			"notifyUrl": notify_url,
			"continueUrl": continue_url,
			"customerIp": customer_ip or "127.0.0.1",
			"merchantPosId": self.pos_id,
			"description": opis,
			"currencyCode": "PLN",
			"totalAmount": grosze,
			"buyer": {
				"email": email,
			},
			"products": [
				{
					"name": opis,
					"unitPrice": grosze,
					"quantity": 1,
				}
			],
		}

		r = requests.post(
			f"{self.base_url}/api/v2_1/orders",
			json=data,
			headers={
				"Authorization": f"Bearer {token}",
				"Content-Type": "application/json",
				"Accept": "application/json",
			},
			allow_redirects=False,
			timeout=5,
		)

		r.raise_for_status()
		return r.json()

	def get_order(self, order_id):
		token = self.get_token()

		r = requests.get(
			f"{self.base_url}/api/v2_1/orders/{order_id}",
			headers={
				"Authorization": f"Bearer {token}",
				"Accept": "application/json",
			},
			timeout=5,
		)

		r.raise_for_status()
		return r.json()
