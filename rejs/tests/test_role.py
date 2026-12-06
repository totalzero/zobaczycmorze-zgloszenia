"""Role w panelu, kapitan, archiwum, lista rezerwowa, rezygnacja, ponaglenia, Crew List."""
import io
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from rejs import poczta, uprawnienia
from rejs.models import Dane_Dodatkowe, Mail, Rejs, Stanowisko, Wplata, Zdarzenie, Zgloszenie

from .fabryki import dane_formularza, dzis, utworz_rejs, utworz_zgloszenie

PESEL = "90051012345"


def konto(nazwa, *role, superuser=False):
	if superuser:
		return User.objects.create_superuser(nazwa, f"{nazwa}@example.com", "haslo-123-abc")
	u = User.objects.create_user(nazwa, f"{nazwa}@example.com", "haslo-123-abc", is_staff=True)
	for r in role:
		u.groups.add(Group.objects.get(name=r))
	return u


def dane_dodatkowe(zgl, **pola):
	d = {"poz1": PESEL, "poz2": "paszport", "poz3": "AB1234567", "pos4": "Gdańsk", "pos5": "polskie",
		"pos6": zgl.rejs.do + timedelta(days=400), "pos7": "Polska", "kontakt_alarmowy": "Anna", "kontakt_alarmowy_telefon": "600100200"}
	d.update(pola)
	return Dane_Dodatkowe.objects.create(zgloszenie=zgl, **d)


