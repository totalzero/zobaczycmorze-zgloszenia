"""Testy regresji dla ważnych znalezisk audytu (W1-W20) i stron błędów."""
import io
import re
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.db.models import ProtectedError
from django.template.loader import render_to_string
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook

from rejs.forms import Dane_DodatkoweForm, ZgloszenieForm, sprawdz_pesel
from rejs.models import Dane_Dodatkowe, DaneNiedostepne, Ogloszenie, PlatnoscPayU, Wplata, Zgloszenie
from rejs.reports.excel import bezpieczna_wartosc
from rejs.tests.fabryki import dane_formularza, utworz_rejs, utworz_zgloszenie, wlacz_payu

PESEL_OK = "90051012345"  # 10.05.1990, poprawna cyfra kontrolna
PESEL_ZLA_SUMA = "90051012347"
PESEL_2002 = "02270803624"  # 08.07.2002
PAYU_OK = {"ENV": "sandbox", "CLIENT_ID": "1", "CLIENT_SECRET": "s", "POS_ID": "1", "WEBHOOK_SECRET": "k"}


def dane_dd(**pola):
	dane = {
		"poz1": PESEL_OK,
		"poz2": "paszport",
		"poz3": "ab1234567",
		"pos6": (date.today() + timedelta(days=800)).strftime("%d.%m.%Y"),
		"pos4": "Gdańsk",
		"pos5": "polskie",
		"pos7": "Polska",
		"kontakt_alarmowy": "Anna Kowalska (żona)",
		"kontakt_alarmowy_telefon": "+48 600 100 200",
	}
	dane.update(pola)
	return {k: v for k, v in dane.items() if v is not None}


class PeselTests(TestCase):
	def test_suma_kontrolna(self):
		self.assertEqual(sprawdz_pesel(PESEL_OK), date(1990, 5, 10))
		self.assertEqual(sprawdz_pesel(PESEL_2002), date(2002, 7, 8))
		for zly in (PESEL_ZLA_SUMA, "abc", "9005101234", "900510123456", "99999999999"):
			with self.subTest(pesel=zly), self.assertRaises(Exception):
				sprawdz_pesel(zly)


class DaneDodatkoweTests(TestCase):
	"""W1, W17."""

	def setUp(self):
		self.rejs = utworz_rejs()
		self.zgl = utworz_zgloszenie(self.rejs, status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)
		self.url = reverse("dane_dodatkowe_form", kwargs={"token": self.zgl.token})

	def test_drugi_zapis_aktualizuje_zamiast_500(self):
		self.assertEqual(self.client.post(self.url, dane_dd()).status_code, 302)
		response = self.client.post(self.url, dane_dd(poz3="XY999"))
		self.assertEqual(response.status_code, 302)
		self.assertEqual(Dane_Dodatkowe.objects.count(), 1)
		self.assertEqual(Dane_Dodatkowe.objects.get().poz3, "XY999")

	def test_get_po_zapisie_pokazuje_dane(self):
		self.client.post(self.url, dane_dd())
		html = self.client.get(self.url).content.decode()
		self.assertIn("Dane są już zapisane", html)
		self.assertIn('value="AB1234567"', html)

	def test_tylko_dla_zakwalifikowanych(self):
		for status in (Zgloszenie.STATUS_ODRZUCONE, Zgloszenie.STATUS_NIEZAKWALIFIKOWANY):
			with self.subTest(status=status):
				Zgloszenie.objects.filter(pk=self.zgl.pk).update(status=status)
				self.assertEqual(self.client.get(self.url).status_code, 302)
				self.assertEqual(self.client.post(self.url, dane_dd()).status_code, 302)
		self.assertEqual(Dane_Dodatkowe.objects.count(), 0)

	def test_zly_pesel(self):
		form = Dane_DodatkoweForm(data=dane_dd(poz1="abc"), zgloszenie=self.zgl)
		self.assertIn("poz1", form.errors)
		form = Dane_DodatkoweForm(data=dane_dd(poz1=PESEL_ZLA_SUMA), zgloszenie=self.zgl)
		self.assertIn("poz1", form.errors)

	def test_pesel_niezgodny_z_data_urodzenia(self):
		form = Dane_DodatkoweForm(data=dane_dd(poz1=PESEL_2002), zgloszenie=self.zgl)
		self.assertIn("nie zgadza się z datą urodzenia", str(form.errors["poz1"]))

	def test_dokument_wazny_do_konca_rejsu(self):
		przed_koncem = (self.rejs.do - timedelta(days=1)).strftime("%d.%m.%Y")
		form = Dane_DodatkoweForm(data=dane_dd(pos6=przed_koncem), zgloszenie=self.zgl)
		self.assertIn("pos6", form.errors)

	def test_data_waznosci_zostaje_po_bledzie(self):
		data = (date.today() + timedelta(days=800)).strftime("%d.%m.%Y")
		html = self.client.post(self.url, dane_dd(poz1="abc", pos6=data)).content.decode()
		self.assertIn(f'value="{data}"', html)
		self.assertNotIn('type="date"', html)

	def test_brak_falszywych_wartosci_domyslnych(self):
		html = self.client.get(self.url).content.decode()
		self.assertNotIn("12345678900", html)
		self.assertNotIn("ABC123", html)
		self.assertIn("— wybierz —", html)
		self.assertIn('inputmode="numeric"', html)

	def test_strona_zgloszenia_zakwalifikowanego_bez_danych(self):
		"""D16: zamiast przekierowania komunikat z odnośnikiem."""
		response = self.client.get(self.zgl.get_absolute_url())
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "Uzupełnij dane do ubezpieczenia")

	def test_strona_zgloszenia_maskuje_pesel(self):
		self.client.post(self.url, dane_dd())
		html = self.client.get(self.zgl.get_absolute_url()).content.decode()
		self.assertNotIn(PESEL_OK, html)
		self.assertNotIn("AB1234567", html)
		self.assertIn("*******2345", html)


