"""Poprawki modułu PayU z przeglądu 21.12.2026 (docs/PAYU-PRZEGLAD.md, punkty 1–12)."""
import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from rejs import konfiguracja
from rejs.models import PlatnoscPayU, Wplata, Zdarzenie, Zgloszenie
from rejs.payu import BladPayU, PayUClient
from rejs.tests.fabryki import utworz_rejs, utworz_zgloszenie, wlacz_payu

PAYU_OK = {"ENV": "sandbox", "CLIENT_ID": "1", "CLIENT_SECRET": "s", "POS_ID": "1", "WEBHOOK_SECRET": "k"}


def zamowienie(status, kwota="50000"):
	return {"orders": [{"status": status, "totalAmount": kwota, "currencyCode": "PLN"}]}


@override_settings(PAYU=PAYU_OK, SITE_URL="https://zgloszenia.example.org")
class WlaczaniePayUTests(TestCase):
	"""1, 2: przycisk i zapłata tylko po sprawdzeniu połączenia."""

	def setUp(self):
		self.zgl = utworz_zgloszenie(utworz_rejs())

	def test_niesprawdzone_klucze_brak_przycisku_i_odmowa(self):
		self.assertNotIn("/payu/zaplac/", self.client.get(self.zgl.get_absolute_url()).content.decode())
		with mock.patch("rejs.views_payu.PayUClient") as k:
			r = self.client.post(reverse("zaplac", kwargs={"token": self.zgl.token, "typ": "zaliczka"}))
		self.assertEqual(r.status_code, 400)
		k.return_value.create_order.assert_not_called()

	def test_nieudane_sprawdzenie_wylacza(self):
		wlacz_payu()
		self.assertTrue(konfiguracja.payu_wlaczone())
		with mock.patch("rejs.payu.PayUClient.get_token", side_effect=Exception("401")):
			ok, komunikat = konfiguracja.sprawdz_payu()
		self.assertFalse(ok)
		self.assertIn("wyłączone", komunikat)
		self.assertFalse(konfiguracja.payu_wlaczone())

	@override_settings(PAYU={**PAYU_OK, "ENV": "production"})
	def test_zmiana_srodowiska_wylacza(self):
		self.assertFalse(konfiguracja.payu_wlaczone())


@override_settings(PAYU=PAYU_OK, SITE_URL="https://zgloszenia.example.org")
class ZaplacPoprawkiTests(TestCase):
	def setUp(self):
		wlacz_payu()
		self.rejs = utworz_rejs()
		self.zgl = utworz_zgloszenie(self.rejs)
		self.url = reverse("zaplac", kwargs={"token": self.zgl.token, "typ": "zaliczka"})
		p = mock.patch("rejs.views_payu.PayUClient")
		self.klient = p.start().return_value
		self.addCleanup(p.stop)
		self.klient.create_order.return_value = {"orderId": "NOWE", "redirectUri": "https://secure.snd.payu.com/pay/?n=1"}

	def test_statusy_bez_platnosci(self):
		"""3: serwer odmawia tak samo, jak szablon ukrywa przycisk."""
		for status in (Zgloszenie.STATUS_REZYGNACJA, Zgloszenie.STATUS_REZERWOWA, Zgloszenie.STATUS_ODRZUCONE):
			with self.subTest(status=status):
				Zgloszenie.objects.filter(pk=self.zgl.pk).update(status=status)
				self.assertEqual(self.client.post(self.url).status_code, 400)
		self.klient.create_order.assert_not_called()

	def test_po_rejsie_odmowa(self):
		dzis = timezone.localdate()
		type(self.rejs).objects.filter(pk=self.rejs.pk).update(od=dzis - timedelta(days=20), do=dzis - timedelta(days=5))
		self.assertEqual(self.client.post(self.url).status_code, 400)
		self.klient.create_order.assert_not_called()

	def test_ext_order_id_i_dane_kupujacego(self):
		"""6, 11."""
		self.client.post(self.url)
		kw = self.klient.create_order.call_args.kwargs
		p = PlatnoscPayU.objects.get()
		self.assertTrue(kw["ext_order_id"].startswith(f"ZM-{self.zgl.pk}-{p.pk}-"))
		self.assertEqual((kw["imie"], kw["nazwisko"]), (self.zgl.imie, self.zgl.nazwisko))
		self.assertIn(self.zgl.nazwisko, kw["opis"])

	def stara_platnosc(self):
		p = PlatnoscPayU.objects.create(
			zgloszenie=self.zgl, typ="zaliczka", kwota=Decimal("500.00"), payu_order_id="STARE",
			redirect_uri="https://secure.snd.payu.com/pay/?s=1", status=PlatnoscPayU.STATUS_PENDING,
		)
		PlatnoscPayU.objects.filter(pk=p.pk).update(utworzona=timezone.now() - timedelta(hours=1))
		return p

	def test_starsze_zamowienie_anulowane(self):
		"""8: stare nieopłacone zamówienie anulowane w PayU przed nowym."""
		stara = self.stara_platnosc()
		self.klient.get_order.return_value = zamowienie("PENDING")
		r = self.client.post(self.url)
		self.assertEqual(r["Location"], "https://secure.snd.payu.com/pay/?n=1")
		self.klient.cancel_order.assert_called_once_with("STARE")
		stara.refresh_from_db()
		self.assertEqual(stara.status, PlatnoscPayU.STATUS_CANCELED)

	def test_starsze_zamowienie_juz_oplacone(self):
		"""8: jeśli uczestnik zdążył zapłacić stare zamówienie, nie zakładamy nowego."""
		self.stara_platnosc()
		self.klient.get_order.return_value = zamowienie("COMPLETED")
		r = self.client.post(self.url)
		self.assertEqual(r.status_code, 400)
		self.assertContains(r, "Zaliczka jest już opłacona", status_code=400)
		self.klient.cancel_order.assert_not_called()
		self.klient.create_order.assert_not_called()
		self.assertEqual(Wplata.objects.filter(zrodlo_id="STARE").count(), 1)