class RoleTests(TestCase):
	def setUp(self):
		self.rejs_a = utworz_rejs(nazwa="Rejs A")
		self.rejs_b = utworz_rejs(nazwa="Rejs B")
		self.archiwalny = utworz_rejs(nazwa="Rejs stary", od=dzis() - timedelta(days=60))
		self.zgl_a = utworz_zgloszenie(self.rejs_a, status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)
		self.zgl_b = utworz_zgloszenie(self.rejs_b, imie="Ola", email="ola@example.com")
		self.zgl_old = utworz_zgloszenie(self.archiwalny, imie="Stary", email="s@example.com")
		dane_dodatkowe(self.zgl_a)
		self.kapitan = konto("kapitan", uprawnienia.KAPITAN)
		self.rejs_a.kapitanowie.add(self.kapitan)

	def test_grupy_istnieja(self):
		self.assertEqual(set(Group.objects.values_list("name", flat=True)), set(uprawnienia.ROLE))

	def test_kapitan_widzi_tylko_swoj_rejs(self):
		self.client.force_login(self.kapitan)
		html = self.client.get(reverse("admin:rejs_zgloszenie_changelist") + "?okres=wszystkie").content.decode()
		self.assertIn(f"/admin/rejs/zgloszenie/{self.zgl_a.pk}/change/", html)
		self.assertNotIn(f"/admin/rejs/zgloszenie/{self.zgl_b.pk}/change/", html)
		self.assertEqual(self.client.get(reverse("admin:rejs_zgloszenie_change", args=[self.zgl_b.pk])).status_code, 302)

	def test_kapitan_dane_wrazliwe_tylko_swojej_zalogi(self):
		self.client.force_login(self.kapitan)
		d = self.zgl_a.dane_dodatkowe
		html = self.client.get(reverse("admin:rejs_dane_dodatkowe_change", args=[d.pk])).content.decode()
		self.assertIn(PESEL, html)
		self.assertTrue(Zdarzenie.objects.filter(kategoria="dane_wrazliwe", kto="kapitan").exists())
		inny = konto("kapitan2", uprawnienia.KAPITAN)
		self.rejs_b.kapitanowie.add(inny)
		self.client.force_login(inny)
		self.assertNotEqual(self.client.get(reverse("admin:rejs_dane_dodatkowe_change", args=[d.pk])).status_code, 200)

	def test_kapitan_zmienia_swoj_rejs_bez_listy_kapitanow(self):
		self.client.force_login(self.kapitan)
		r = self.client.get(reverse("admin:rejs_rejs_change", args=[self.rejs_a.pk]))
		self.assertEqual(r.status_code, 200)
		form = r.context["adminform"].form
		self.assertIn("statek_nazwa", form.fields)
		self.assertIn("cena", form.fields)
		self.assertNotIn("kapitanowie", form.fields)

	def test_kapitan_zaklada_rejs_i_zostaje_kapitanem(self):
		self.client.force_login(self.kapitan)
		url = reverse("admin:rejs_rejs_add")
		r = self.client.get(url)
		self.assertEqual(r.status_code, 200)
		self.assertNotIn("kapitanowie", r.context["adminform"].form.fields)
		dane = {
			"nazwa": "Rejs kapitana", "od": (dzis() + timedelta(days=90)).isoformat(), "do": (dzis() + timedelta(days=99)).isoformat(),
			"start": "Gdynia", "koniec": "Kłajpeda", "cena": "1500", "zaliczka": "500", "opis": "opis", "aktywna_rekrutacja": "on",
			"crew_list_kierunek": Rejs._meta.get_field("crew_list_kierunek").default,
		}
		for f in r.context["adminform"].form.fields:
			dane.setdefault(f, "")
		for inline in r.context["inline_admin_formsets"]:
			p = inline.formset.prefix
			dane.update({f"{p}-TOTAL_FORMS": "0", f"{p}-INITIAL_FORMS": "0"})
		r = self.client.post(url, dane)
		self.assertEqual(r.status_code, 302, r.context and r.context["errors"])
		rejs = Rejs.objects.get(nazwa="Rejs kapitana")
		self.assertEqual(list(rejs.kapitanowie.all()), [self.kapitan])
		html = self.client.get(reverse("admin:rejs_rejs_changelist")).content.decode()
		self.assertIn("Rejs kapitana", html)

	def test_kapitan_pelny_dostep_do_swoich_rejsow(self):
		from rejs.models import SzablonMaila

		w_a = Wplata.objects.create(zgloszenie=self.zgl_a, kwota=Decimal("100"))
		w_b = Wplata.objects.create(zgloszenie=self.zgl_b, kwota=Decimal("200"))
		self.client.force_login(self.kapitan)
		html = self.client.get(reverse("admin:rejs_wplata_changelist") + "?okres=wszystkie").content.decode()
		self.assertIn(f"/admin/rejs/wplata/{w_a.pk}/change/", html)
		self.assertNotIn(f"/admin/rejs/wplata/{w_b.pk}/change/", html)
		self.assertNotEqual(self.client.get(reverse("admin:rejs_wplata_change", args=[w_b.pk])).status_code, 200)
		# wpłata do swojego zgłoszenia tak, do cudzego nie
		dane = {"zgloszenie": self.zgl_a.pk, "kwota": "300", "rodzaj": "wplata", "data_0": dzis().isoformat(), "data_1": "12:00:00", "opis": "przelew"}
		self.assertEqual(self.client.post(reverse("admin:rejs_wplata_add"), dane).status_code, 302)
		self.assertEqual(self.client.post(reverse("admin:rejs_wplata_add"), {**dane, "zgloszenie": self.zgl_b.pk}).status_code, 200)
		self.assertFalse(Wplata.objects.filter(zgloszenie=self.zgl_b, kwota=300).exists())
		self.assertEqual(self.client.get(reverse("admin:rejs_platnoscpayu_changelist")).status_code, 200)
		# szablony maili
		szablon = SzablonMaila.objects.get(kod=SzablonMaila.WPLATA)
		r = self.client.post(reverse("admin:rejs_szablonmaila_change", args=[szablon.pk]), {"temat": "Dziękujemy za wpłatę", "tresc": "Dzień dobry {{ imie }}"})
		self.assertEqual(r.status_code, 302)
		self.assertEqual(SzablonMaila.objects.get(pk=szablon.pk).temat, "Dziękujemy za wpłatę")
		# zgłoszenia swojego rejsu: zmiana i usuwanie, cudzych nie
		r = self.client.get(reverse("admin:rejs_zgloszenie_change", args=[self.zgl_a.pk]))
		self.assertContains(r, 'name="_save"')
		self.assertEqual(self.client.get(reverse("admin:rejs_zgloszenie_delete", args=[self.zgl_a.pk])).status_code, 200)
		self.assertNotEqual(self.client.get(reverse("admin:rejs_zgloszenie_delete", args=[self.zgl_b.pk])).status_code, 200)

	def test_kapitan_zmienia_swoj_zakonczony_rejs(self):
		self.archiwalny.kapitanowie.add(self.kapitan)
		self.client.force_login(self.kapitan)
		self.assertContains(self.client.get(reverse("admin:rejs_rejsarchiwalny_change", args=[self.archiwalny.pk])), 'name="_save"')
		self.assertContains(self.client.get(reverse("admin:rejs_zgloszenie_change", args=[self.zgl_old.pk])), 'name="_save"')
		inny = konto("kapitan2", uprawnienia.KAPITAN)
		self.client.force_login(inny)
		self.assertNotEqual(self.client.get(reverse("admin:rejs_rejsarchiwalny_change", args=[self.archiwalny.pk])).status_code, 200)

	def test_kapitan_nie_zmienia_cudzego_rejsu(self):
		self.client.force_login(self.kapitan)
		self.assertNotEqual(self.client.get(reverse("admin:rejs_rejs_change", args=[self.rejs_b.pk])).status_code, 200)

	def test_koordynator_bez_pesel_i_dziennika(self):
		k = konto("koord", uprawnienia.KOORDYNATOR)
		self.client.force_login(k)
		d = self.zgl_a.dane_dodatkowe
		html = self.client.get(reverse("admin:rejs_dane_dodatkowe_change", args=[d.pk])).content.decode()
		self.assertNotIn(PESEL, html)
		self.assertEqual(self.client.get(reverse("admin:rejs_zdarzenie_changelist")).status_code, 403)
		self.assertEqual(self.client.get(reverse("admin:rejs_zgloszenie_change", args=[self.zgl_b.pk])).status_code, 200)

	def test_ksiegowy_bez_danych_o_zdrowiu(self):
		k = konto("ksieg", uprawnienia.KSIEGOWY)
		self.client.force_login(k)
		r = self.client.get(reverse("admin:rejs_zgloszenie_change", args=[self.zgl_a.pk]))
		self.assertEqual(r.status_code, 200)
		self.assertNotContains(r, "niewidomy")
		self.assertNotContains(r, "ul. Morska")
		r = self.client.post(reverse("admin:rejs_rejs_changelist"), {"action": "generate_report", "_selected_action": [self.rejs_a.pk]})
		wb = load_workbook(io.BytesIO(r.content))
		self.assertNotIn("Crew List", wb.sheetnames)
		self.assertNotIn("Wachty", wb.sheetnames)

	def test_operator_tylko_podglad(self):
		o = konto("oper", uprawnienia.OPERATOR)
		self.client.force_login(o)
		html = self.client.get(reverse("admin:rejs_zgloszenie_changelist") + "?okres=wszystkie").content.decode()
		self.assertIn(f"/admin/rejs/zgloszenie/{self.zgl_a.pk}/change/", html)
		self.assertIn(f"/admin/rejs/zgloszenie/{self.zgl_b.pk}/change/", html)
		r = self.client.get(reverse("admin:rejs_zgloszenie_change", args=[self.zgl_a.pk]))
		self.assertEqual(r.status_code, 200)
		self.assertNotContains(r, 'name="_save"')
		self.assertNotContains(r, PESEL)
		w = Wplata.objects.create(zgloszenie=self.zgl_a, kwota=Decimal("100"))
		self.assertEqual(self.client.get(reverse("admin:rejs_wplata_changelist")).status_code, 200)
		r = self.client.get(reverse("admin:rejs_wplata_change", args=[w.pk]))
		self.assertNotContains(r, 'name="_save"')
		self.assertEqual(self.client.post(reverse("admin:rejs_wplata_change", args=[w.pk]), {"kwota": "999"}).status_code, 403)
		self.assertEqual(self.client.get(reverse("admin:rejs_wplata_add")).status_code, 403)
		self.assertEqual(self.client.get(reverse("admin:rejs_dane_dodatkowe_change", args=[self.zgl_a.dane_dodatkowe.pk])).status_code, 403)
		self.assertEqual(self.client.get(reverse("admin:rejs_dane_dodatkowe_changelist")).status_code, 403)

	def test_ksiegowy_edytuje_wplaty(self):
		k = konto("ksieg", uprawnienia.KSIEGOWY)
		self.client.force_login(k)
		self.assertEqual(self.client.get(reverse("admin:rejs_wplata_add")).status_code, 200)
		self.assertEqual(self.client.get(reverse("admin:rejs_dane_dodatkowe_changelist")).status_code, 403)

	def test_archiwum(self):
		k = konto("koord", uprawnienia.KOORDYNATOR)
		self.client.force_login(k)
		html = self.client.get(reverse("admin:rejs_rejs_changelist")).content.decode()
		self.assertNotIn("Rejs stary", html)
		html = self.client.get(reverse("admin:rejs_rejsarchiwalny_changelist")).content.decode()
		self.assertIn("Rejs stary", html)
		# zgłoszenie z archiwum: tylko podgląd
		r = self.client.get(reverse("admin:rejs_zgloszenie_change", args=[self.zgl_old.pk]))
		self.assertEqual(r.status_code, 200)
		self.assertNotContains(r, 'name="_save"')
		# lista zgłoszeń domyślnie bez archiwum
		html = self.client.get(reverse("admin:rejs_zgloszenie_changelist")).content.decode()
		self.assertNotIn(f"/admin/rejs/zgloszenie/{self.zgl_old.pk}/change/", html)

	def test_podglad_archiwum_tylko_zakonczone(self):
		p = konto("arch", uprawnienia.PODGLAD_ARCHIWUM)
		self.client.force_login(p)
		html = self.client.get(reverse("admin:rejs_zgloszenie_changelist") + "?okres=wszystkie").content.decode()
		self.assertIn(f"/admin/rejs/zgloszenie/{self.zgl_old.pk}/change/", html)
		self.assertNotIn(f"/admin/rejs/zgloszenie/{self.zgl_b.pk}/change/", html)

	def test_administrator_nie_nadaje_superuzytkownika(self):
		a = konto("adm", uprawnienia.ADMINISTRATOR)
		self.client.force_login(a)
		r = self.client.get(reverse("admin:auth_user_change", args=[self.kapitan.pk]))
		self.assertEqual(r.status_code, 200)
		self.assertNotIn("is_superuser", r.context["adminform"].form.fields)