class FailingBackend:
	def __init__(self, *a, **k):
		pass

	def send_messages(self, messages):
		raise OSError("SMTP nie działa")

	def open(self):
		pass

	def close(self):
		pass


class MaileBledySmtpTests(TestCase):
	"""W2: błąd poczty nie daje 500 i nie cofa zapisu."""

	@override_settings(EMAIL_BACKEND="rejs.tests.test_wazne.FailingBackend")
	def test_zgloszenie_zapisane_mimo_bledu_smtp(self):
		rejs = utworz_rejs()
		with self.assertLogs("rejs.poczta", level="ERROR"):
			response = self.client.post(
				reverse("zgloszenie_utworz", kwargs={"rejs_id": rejs.id}), dane_formularza(), follow=True
			)
		self.assertEqual(response.status_code, 200)
		self.assertEqual(Zgloszenie.objects.count(), 1)
		self.assertContains(response, "nie możemy teraz wysłać do Ciebie maila z potwierdzeniem")


@override_settings(MAILE_BEZ_ON_COMMIT=False, EMAIL_BACKEND="rejs.tests.test_wazne.FailingBackend")
class MaileOnCommitTests(TransactionTestCase):
	def test_panel_zmiana_statusu_zapisuje_sie_mimo_bledu_smtp(self):
		admin = User.objects.create_superuser("admin", "a@example.com", "haslo-admina-123")
		self.client.force_login(admin)
		rejs = utworz_rejs()
		with self.assertLogs("rejs.poczta", level="ERROR"):
			zgl = utworz_zgloszenie(rejs)
		with self.assertLogs("rejs.poczta", level="ERROR"):
			zgl.status = Zgloszenie.STATUS_ZAKWALIFIKOWANY
			zgl.save()
		zgl.refresh_from_db()
		self.assertEqual(zgl.status, Zgloszenie.STATUS_ZAKWALIFIKOWANY)

	@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
	def test_mail_po_commit_nie_wychodzi_przy_wycofaniu(self):
		from django.db import transaction
		rejs = utworz_rejs()
		mail.outbox = []
		try:
			with transaction.atomic():
				utworz_zgloszenie(rejs)
				raise RuntimeError("wycofanie")
		except RuntimeError:
			pass
		self.assertEqual(len(mail.outbox), 0)
		utworz_zgloszenie(rejs)
		self.assertEqual(len(mail.outbox), 1)


