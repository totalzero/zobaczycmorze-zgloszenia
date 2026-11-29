"""Panel administracyjny: wachty (K3), dane wrażliwe (K4)."""
import io
import re
from datetime import date, timedelta

from django.contrib.auth.models import Permission, User
from django.core import mail
from django.test import TestCase
from openpyxl import load_workbook

from rejs.models import Dane_Dodatkowe, Rejs, Wachta, Zgloszenie
from rejs.tests.fabryki import utworz_rejs, utworz_zgloszenie

PESEL = "90051012345"
PASZPORT = "AB1234567"


def formularz_z_get(html):
	"""Odtwarza dane POST tak, jak wysłałaby je przeglądarka bez zmian."""
	dane = {}
	for m in re.finditer(r"<input[^>]*>", html):
		tag = m.group(0)
		name = re.search(r'\sname="([^"]+)"', tag)
		if not name:
			continue
		typ = re.search(r'type="([^"]+)"', tag)
		typ = typ.group(1) if typ else "text"
		if typ in ("submit", "button", "file"):
			continue
		if typ == "checkbox" and "checked" not in tag:
			continue
		val = re.search(r'value="([^"]*)"', tag)
		dane.setdefault(name.group(1), []).append(val.group(1) if val else ("on" if typ == "checkbox" else ""))
	for m in re.finditer(r'<select[^>]*\sname="([^"]+)"[^>]*>(.*?)</select>', html, re.S):
		wybrane = re.findall(r'<option value="([^"]*)"[^>]*selected', m.group(2))
		if wybrane:
			dane[m.group(1)] = wybrane
	for m in re.finditer(r'<textarea[^>]*\sname="([^"]+)"[^>]*>(.*?)</textarea>', html, re.S):
		dane[m.group(1)] = [m.group(2).strip()]
	return dane


class WachtyTests(TestCase):
	def setUp(self):
		self.admin = User.objects.create_superuser("admin", "a@example.com", "haslo-admina-123")
		self.client.force_login(self.admin)
		self.rejs = utworz_rejs()
		self.wachta = Wachta.objects.create(rejs=self.rejs, nazwa="Alfa")
		self.zgl = utworz_zgloszenie(self.rejs)
		self.zgl.wachta = self.wachta
		self.zgl.save()
		self.inny = utworz_zgloszenie(self.rejs, imie="Anna", email="anna@example.com")
		mail.outbox.clear()

	def test_zapis_rejsu_nie_czysci_wacht(self):
		url = f"/admin/rejs/rejs/{self.rejs.pk}/change/"
		html = self.client.get(url).content.decode()
		dane = formularz_z_get(html)
		dane["_save"] = ["Zapisz"]
		response = self.client.post(url, dane)
		self.assertEqual(response.status_code, 302, response.content.decode()[:3000])
		self.zgl.refresh_from_db()
		self.assertEqual(self.zgl.wachta_id, self.wachta.pk)
		self.assertEqual(len(mail.outbox), 0)

	def test_ogloszenie_przez_strone_rejsu_nie_zmienia_wacht(self):
		url = f"/admin/rejs/rejs/{self.rejs.pk}/change/"
		dane = formularz_z_get(self.client.get(url).content.decode())
		dane["ogloszenia-TOTAL_FORMS"] = ["1"]
		dane["ogloszenia-0-tytul"] = ["Zbiórka"]
		dane["ogloszenia-0-text"] = ["O 8:00 w porcie"]
		dane["ogloszenia-0-rejs"] = [str(self.rejs.pk)]
		response = self.client.post(url, dane)
		self.assertEqual(response.status_code, 302)
		self.zgl.refresh_from_db()
		self.assertEqual(self.zgl.wachta_id, self.wachta.pk)
		self.assertEqual(self.rejs.ogloszenia.count(), 1)

	def test_strona_wachty_obecni_na_liscie_i_zmiana(self):
		url = f"/admin/rejs/wachta/{self.wachta.pk}/change/"
		response = self.client.get(url)
		self.assertEqual(response.status_code, 200)
		html = response.content.decode()
		self.assertRegex(html, rf'<option value="{self.zgl.pk}" selected')
		# zapis bez zmian: nic się nie zmienia, brak maili
		dane = formularz_z_get(html)
		dane["_save"] = ["Zapisz"]
		self.assertEqual(self.client.post(url, dane).status_code, 302)
		self.zgl.refresh_from_db()
		self.assertEqual(self.zgl.wachta_id, self.wachta.pk)
		self.assertEqual(len(mail.outbox), 0)
		# dodanie drugiej osoby i usunięcie pierwszej
		dane["czlonkowie"] = [str(self.inny.pk)]
		self.assertEqual(self.client.post(url, dane).status_code, 302)
		self.zgl.refresh_from_db()
		self.inny.refresh_from_db()
		self.assertIsNone(self.zgl.wachta_id)
		self.assertEqual(self.inny.wachta_id, self.wachta.pk)
		self.assertEqual(len(mail.outbox), 1)


