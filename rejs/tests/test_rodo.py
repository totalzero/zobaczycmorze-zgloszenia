"""RODO, część techniczna (K6)."""
from datetime import date, timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from rejs.forms import ZgloszenieForm
from rejs.models import Dane_Dodatkowe, Wplata, Zgloszenie
from rejs.tests.fabryki import dane_formularza, utworz_rejs, utworz_zgloszenie


class FormularzRodoTests(TestCase):
	def setUp(self):
		self.rejs = utworz_rejs()

	def form(self, **pola):
		return ZgloszenieForm(
			data=dane_formularza(**pola), initial={"rejs": self.rejs}
		)

	def test_poprawny(self):
		self.assertTrue(self.form().is_valid(), self.form().errors)

	def test_osobna_zgoda_na_dane_o_zdrowiu_wymagana(self):
		form = ZgloszenieForm(data=dane_formularza(zgoda_dane_zdrowotne=None), initial={"rejs": self.rejs})
		self.assertFalse(form.is_valid())
		self.assertIn("zgoda_dane_zdrowotne", form.errors)
		self.assertNotIn("rodo", form.errors)

	def test_ogolna_zgoda_osobno(self):
		form = self.form(rodo=None)
		self.assertIn("rodo", form.errors)
		self.assertNotIn("zgoda_dane_zdrowotne", form.errors)

	def test_data_urodzenia_z_przyszlosci(self):
		jutro = (date.today() + timedelta(days=1)).strftime("%d.%m.%Y")
		for data in (jutro, "01.01.2100"):
			with self.subTest(data=data):
				form = self.form(data_urodzenia=data)
				self.assertIn("data_urodzenia", form.errors)

	def test_data_urodzenia_nierealnie_stara(self):
		self.assertIn("data_urodzenia", self.form(data_urodzenia="01.01.1850").errors)

	def test_zapis_przez_widok_zapisuje_zgody_i_date(self):
		url = reverse("zgloszenie_utworz", kwargs={"rejs_id": self.rejs.id})
		self.client.post(url, dane_formularza())
		zgl = Zgloszenie.objects.get()
		self.assertTrue(zgl.rodo)
		self.assertTrue(zgl.zgoda_dane_zdrowotne)
		self.assertIsNotNone(zgl.data_zgod)

	def test_formularz_ma_klauzule_i_link_do_polityki(self):
		html = self.client.get(reverse("zgloszenie_utworz", kwargs={"rejs_id": self.rejs.id})).content.decode()
		self.assertIn("TREŚĆ DO UZUPEŁNIENIA PRZEZ FUNDACJĘ", html)
		self.assertIn(f'href="{reverse("polityka_prywatnosci")}"', html)
		self.assertIn('name="zgoda_dane_zdrowotne"', html)

	@override_settings(POLITYKA_PRYWATNOSCI_URL="https://example.org/polityka")
	def test_zewnetrzny_adres_polityki(self):
		html = self.client.get(reverse("zgloszenie_utworz", kwargs={"rejs_id": self.rejs.id})).content.decode()
		self.assertIn('href="https://example.org/polityka"', html)

	def test_strona_polityki_oznaczona_jako_szablon(self):
		response = self.client.get(reverse("polityka_prywatnosci"))
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "TREŚĆ DO UZUPEŁNIENIA PRZEZ FUNDACJĘ")


@override_settings(RETENCJA_DANYCH_DODATKOWYCH_DNI=30, RETENCJA_ZGLOSZEN_DNI=365)
class AnonimizacjaTests(TestCase):
	def setUp(self):
		dzis = date.today()
		self.stary = utworz_rejs(nazwa="Stary", od=dzis - timedelta(days=500))
		self.sredni = utworz_rejs(nazwa="Średni", od=dzis - timedelta(days=100))
		self.nowy = utworz_rejs(nazwa="Nowy")
		self.z_stary = utworz_zgloszenie(self.stary, uwagi="cukrzyca")
		self.z_sredni = utworz_zgloszenie(self.sredni)
		self.z_nowy = utworz_zgloszenie(self.nowy)
		for z in (self.z_stary, self.z_sredni, self.z_nowy):
			Dane_Dodatkowe.objects.create(
				zgloszenie=z, poz1="90051012345", poz2="paszport", poz3="AB123",
				pos4="Gdańsk", pos5="polskie", pos6=dzis,
			)
		Wplata.objects.create(zgloszenie=self.z_stary, kwota=500, rodzaj="wplata")

	def uruchom(self, *args):
		out = StringIO()
		call_command("anonimizuj_dane", *args, stdout=out)
		return out.getvalue()

	def test_podglad_nic_nie_zmienia(self):
		out = self.uruchom("--dry-run")
		self.assertIn("podgląd", out)
		self.assertEqual(Dane_Dodatkowe.objects.count(), 3)
		self.z_stary.refresh_from_db()
		self.assertEqual(self.z_stary.imie, "Jan")

	def test_usuwa_i_anonimizuje_po_okresie(self):
		stary_token = self.z_stary.token
		self.uruchom()
		self.assertEqual(
			set(Dane_Dodatkowe.objects.values_list("zgloszenie_id", flat=True)), {self.z_nowy.pk}
		)
		self.z_stary.refresh_from_db()
		self.assertNotEqual(self.z_stary.imie, "Jan")
		self.assertNotIn("Kowalski", self.z_stary.nazwisko)
		self.assertIsNone(self.z_stary.uwagi)
		self.assertEqual(self.z_stary.data_urodzenia, date(1990, 1, 1))
		self.assertNotEqual(self.z_stary.token, stary_token)
		self.assertIsNotNone(self.z_stary.zanonimizowano)
		# wpłata zostaje (dokumentacja finansowa)
		self.assertEqual(self.z_stary.suma_wplat, 500)
		# zgłoszenia w okresie retencji bez zmian
		self.z_sredni.refresh_from_db()
		self.assertEqual(self.z_sredni.imie, "Jan")

	def test_stary_link_nie_dziala(self):
		stary_token = self.z_stary.token
		self.uruchom()
		self.assertEqual(self.client.get(f"/zgloszenie/{stary_token}/").status_code, 404)

	def test_bez_maili(self):
		from django.core import mail
		mail.outbox.clear()
		self.uruchom()
		self.assertEqual(len(mail.outbox), 0)