@override_settings(PAYU=PAYU_OK, SITE_URL="https://zgloszenia.example.org")
class ZaplacTests(TestCase):
	"""W3, W4."""

	def setUp(self):
		self.rejs = utworz_rejs()
		self.zgl = utworz_zgloszenie(self.rejs)
		self.url = reverse("zaplac", kwargs={"token": self.zgl.token, "typ": "zaliczka"})
		wlacz_payu()

	def klient_payu(self):
		p = mock.patch("rejs.views_payu.PayUClient")
		klient = p.start()
		self.addCleanup(p.stop)
		klient.return_value.create_order.return_value = {
			"orderId": "ORD1", "redirectUri": "https://secure.snd.payu.com/pay/?x=1",
		}
		return klient.return_value

	def test_get_nie_tworzy_zamowienia(self):
		klient = self.klient_payu()
		self.assertEqual(self.client.get(self.url).status_code, 405)
		klient.create_order.assert_not_called()
		self.assertEqual(PlatnoscPayU.objects.count(), 0)

	def test_post_bez_csrf_403(self):
		c = Client(enforce_csrf_checks=True)
		self.assertEqual(c.post(self.url).status_code, 403)

	def test_zaliczka_kwota_z_bazy_i_adresy_z_site_url(self):
		klient = self.klient_payu()
		response = self.client.post(self.url, {"kwota": "1"})
		self.assertEqual(response.status_code, 302)
		self.assertEqual(response["Location"], "https://secure.snd.payu.com/pay/?x=1")
		kw = klient.create_order.call_args.kwargs
		self.assertEqual(kw["kwota"], Decimal("500.00"))
		self.assertEqual(kw["notify_url"], "https://zgloszenia.example.org/payu/webhook/")
		self.assertTrue(kw["continue_url"].startswith("https://zgloszenia.example.org/payu/continue/"))
		p = PlatnoscPayU.objects.get()
		self.assertEqual((p.status, p.payu_order_id), (PlatnoscPayU.STATUS_PENDING, "ORD1"))

	def test_ponowne_klikniecie_to_samo_zamowienie(self):
		klient = self.klient_payu()
		self.client.post(self.url)
		self.client.post(self.url)
		self.assertEqual(klient.create_order.call_count, 1)
		self.assertEqual(PlatnoscPayU.objects.count(), 1)

	def test_zaliczka_odrzucone_odmowa(self):
		klient = self.klient_payu()
		Zgloszenie.objects.filter(pk=self.zgl.pk).update(status=Zgloszenie.STATUS_ODRZUCONE)
		self.assertEqual(self.client.post(self.url).status_code, 400)
		klient.create_order.assert_not_called()

	def test_zaliczka_juz_oplacona_odmowa(self):
		klient = self.klient_payu()
		Wplata.objects.create(zgloszenie=self.zgl, kwota=500, rodzaj="wplata")
		self.assertEqual(self.client.post(self.url).status_code, 400)
		klient.create_order.assert_not_called()

	def test_reszta_oplacone_odmowa_bez_payu(self):
		klient = self.klient_payu()
		Zgloszenie.objects.filter(pk=self.zgl.pk).update(status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)
		Wplata.objects.create(zgloszenie=self.zgl, kwota=1500, rodzaj="wplata")
		url = reverse("zaplac", kwargs={"token": self.zgl.token, "typ": "reszta"})
		self.assertEqual(self.client.post(url).status_code, 400)
		klient.create_order.assert_not_called()

	def test_reszta_niezakwalifikowany_404(self):
		self.klient_payu()
		url = reverse("zaplac", kwargs={"token": self.zgl.token, "typ": "reszta"})
		self.assertEqual(self.client.post(url).status_code, 404)

	def test_blad_payu_strona_bledu(self):
		import requests
		klient = self.klient_payu()
		klient.create_order.side_effect = requests.Timeout()
		with self.assertLogs("rejs.views_payu", level="ERROR"):
			response = self.client.post(self.url)
		self.assertEqual(response.status_code, 502)
		self.assertContains(response, "Nie udało się połączyć", status_code=502)

	def test_grosze(self):
		from rejs.payu import PayUClient
		with mock.patch("rejs.payu.requests") as req:
			req.post.return_value.json.side_effect = [
				{"access_token": "t"},
				{"orderId": "1", "redirectUri": "https://x", "status": {"statusCode": "SUCCESS"}},
			]
			PayUClient().create_order(kwota=Decimal("0.10"), opis="x", email="a@b.pl", notify_url="n", continue_url="c")
			dane = req.post.call_args_list[1].kwargs["json"]
		self.assertEqual(dane["totalAmount"], 10)
		self.assertEqual(dane["products"][0]["unitPrice"], 10)

	def test_przycisk_platnosci_to_formularz_post(self):
		html = self.client.get(self.zgl.get_absolute_url()).content.decode()
		self.assertRegex(html, r'<form method="post" action="/payu/zaplac/[^"]+/zaliczka/"')
		self.assertIn("Opłać zaliczkę 500,00 zł", html)

	@override_settings(PAYU={**PAYU_OK, "CLIENT_ID": ""})
	def test_bez_kluczy_payu_brak_przycisku(self):
		html = self.client.get(self.zgl.get_absolute_url()).content.decode()
		self.assertNotIn("/payu/zaplac/", html)


