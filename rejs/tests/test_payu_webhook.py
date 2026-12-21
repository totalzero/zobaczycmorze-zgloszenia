"""Webhook PayU (K1, W5, W6).

Podpis liczony tak jak robi to PayU: skrót(treść + drugi klucz), nagłówek
OpenPayu-Signature: sender=checkout;signature=…;algorithm=MD5;content=DOCUMENT.
"""
import hashlib
import json
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.core import mail
from django.test import Client, TestCase, override_settings

from rejs.models import PlatnoscPayU, Wplata, Zgloszenie
from rejs.payu_verify import oblicz_podpis
from rejs.tests.fabryki import utworz_rejs, utworz_zgloszenie

KLUCZ = "sekretny-drugi-klucz"
URL = "/payu/webhook/"


def payu_settings(klucz):
	return override_settings(PAYU={**settings.PAYU, "WEBHOOK_SECRET": klucz})


def podpisz(body: bytes, klucz=KLUCZ, algorytm="MD5", nazwa=None):
	nazwa = nazwa or {"MD5": "md5", "SHA-256": "sha256", "SHA256": "sha256"}[algorytm]
	podpis = hashlib.new(nazwa, body + klucz.encode()).hexdigest()
	return f"sender=checkout;signature={podpis};algorithm={algorytm};content=DOCUMENT"