class ZapisyTests(TestCase):
	def test_limit_miejsc_lista_rezerwowa(self):
		rejs = utworz_rejs(limit_miejsc=1)
		utworz_zgloszenie(rejs)
		mail.outbox.clear()
		self.client.post(reverse("zgloszenie_utworz", args=[rejs.pk]), dane_formularza(imie="Ewa", email="ewa@example.com"))
		zgl = Zgloszenie.objects.get(imie="Ewa")
		self.assertEqual(zgl.status, Zgloszenie.STATUS_REZERWOWA)
		self.assertEqual(len(mail.outbox), 1)
		self.assertIn("rezerwow", mail.outbox[0].subject)
		self.assertTrue(Zgloszenie.objects.get(pk=zgl.pk).mail_potwierdzenia_wyslany)
		html = self.client.get(zgl.get_absolute_url()).content.decode()
		self.assertIn("liście rezerwowej", html)
		self.assertNotIn("przez PayU", html)

	def test_termin_zapisow(self):
		rejs = utworz_rejs(termin_zapisow=dzis() - timedelta(days=1))
		r = self.client.get(reverse("zgloszenie_utworz", args=[rejs.pk]))
		self.assertEqual(r.status_code, 302)
		self.assertNotContains(self.client.get(reverse("index")), "Rejs testowy")

	def test_rezygnacja(self):
		rejs = utworz_rejs()
		zgl = utworz_zgloszenie(rejs)
		mail.outbox.clear()
		url = reverse("rezygnacja", args=[zgl.token])
		self.assertContains(self.client.get(url), "Czy na pewno")
		self.client.post(url, {"potwierdzam": "tak"})
		zgl.refresh_from_db()
		self.assertEqual(zgl.status, Zgloszenie.STATUS_REZYGNACJA)
		self.assertIsNotNone(zgl.data_rezygnacji)
		self.assertIn("rezygnacji", mail.outbox[-1].subject)
		self.assertTrue(Zdarzenie.objects.filter(kategoria="uczestnik", zgloszenie=zgl).exists())
		# drugi raz się nie da
		self.assertEqual(self.client.get(url).status_code, 302)

	def test_po_rejsie(self):
		rejs = utworz_rejs(od=dzis() - timedelta(days=30))
		zgl = utworz_zgloszenie(rejs, status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)
		html = self.client.get(zgl.get_absolute_url()).content.decode()
		self.assertIn("Rejs zakończył się", html)
		self.assertNotIn("Zrezygnuj", html)
		self.assertEqual(self.client.get(reverse("dane_dodatkowe_form", args=[zgl.token])).status_code, 302)

	def test_braki_crew_list(self):
		rejs = utworz_rejs()
		zgl = utworz_zgloszenie(rejs, status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)
		self.assertTrue(zgl.brakujace_dane_crew_list())
		d = dane_dodatkowe(zgl, pos7="")
		zgl.refresh_from_db()
		self.assertEqual(zgl.brakujace_dane_crew_list(), ["państwo wydania dokumentu"])
		self.assertFalse(d.kompletne)
		d.pos7 = "Polska"
		d.pos6 = rejs.do - timedelta(days=1)
		d.save()
		zgl.refresh_from_db()
		self.assertIn("ważny dokument", zgl.brakujace_dane_crew_list()[0])