class DaneWrazliweTests(TestCase):
	def setUp(self):
		self.rejs = utworz_rejs()
		self.zgl = utworz_zgloszenie(self.rejs, status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)
		Dane_Dodatkowe.objects.create(
			zgloszenie=self.zgl, poz1=PESEL, poz2="paszport", poz3=PASZPORT,
			pos4="Gdańsk", pos5="polskie", pos6=date.today() + timedelta(days=900),
		)

	def konto(self, *uprawnienia):
		u = User.objects.create_user("wolontariusz", "w@example.com", "haslo-123-abc", is_staff=True)
		for kod in uprawnienia:
			u.user_permissions.add(Permission.objects.get(codename=kod))
		self.client.force_login(u)
		return u

	def raport(self):
		return self.client.post("/admin/rejs/rejs/", {
			"action": "generate_report", "_selected_action": [self.rejs.pk],
		})

	def arkusze(self, response):
		wb = load_workbook(io.BytesIO(response.content))
		tekst = " ".join(
			str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None
		)
		return wb, tekst

	def test_tylko_podglad_raport_bez_danych_wrazliwych(self):
		self.konto("view_rejs")
		wb, tekst = self.arkusze(self.raport())
		self.assertNotIn("Dane wrażliwe", wb.sheetnames)
		self.assertNotIn(PESEL, tekst)

	def test_uprawnienie_export_nie_wystarcza(self):
		# dane wrażliwe tylko kapitan rejsu i główny administrator (plan 20.11)
		self.konto("view_rejs", "change_rejs", "export_sensitive_data")
		wb, tekst = self.arkusze(self.raport())
		self.assertNotIn(PESEL, tekst)

	def test_bez_uprawnienia_raport_bez_dokumentow(self):
		self.konto("view_rejs", "change_rejs")
		response = self.raport()
		self.assertEqual(response.status_code, 200)
		wb, tekst = self.arkusze(response)
		self.assertNotIn("Dane wrażliwe", wb.sheetnames)
		self.assertIn("Crew List", wb.sheetnames)
		self.assertNotIn(PASZPORT, tekst)
		self.assertNotIn(PESEL, tekst)
		self.assertNotIn("Gdańsk", tekst)
		self.assertNotIn("Number of identity document", tekst)

	def kapitan(self):
		from django.contrib.auth.models import Group
		from rejs.uprawnienia import KAPITAN
		u = User.objects.create_user("kapitan", "k@example.com", "haslo-123-abc", is_staff=True)
		u.groups.add(Group.objects.get(name=KAPITAN))
		self.rejs.kapitanowie.add(u)
		self.client.force_login(u)
		return u

	def test_kapitan_rejsu_pelny_raport(self):
		self.kapitan()
		wb, tekst = self.arkusze(self.raport())
		self.assertIn("Dane wrażliwe", wb.sheetnames)
		self.assertIn(PASZPORT, tekst)
		self.assertIn(PESEL, tekst)

	def test_lista_danych_dodatkowych_maskowana(self):
		admin = User.objects.create_superuser("admin", "a@example.com", "haslo-admina-123")
		self.client.force_login(admin)
		html = self.client.get("/admin/rejs/dane_dodatkowe/").content.decode()
		self.assertNotIn(PESEL, html)
		self.assertNotIn(PASZPORT, html)
		self.assertIn("*******2345", html)

	def test_szczegoly_bez_uprawnienia_maskowane(self):
		self.konto("view_dane_dodatkowe")
		d = self.zgl.dane_dodatkowe
		html = self.client.get(f"/admin/rejs/dane_dodatkowe/{d.pk}/change/").content.decode()
		self.assertNotIn(PESEL, html)
		self.assertNotIn(PASZPORT, html)

	def test_szczegoly_kapitan_pelne(self):
		self.kapitan()
		d = self.zgl.dane_dodatkowe
		html = self.client.get(f"/admin/rejs/dane_dodatkowe/{d.pk}/change/").content.decode()
		self.assertIn(PESEL, html)

	def test_lista_zgloszen_bez_tokenu_i_wzroku(self):
		admin = User.objects.create_superuser("admin", "a@example.com", "haslo-admina-123")
		self.client.force_login(admin)
		html = self.client.get("/admin/rejs/zgloszenie/").content.decode()
		self.assertNotIn(str(self.zgl.token), html)
		self.assertNotIn("niewidomy", html)

	def test_maskowanie_krotkich_wartosci(self):
		d = Dane_Dodatkowe(poz1="12", poz3="")
		self.assertEqual(d.masked_pesel, "**")
		self.assertEqual(d.masked_dokument, "")
		self.assertEqual(Dane_Dodatkowe(poz1=PESEL).masked_pesel, "*******2345")