@override_settings(PAYU=PAYU_OK)
class PowrotPayUTests(TestCase):
	"""W5: statusy w toku."""

	def setUp(self):
		wlacz_payu()
		self.zgl = utworz_zgloszenie(utworz_rejs())
		self.p = PlatnoscPayU.objects.create(
			zgloszenie=self.zgl, typ="zaliczka", kwota=500, payu_order_id="O1", status="PENDING"
		)
		self.url = f"/payu/continue/{self.zgl.token}/{self.p.pk}/"

	def status(self, status):
		with mock.patch("rejs.views_payu.PayUClient") as k:
			k.return_value.get_order.return_value = {"orders": [{"status": status}]}
			return self.client.get(self.url)

	def test_waiting_w_trakcie(self):
		for s in ("PENDING", "WAITING_FOR_CONFIRMATION"):
			with self.subTest(s=s):
				r = self.status(s)
				self.assertContains(r, "Płatność w trakcie")
		self.assertEqual(Wplata.objects.count(), 0)

	def test_canceled_nieudana(self):
		self.assertContains(self.status("CANCELED"), "Płatność nieudana")

	def test_odpowiedz_bez_orders(self):
		with mock.patch("rejs.views_payu.PayUClient") as k:
			k.return_value.get_order.return_value = {}
			with self.assertLogs("rejs.views_payu", level="ERROR"):
				r = self.client.get(self.url)
		self.assertContains(r, "Nie udało się pobrać statusu")

	def test_cudzy_token_404(self):
		inny = utworz_zgloszenie(self.zgl.rejs, imie="Ola", email="ola@example.com")
		self.assertEqual(self.client.get(f"/payu/continue/{inny.token}/{self.p.pk}/").status_code, 404)


class PanelTests(TestCase):
	"""W7, W13."""

	def setUp(self):
		self.admin = User.objects.create_superuser("admin", "a@example.com", "haslo-admina-123")
		self.client.force_login(self.admin)
		self.zgl = utworz_zgloszenie(utworz_rejs())
		Wplata.objects.create(zgloszenie=self.zgl, kwota=100, rodzaj="wplata")
		PlatnoscPayU.objects.create(zgloszenie=self.zgl, typ="zaliczka", kwota=500, payu_order_id="X")

	def test_strony_panelu(self):
		for url in (
			"/admin/rejs/wachta/", "/admin/rejs/platnoscpayu/", "/admin/rejs/wplata/",
			"/admin/rejs/zgloszenie/", f"/admin/rejs/zgloszenie/{self.zgl.pk}/change/",
			"/admin/rejs/rejs/", f"/admin/rejs/rejs/{self.zgl.rejs_id}/change/",
			"/admin/rejs/dane_dodatkowe/",
		):
			with self.subTest(url=url):
				self.assertEqual(self.client.get(url).status_code, 200)

	def test_fieldset_zgloszenia_zawiera_uwagi_i_adres(self):
		html = self.client.get(f"/admin/rejs/zgloszenie/{self.zgl.pk}/change/").content.decode()
		for pole in ("id_uwagi", "id_adres", "id_data_urodzenia", "id_stanowisko", "id_rozmiar_koszulki"):
			self.assertIn(pole, html)

	def test_usuniecie_chronione(self):
		with self.assertRaises(ProtectedError):
			self.zgl.rejs.delete()
		with self.assertRaises(ProtectedError):
			self.zgl.delete()