class PanelZgloszenTests(TestCase):
	def setUp(self):
		self.admin = konto("admin", superuser=True)
		self.client.force_login(self.admin)
		self.rejs = utworz_rejs()
		self.zgl = utworz_zgloszenie(self.rejs, status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)
		self.zgl2 = utworz_zgloszenie(self.rejs, imie="Ola", email="ola@example.com")
		Wplata.objects.create(zgloszenie=self.zgl, kwota=Decimal("500"))

	def test_stan_platnosci_kolumna_i_filtr(self):
		url = reverse("admin:rejs_zgloszenie_changelist")
		html = self.client.get(url).content.decode()
		self.assertIn("zaliczka wpłacona (500,00 zł)", html)
		self.assertIn("brak wpłat", html)
		html = self.client.get(url + "?platnosci=brak").content.decode()
		self.assertIn(f"/admin/rejs/zgloszenie/{self.zgl2.pk}/change/", html)
		self.assertNotIn(f"/admin/rejs/zgloszenie/{self.zgl.pk}/change/", html)
		self.assertEqual(self.client.get(url + "?o=9").status_code, 200)

	def test_wyszukiwanie_po_mailu(self):
		html = self.client.get(reverse("admin:rejs_zgloszenie_changelist") + "?q=ola@example").content.decode()
		self.assertIn(f"/admin/rejs/zgloszenie/{self.zgl2.pk}/change/", html)
		self.assertNotIn(f"/admin/rejs/zgloszenie/{self.zgl.pk}/change/", html)

	def test_ponaglenia_w_kolejce(self):
		mail.outbox.clear()
		url = reverse("admin:rejs_zgloszenie_changelist")
		self.client.post(url, {"action": "ponaglenie_doplata", "_selected_action": [self.zgl.pk, self.zgl2.pk]})
		self.client.post(url, {"action": "ponaglenie_zaliczka", "_selected_action": [self.zgl.pk, self.zgl2.pk]})
		self.assertEqual(Mail.objects.filter(rodzaj="ponaglenie_doplata", status=Mail.OCZEKUJE).count(), 1)
		self.assertEqual(Mail.objects.filter(rodzaj="ponaglenie_zaliczka").get().zgloszenie, self.zgl2)
		poczta.wyslij_kolejke()
		self.assertEqual(len(mail.outbox), 2)
		self.assertIn("1000,00", [m for m in mail.outbox if "dopłacie" in m.subject][0].body)

	def test_mail_do_wybranych(self):
		url = reverse("admin:rejs_zgloszenie_changelist")
		r = self.client.post(url, {"action": "mail_do_wybranych", "_selected_action": [self.zgl.pk, self.zgl2.pk]})
		self.assertContains(r, "Adresatów: 2")
		r = self.client.post(url, {"action": "mail_do_wybranych", "_selected_action": [self.zgl.pk, self.zgl2.pk], "temat": "Zbiórka", "tresc": "Cześć {{ imie }}!", "wyslij": "1"})
		self.assertEqual(r.status_code, 302)
		self.assertEqual(set(Mail.objects.filter(temat="Zbiórka").values_list("tresc_txt", flat=True).first().split("\n")[:1]), {"Cześć Jan!"})
		self.assertEqual(Mail.objects.filter(temat="Zbiórka").count(), 2)

	def test_historia_uczestnika(self):
		inny = utworz_rejs(nazwa="Rejs inny")
		utworz_zgloszenie(inny)
		r = self.client.get(reverse("admin:rejs_zgloszenie_change", args=[self.zgl.pk]))
		self.assertContains(r, "Rejs inny")

	def test_podsumowanie_rejsu(self):
		r = self.client.get(reverse("admin:rejs_rejs_change", args=[self.rejs.pk]))
		self.assertContains(r, "zakwalifikowani: brakuje")
		self.assertContains(r, "1000,00 zł")

	def test_data_przelewu(self):
		w = Wplata.objects.create(zgloszenie=self.zgl2, kwota=Decimal("100"), data=date(2026, 1, 5))
		self.assertEqual(w.data.year, 2026)
		self.assertIsNotNone(w.wprowadzono)

	def test_stanowiska(self):
		self.assertEqual(self.zgl.stanowisko.nazwa, "załogant")
		self.assertTrue(Stanowisko.objects.filter(nazwa_en="Master").exists())

	def test_crew_list_fal5(self):
		self.rejs.statek_nazwa = "Zawisza Czarny"
		self.rejs.statek_bandera = "Poland"
		self.rejs.save()
		dane_dodatkowe(self.zgl)
		r = self.client.post(reverse("admin:rejs_rejs_changelist"), {"action": "generate_report", "_selected_action": [self.rejs.pk]})
		ws = load_workbook(io.BytesIO(r.content))["Crew List"]
		tekst = " ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)
		for oczekiwane in ("Zawisza Czarny", "Poland", "1.2 IMO number", "Issuing State of identity document", "Trainee", "Polska", "14. Date and signature"):
			self.assertIn(oczekiwane, tekst)
		self.assertNotIn("Age", tekst)