class KlientPayUTests(TestCase):
	"""5, 11, 9."""

	def klient(self):
		with override_settings(PAYU=PAYU_OK):
			return PayUClient()

	def test_status_inny_niz_success_to_blad(self):
		k = self.klient()
		with mock.patch("rejs.payu.requests") as req:
			req.post.return_value.json.side_effect = [
				{"access_token": "t"},
				{"status": {"statusCode": "ERROR_VALUE_INVALID", "statusDesc": "Invalid buyer"}},
			]
			with self.assertRaises(BladPayU):
				k.create_order(kwota=1, opis="x", email="a@b.pl", notify_url="n", continue_url="c")

	def test_jezyk_i_dane_kupujacego(self):
		k = self.klient()
		with mock.patch("rejs.payu.requests") as req:
			req.post.return_value.json.side_effect = [
				{"access_token": "t"},
				{"orderId": "1", "redirectUri": "https://x", "status": {"statusCode": "SUCCESS"}},
			]
			k.create_order(kwota=1, opis="x", email="a@b.pl", notify_url="n", continue_url="c",
						   imie="Jan", nazwisko="Kowalski", ext_order_id="ZM-1-1-abc")
			dane = req.post.call_args_list[1].kwargs["json"]
		self.assertEqual(dane["buyer"], {"email": "a@b.pl", "language": "pl", "firstName": "Jan", "lastName": "Kowalski"})
		self.assertEqual(dane["extOrderId"], "ZM-1-1-abc")

	def test_token_pobierany_raz(self):
		k = self.klient()
		with mock.patch("rejs.payu.requests") as req:
			req.post.return_value.json.return_value = {"access_token": "t"}
			req.get.return_value.json.return_value = zamowienie("PENDING")
			k.get_order("A")
			k.get_order("B")
		self.assertEqual(req.post.call_count, 1)


def podpisz(body, naglowek_nazwa="HTTP_OPENPAYU_SIGNATURE"):
	podpis = hashlib.md5(body + b"k").hexdigest()
	return {naglowek_nazwa: f"sender=checkout;signature={podpis};algorithm=MD5;content=DOCUMENT"}