class ModeleTests(TestCase):
	"""W14, W12, W19."""

	def setUp(self):
		self.rejs = utworz_rejs()
		self.zgl = utworz_zgloszenie(self.rejs)

	def test_wplata_domyslnie_wplata_i_liczona(self):
		w = Wplata.objects.create(zgloszenie=self.zgl, kwota=Decimal("200"))
		self.assertEqual(w.rodzaj, "wplata")
		self.assertEqual(self.zgl.suma_wplat, Decimal("200"))

	def test_suma_wplat(self):
		Wplata.objects.create(zgloszenie=self.zgl, kwota=Decimal("500"), rodzaj="wplata")
		Wplata.objects.create(zgloszenie=self.zgl, kwota=Decimal("300.50"), rodzaj="payu")
		Wplata.objects.create(zgloszenie=self.zgl, kwota=Decimal("100"), rodzaj="zwrot")
		self.assertEqual(self.zgl.suma_wplat, Decimal("700.50"))
		self.assertIsInstance(self.zgl.suma_wplat, Decimal)
		self.assertEqual(self.zgl.do_zaplaty, Decimal("799.50"))

	def test_nadplata(self):
		Wplata.objects.create(zgloszenie=self.zgl, kwota=Decimal("1700"))
		self.assertEqual(self.zgl.nadplata, Decimal("200"))
		html = self.client.get(self.zgl.get_absolute_url()).content.decode()
		self.assertIn("Nadpłata", html)
		self.assertNotIn("-200", html)

	def test_wzrok_bez_wartosci_domyslnej(self):
		self.assertFalse(Zgloszenie._meta.get_field("wzrok").has_default())
		form = ZgloszenieForm(data=dane_formularza(wzrok=None), initial={"rejs": self.rejs})
		self.assertIn("wzrok", form.errors)
		html = ZgloszenieForm(initial={"rejs": self.rejs}).as_p()
		self.assertNotRegex(html, r'<option value="WIDZI"[^>]*selected')
		self.assertIn('<option value="" selected>— wybierz —</option>', html)

	def test_zaszyfrowane_w_bazie(self):
		from django.db import connection
		Dane_Dodatkowe.objects.create(zgloszenie=self.zgl, poz1=PESEL_OK, poz2="paszport", poz3="AB1", pos4="x", pos5="y", pos6=date.today())
		with connection.cursor() as c:
			c.execute("SELECT poz1 FROM rejs_dane_dodatkowe")
			surowe = c.fetchone()[0]
		self.assertNotIn(PESEL_OK, surowe)

	def test_zly_klucz_daje_dane_niedostepne_bez_500(self):
		from cryptography.fernet import Fernet
		from django.db import connection
		Zgloszenie.objects.filter(pk=self.zgl.pk).update(status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)
		obcy = Fernet(Fernet.generate_key()).encrypt(b"90051012347").decode()
		Dane_Dodatkowe.objects.create(zgloszenie=self.zgl, poz1="1", poz2="paszport", poz3="AB1", pos4="x", pos5="y", pos6=date.today())
		with connection.cursor() as c:
			c.execute("UPDATE rejs_dane_dodatkowe SET poz1 = %s", [obcy])
		with self.assertLogs("rejs.models", level="ERROR"):
			d = Dane_Dodatkowe.objects.get()
			self.assertIsInstance(d.poz1, DaneNiedostepne)
			response = self.client.get(self.zgl.get_absolute_url())
		self.assertEqual(response.status_code, 200)
		# zapis obiektu nie nadpisuje nieczytelnych danych
		d.poz3 = "XY2"
		d.save()
		with connection.cursor() as c:
			c.execute("SELECT poz1 FROM rejs_dane_dodatkowe")
			self.assertEqual(c.fetchone()[0], obcy)

	def test_rotacja_klucza(self):
		from cryptography.fernet import Fernet, MultiFernet
		from django.core.management import call_command
		from django.db import connection
		import rejs.models as m
		Dane_Dodatkowe.objects.create(zgloszenie=self.zgl, poz1=PESEL_OK, poz2="paszport", poz3="AB1", pos4="x", pos5="y", pos6=date.today())
		stary = m.fernet
		nowy_klucz = Fernet.generate_key()
		try:
			m.fernet = MultiFernet([Fernet(nowy_klucz), *stary._fernets])
			call_command("zaszyfruj_ponownie", stdout=io.StringIO())
			with connection.cursor() as c:
				c.execute("SELECT poz1 FROM rejs_dane_dodatkowe")
				surowe = c.fetchone()[0]
			self.assertEqual(Fernet(nowy_klucz).decrypt(surowe.encode()).decode(), PESEL_OK)
		finally:
			m.fernet = stary

	def test_wiek_na_dzien_rejsu(self):
		rejs = utworz_rejs(od=date.today() + timedelta(days=10))
		urodziny = rejs.od - timedelta(days=1)
		zgl = utworz_zgloszenie(rejs, data_urodzenia=urodziny.replace(year=urodziny.year - 18), imie="Ula", email="u@example.com")
		self.assertEqual(zgl.wiek_na_rejsie, 18)
		self.assertEqual(zgl.wiek, 17)