@payu_settings(KLUCZ)
class PayUWebhookTests(TestCase):
	def setUp(self):
		self.client = Client(enforce_csrf_checks=True)
		self.rejs = utworz_rejs()
		self.zgloszenie = utworz_zgloszenie(
			self.rejs, status=Zgloszenie.STATUS_ZAKWALIFIKOWANY
		)
		self.platnosc = PlatnoscPayU.objects.create(
			zgloszenie=self.zgloszenie,
			typ="zaliczka",
			kwota=Decimal("500.00"),
			payu_order_id="LDLW5N7MF4140324GUEST000P01",
			status=PlatnoscPayU.STATUS_PENDING,
		)
		mail.outbox.clear()

	def body(self, status="COMPLETED", **order):
		dane = {
			"orderId": "LDLW5N7MF4140324GUEST000P01",
			"status": status,
			"totalAmount": "50000",
			"currencyCode": "PLN",
		}
		dane.update(order)
		return json.dumps({"order": dane}, separators=(",", ":")).encode()

	def wyslij(self, body, naglowek="auto", **extra):
		if naglowek == "auto":
			naglowek = podpisz(body)
		if naglowek is not None:
			extra["HTTP_OPENPAYU_SIGNATURE"] = naglowek
		return self.client.post(URL, data=body, content_type="application/json", **extra)

	def wplaty(self):
		return Wplata.objects.filter(zgloszenie=self.zgloszenie, rodzaj=Wplata.RODZAJ_PAYU)

	# --- podpis ---

	def test_staly_przyklad_md5(self):
		"""Wartość wpisana na sztywno (policzona md5sum poza kodem aplikacji)."""
		body = (
			b'{"order":{"orderId":"LDLW5N7MF4140324GUEST000P01","status":"COMPLETED",'
			b'"totalAmount":"50000","currencyCode":"PLN"}}'
		)
		self.assertEqual(oblicz_podpis(body, KLUCZ, "MD5"), "01823df53697f56fa17114b337dbc169")
		self.assertEqual(
			oblicz_podpis(body, KLUCZ, "SHA-256"),
			"52e6c1927f3cba36681fe9a7082b3c1a4409c7f4e0d6d22102dbeeb1f0d47d31",
		)
		naglowek = (
			"sender=checkout; signature=01823df53697f56fa17114b337dbc169; "
			"algorithm=MD5; content=DOCUMENT"
		)
		response = self.wyslij(body, naglowek)
		self.assertEqual(response.status_code, 200)
		self.assertEqual(self.wplaty().count(), 1)

	def test_completed_md5_tworzy_wplate_i_mail(self):
		response = self.wyslij(self.body())
		self.assertEqual(response.status_code, 200)
		self.platnosc.refresh_from_db()
		self.assertEqual(self.platnosc.status, PlatnoscPayU.STATUS_COMPLETED)
		self.assertEqual(self.wplaty().count(), 1)
		self.assertEqual(self.wplaty().get().kwota, Decimal("500.00"))
		self.assertEqual(len(mail.outbox), 1)
		self.assertEqual(mail.outbox[0].to, ["jan@example.com"])

	def test_completed_sha256(self):
		body = self.body()
		response = self.wyslij(body, podpisz(body, algorytm="SHA-256"))
		self.assertEqual(response.status_code, 200)
		self.assertEqual(self.wplaty().count(), 1)

	def test_brak_naglowka_403(self):
		self.assertEqual(self.wyslij(self.body(), None).status_code, 403)
		self.assertEqual(self.wplaty().count(), 0)

	def test_zly_podpis_403(self):
		body = self.body()
		self.assertEqual(self.wyslij(body, podpisz(body, klucz="inny")).status_code, 403)
		self.assertEqual(self.wplaty().count(), 0)

	def test_stary_format_hmac_odrzucony(self):
		import hmac
		body = self.body()
		sig = hmac.new(KLUCZ.encode(), body, hashlib.sha256).hexdigest()
		response = self.wyslij(body, f"sender=payu;signature=sha256={sig}")
		self.assertEqual(response.status_code, 403)

	def test_pusty_klucz_odrzuca_bez_500(self):
		body = self.body()
		for klucz in ("", None, "   "):
			with self.subTest(klucz=klucz), payu_settings(klucz):
				# podpis policzony z pustym kluczem nie może przejść
				response = self.wyslij(body, podpisz(body, klucz=""))
				self.assertEqual(response.status_code, 503)
		self.assertEqual(self.wplaty().count(), 0)

	# --- treść ---

	def test_zly_json_400(self):
		body = b"{nie-json"
		self.assertEqual(self.wyslij(body).status_code, 400)

	def test_brak_pol_400(self):
		for body in (b"{}", b'{"order":{}}', b'{"order":{"orderId":"X"}}', b"[]"):
			with self.subTest(body=body):
				self.assertEqual(self.wyslij(body).status_code, 400)

	def test_nieznane_zamowienie_404_bez_zapisu(self):
		self.assertEqual(self.wyslij(self.body(orderId="INNE")).status_code, 404)
		self.assertEqual(Wplata.objects.count(), 0)

	def test_niezgodna_kwota_bez_wplaty(self):
		with self.assertLogs("rejs.views_payu", level="ERROR"):
			response = self.wyslij(self.body(totalAmount="100"))
		self.assertEqual(response.status_code, 200)
		self.assertEqual(self.wplaty().count(), 0)
		self.platnosc.refresh_from_db()
		self.assertEqual(self.platnosc.status, PlatnoscPayU.STATUS_PENDING)

	def test_niezgodna_waluta_bez_wplaty(self):
		with self.assertLogs("rejs.views_payu", level="ERROR"):
			self.wyslij(self.body(currencyCode="EUR"))
		self.assertEqual(self.wplaty().count(), 0)

	# --- idempotencja i statusy ---

	def test_dwa_razy_jedna_wplata_jeden_mail(self):
		body = self.body()
		self.wyslij(body)
		self.assertEqual(self.wyslij(body).status_code, 200)
		self.assertEqual(self.wplaty().count(), 1)
		self.assertEqual(len(mail.outbox), 1)

	def test_webhook_i_powrot_jedna_wplata(self):
		self.wyslij(self.body())
		with mock.patch("rejs.views_payu.PayUClient") as klient:
			klient.return_value.get_order.return_value = {"orders": [{"status": "COMPLETED"}]}
			response = self.client.get(
				f"/payu/continue/{self.zgloszenie.token}/{self.platnosc.pk}/"
			)
		self.assertEqual(response.status_code, 200)
		self.assertEqual(self.wplaty().count(), 1)

	def test_canceled(self):
		self.wyslij(self.body("CANCELED"))
		self.platnosc.refresh_from_db()
		self.assertEqual(self.platnosc.status, PlatnoscPayU.STATUS_CANCELED)
		self.assertEqual(self.wplaty().count(), 0)

	def test_waiting_for_confirmation(self):
		# odbiór się nie udał (np. PayU niedostępne): płatność zostaje WAITING, bez wpłaty
		with mock.patch("rejs.views_payu.PayUClient") as k:
			k.return_value.capture_order.side_effect = Exception("PayU niedostępne")
			with self.assertLogs("rejs.platnosci", level="ERROR"):
				self.wyslij(self.body("WAITING_FOR_CONFIRMATION"))
		self.platnosc.refresh_from_db()
		self.assertEqual(self.platnosc.status, PlatnoscPayU.STATUS_WAITING)
		self.assertEqual(self.wplaty().count(), 0)

	def test_completed_po_canceled_przyjety(self):
		self.wyslij(self.body("CANCELED"))
		self.wyslij(self.body("COMPLETED"))
		self.assertEqual(self.wplaty().count(), 1)

	def test_canceled_po_completed_nie_cofa(self):
		self.wyslij(self.body("COMPLETED"))
		self.wyslij(self.body("CANCELED"))
		self.platnosc.refresh_from_db()
		self.assertEqual(self.platnosc.status, PlatnoscPayU.STATUS_COMPLETED)
		self.assertEqual(self.wplaty().count(), 1)

	def test_get_niedozwolony(self):
		self.assertEqual(self.client.get(URL).status_code, 405)


class UnikalnaWplataTests(TestCase):
	def test_drugi_zrodlo_id_integrity_error(self):
		from django.db import IntegrityError, transaction
		zgl = utworz_zgloszenie(utworz_rejs())
		Wplata.objects.create(zgloszenie=zgl, kwota=1, rodzaj="payu", zrodlo_id="A")
		with self.assertRaises(IntegrityError), transaction.atomic():
			Wplata.objects.create(zgloszenie=zgl, kwota=1, rodzaj="payu", zrodlo_id="A")
		# ręczne wpłaty bez zrodlo_id dalej mogą się powtarzać
		Wplata.objects.create(zgloszenie=zgl, kwota=1, rodzaj="wplata")
		Wplata.objects.create(zgloszenie=zgl, kwota=1, rodzaj="wplata")