@override_settings(PAYU=PAYU_OK)
class WebhookPoprawkiTests(TestCase):
	def setUp(self):
		self.zgl = utworz_zgloszenie(utworz_rejs(), status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)
		self.p = PlatnoscPayU.objects.create(
			zgloszenie=self.zgl, typ="zaliczka", kwota=Decimal("500.00"), payu_order_id="ORD", status="PENDING"
		)

	def wyslij(self, dane, naglowek="HTTP_OPENPAYU_SIGNATURE"):
		body = json.dumps(dane).encode()
		return self.client.post("/payu/webhook/", data=body, content_type="application/json", **podpisz(body, naglowek))

	def test_zwrot_200_i_dziennik(self):
		"""4: powiadomienie o zwrocie nie wraca do PayU jako błąd."""
		dane = {"orderId": "ORD", "extOrderId": "ZM-1", "refund": {
			"refundId": "R1", "amount": "50000", "currencyCode": "PLN", "status": "FINALIZED"}}
		with self.assertLogs("rejs.views_payu", level="WARNING"):
			r = self.wyslij(dane)
		self.assertEqual(r.status_code, 200)
		z = Zdarzenie.objects.filter(kategoria=Zdarzenie.PLATNOSC, opis__contains="zwrot FINALIZED").get()
		self.assertIn("500.00 PLN", z.opis)
		self.assertEqual(Wplata.objects.count(), 0)

	def test_naglowek_z_przedrostkiem_x(self):
		"""12."""
		r = self.wyslij({"order": {"orderId": "ORD", "status": "COMPLETED", "totalAmount": "50000", "currencyCode": "PLN"}},
						naglowek="HTTP_X_OPENPAYU_SIGNATURE")
		self.assertEqual(r.status_code, 200)
		self.assertEqual(Wplata.objects.filter(zrodlo_id="ORD").count(), 1)

	def test_oczekujaca_odbierana(self):
		"""9: WAITING_FOR_CONFIRMATION odbieramy sami."""
		with mock.patch("rejs.views_payu.PayUClient") as k:
			k.return_value.get_order.return_value = zamowienie("COMPLETED")
			r = self.wyslij({"order": {"orderId": "ORD", "status": "WAITING_FOR_CONFIRMATION", "totalAmount": "50000"}})
		self.assertEqual(r.status_code, 200)
		k.return_value.capture_order.assert_called_once_with("ORD")
		self.p.refresh_from_db()
		self.assertEqual(self.p.status, PlatnoscPayU.STATUS_COMPLETED)
		self.assertEqual(Wplata.objects.filter(zrodlo_id="ORD").count(), 1)


@override_settings(PAYU=PAYU_OK)
class PowrotKwotaTests(TestCase):
	"""10: powrót uczestnika sprawdza kwotę jak webhook."""

	def test_niezgodna_kwota_bez_wplaty(self):
		wlacz_payu()
		zgl = utworz_zgloszenie(utworz_rejs())
		p = PlatnoscPayU.objects.create(zgloszenie=zgl, typ="zaliczka", kwota=500, payu_order_id="O1", status="PENDING")
		with mock.patch("rejs.views_payu.PayUClient") as k:
			k.return_value.get_order.return_value = zamowienie("COMPLETED", kwota="100")
			with self.assertLogs("rejs.views_payu", level="ERROR"):
				self.client.get(f"/payu/continue/{zgl.token}/{p.pk}/")
		self.assertEqual(Wplata.objects.count(), 0)


@override_settings(PAYU=PAYU_OK)
class UzgadnianieTests(TestCase):
	"""7: cron uzgadnia płatności, o których PayU nie powiadomiło."""

	def setUp(self):
		self.zgl = utworz_zgloszenie(utworz_rejs())
		self.p = PlatnoscPayU.objects.create(zgloszenie=self.zgl, typ="zaliczka", kwota=500, payu_order_id="U1", status="PENDING")
		PlatnoscPayU.objects.filter(pk=self.p.pk).update(utworzona=timezone.now() - timedelta(hours=2))
		self.swieza = PlatnoscPayU.objects.create(zgloszenie=self.zgl, typ="zaliczka", kwota=500, payu_order_id="U2", status="PENDING")

	def test_zapisuje_wplate(self):
		wlacz_payu()
		with mock.patch("rejs.management.commands.uzgodnij_payu.PayUClient") as k:
			k.return_value.get_order.return_value = zamowienie("COMPLETED")
			call_command("uzgodnij_payu", stdout=StringIO())
		k.return_value.get_order.assert_called_once_with("U1")
		self.assertEqual(Wplata.objects.filter(zrodlo_id="U1").count(), 1)

	def test_wylaczone_payu_nic_nie_robi(self):
		with mock.patch("rejs.management.commands.uzgodnij_payu.PayUClient") as k:
			call_command("uzgodnij_payu", stdout=StringIO())
		k.assert_not_called()