class OgloszeniaTests(TestCase):
	def test_bez_odrzuconych(self):
		rejs = utworz_rejs()
		utworz_zgloszenie(rejs, email="a@example.com")
		utworz_zgloszenie(rejs, imie="Ola", email="o@example.com", status=Zgloszenie.STATUS_ODRZUCONE)
		mail.outbox.clear()
		Ogloszenie.objects.create(rejs=rejs, tytul="T", text="X")
		# ogłoszenia idą przez kolejkę (cron)
		self.assertEqual(len(mail.outbox), 0)
		from rejs.poczta import wyslij_kolejke
		wyslij_kolejke()
		self.assertEqual([m.to for m in mail.outbox], [["a@example.com"]])


class ExcelTests(TestCase):
	"""W10, W19."""

	def setUp(self):
		self.admin = User.objects.create_superuser("admin", "a@example.com", "haslo-admina-123")
		self.client.force_login(self.admin)
		self.rejs = utworz_rejs(nazwa='Rejs „Bałtyk” 2027')
		utworz_zgloszenie(self.rejs, imie="=1+1", uwagi='=HYPERLINK("http://zly.example","Kliknij")', status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)

	def raport(self):
		return self.client.post("/admin/rejs/rejs/", {"action": "generate_report", "_selected_action": [self.rejs.pk]})

	def test_bezpieczna_wartosc(self):
		for v in ("=1+1", "+48", "-2", "@x", "\t=1"):
			self.assertTrue(bezpieczna_wartosc(v).startswith("'"))
		self.assertEqual(bezpieczna_wartosc("Jan"), "Jan")
		self.assertEqual(bezpieczna_wartosc(5), 5)

	def test_brak_formul_z_danych_uzytkownika(self):
		wb = load_workbook(io.BytesIO(self.raport().content))
		for ws in wb.worksheets:
			for row in ws.iter_rows():
				for c in row:
					self.assertNotEqual(c.data_type, "f", f"{ws.title}!{c.coordinate}: {c.value}")

	def test_etykiety_wiek_i_nazwa_pliku(self):
		r = self.raport()
		cd = r["Content-Disposition"]
		self.assertRegex(cd, r'^attachment; filename="raport_rejsu_rejs-baltyk-2027_\d{4}-\d\d-\d\d\.xlsx"$')
		wb = load_workbook(io.BytesIO(r.content))
		ws = wb["Załoga"]
		naglowki = [c.value for c in ws[1]]
		wiersz = dict(zip(naglowki, [c.value for c in ws[2]]))
		self.assertEqual(wiersz["wzrok"], "niewidomy")
		self.assertEqual(wiersz["status"], "Zakwalifikowany")
		self.assertIsInstance(wiersz["wiek w dniu rejsu"], int)
		crew = wb["Crew List"]
		tekst = [c.value for row in crew.iter_rows() for c in row]
		self.assertIn("M", tekst)
		self.assertIn("Expiry date of identity document", tekst)


class MaileSzablonyTests(TestCase):
	"""W18: każdy szablon renderuje się bez resztek składni."""

	def test_szablony(self):
		from rejs import poczta
		from rejs.models import SzablonMaila
		rejs = utworz_rejs()
		zgl = utworz_zgloszenie(rejs)
		Wplata.objects.create(zgloszenie=zgl, kwota=100)
		kody = [k for k, _ in SzablonMaila.KODY]
		self.assertEqual(SzablonMaila.objects.count(), len(kody))
		for kod in kody:
			with self.subTest(szablon=kod):
				zm = poczta.zmienne_zgloszenia(zgl)
				zm.update({"kwota": "100,00", "wachta": "A", "tytul_ogloszenia": "T", "tresc_ogloszenia": "Linia 1\nLinia 2"})
				temat, tekst = poczta.przygotuj(kod, zm)
				for zly in ("{%", "%}", "{{", "}}", "<", "&#"):
					self.assertNotIn(zly, tekst)
					self.assertNotIn(zly, temat)
				html = poczta.html_maila(temat, tekst)
				self.assertIn('<html lang="pl">', html)
		_, utw = poczta.przygotuj("zgloszenie_utworzone", poczta.zmienne_zgloszenia(zgl))
		self.assertIn("1000,00 zł", utw)
		self.assertIn("32 1140 2004", utw)

	@override_settings(SITE_URL="https://x.example/")
	def test_link_bez_podwojnego_ukosnika(self):
		utworz_zgloszenie(utworz_rejs())
		self.assertNotIn("//zgloszenie", mail.outbox[-1].body)
		self.assertIn("https://x.example/zgloszenie/", mail.outbox[-1].body)

	def test_reply_to(self):
		utworz_zgloszenie(utworz_rejs())
		self.assertEqual(mail.outbox[-1].reply_to, ["fundacja@zobaczycmorze.pl"])


class DostepnoscTests(TestCase):
	"""W16, W17, D1, D2."""

	def setUp(self):
		self.rejs = utworz_rejs()
		self.url = reverse("zgloszenie_utworz", kwargs={"rejs_id": self.rejs.id})

	def test_jeden_h1(self):
		zgl = utworz_zgloszenie(self.rejs)
		for url in ("/", self.url, zgl.get_absolute_url(), "/polityka-prywatnosci/", "/nie-ma/"):
			with self.subTest(url=url):
				html = self.client.get(url).content.decode()
				self.assertEqual(html.count("<h1"), 1)

	def test_bledy_formularza(self):
		html = self.client.post(self.url, dane_formularza(nazwisko="", telefon="abc")).content.decode()
		self.assertEqual(html.count('role="alert"'), 1)
		self.assertIn('id="error-summary"', html)
		self.assertIn('tabindex="-1"', html)
		self.assertRegex(html, r"<title>Błąd: ")
		self.assertRegex(html, r'id="id_telefon"[^>]*aria-invalid="true"|aria-invalid="true"[^>]*id="id_telefon"')
		self.assertIn("id_telefon-error", html)

	def test_bez_bledow_brak_aria_invalid(self):
		html = self.client.get(self.url).content.decode()
		self.assertNotIn("aria-invalid", html)
		self.assertNotIn("<title>Błąd", html)
		self.assertNotIn("---------", html)

	def test_duplikat_ma_wskazowke(self):
		self.client.post(self.url, dane_formularza())
		html = self.client.post(self.url, dane_formularza(imie="JAN")).content.decode()
		self.assertIn("Link do zgłoszenia", html)

	def test_link_zapisu_zawiera_widoczny_tekst(self):
		html = self.client.get("/").content.decode()
		self.assertNotIn('aria-label="Zapisz', html)
		self.assertIn("Zapisz się na ten rejs", html)

	def test_pulapka_na_boty(self):
		self.client.post(self.url, dane_formularza(strona_www="http://spam.example"))
		self.assertEqual(Zgloszenie.objects.count(), 0)


class StronyBledowTests(TestCase):
	def test_404_po_polsku(self):
		r = self.client.get("/nie-istnieje/")
		self.assertEqual(r.status_code, 404)
		self.assertContains(r, "Nie znaleziono strony", status_code=404)
		self.assertContains(r, 'lang="pl"', status_code=404)

	def test_500_po_polsku(self):
		html = render_to_string("500.html")
		self.assertIn("Wystąpił błąd serwera", html)
		self.assertIn('lang="pl"', html)

	def test_payu_strony_dziedzicza_po_base(self):
		html = render_to_string("payu/error.html", {"message": "x"})
		self.assertIn("Przejdź do treści głównej", html)
		self.assertIn('name="viewport"', html)


class LogowanieTests(TestCase):
	def test_logging_skonfigurowany(self):
		from django.conf import settings
		self.assertIn("rejs", settings.LOGGING["loggers"])
		self.assertIn("django.request", settings.LOGGING["loggers"])
