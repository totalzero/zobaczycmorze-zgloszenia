"""Szyfrowanie danych wrażliwych kluczem publicznym rejsu (etap 7)."""
import re

from django.contrib.auth.models import Group, User
from django.db import connection
from django.test import TestCase
from django.urls import reverse

from rejs import klucze, szyfrowanie as sz
from rejs.models import Dane_Dodatkowe, DostepDoRejsu, KluczKonta, Ustawienia, Zaszyfrowane, Zgloszenie
from rejs.reports.builder import RaportRejsuBuilder
from rejs.uprawnienia import KAPITAN

from .fabryki import utworz_rejs, utworz_zgloszenie
from .test_wazne import PESEL_OK, dane_dd

HASLO_ADMINA = "Morze-admin-2026!"
HASLO_KAPITANA = "Kapitan-statku-2026!"


def surowe(pk, pole="poz1"):
	with connection.cursor() as c:
		c.execute(f"SELECT {pole} FROM rejs_dane_dodatkowe WHERE id = %s", [pk])
		return c.fetchone()[0]


class PodstawyTests(TestCase):
	def test_szyfrogram_powiazany_z_polem(self):
		prywatny, publiczny = sz.nowa_para()
		s = sz.zaszyfruj_dla(publiczny, b"90051012345", "dane:1:poz1")
		self.assertEqual(sz.odszyfruj(prywatny, s, "dane:1:poz1"), b"90051012345")
		with self.assertRaises(sz.BladSzyfrowania):
			sz.odszyfruj(prywatny, s, "dane:2:poz1")
		with self.assertRaises(sz.BladSzyfrowania):
			sz.odszyfruj(sz.nowa_para()[0], s, "dane:1:poz1")

	def test_klucz_awaryjny_jako_tekst(self):
		prywatny, _ = sz.nowa_para()
		self.assertEqual(sz.tekst_na_klucz(sz.klucz_na_tekst(prywatny).lower()), prywatny)

	def test_haslo(self):
		prywatny, _ = sz.nowa_para()
		sol, zamkniety = sz.zamknij_haslem(prywatny, "abc")
		self.assertEqual(sz.otworz_haslem(sol, zamkniety, "abc"), prywatny)
		with self.assertRaises(sz.BladSzyfrowania):
			sz.otworz_haslem(sol, zamkniety, "abd")


class ObiegTests(TestCase):
	def setUp(self):
		self.admin = User.objects.create_superuser("adminzm", "a@example.com", HASLO_ADMINA)
		self.rejs = utworz_rejs()
		self.zgl = utworz_zgloszenie(self.rejs, status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)
		self.url_dd = reverse("dane_dodatkowe_form", kwargs={"token": self.zgl.token})
		# dane zapisane przed włączeniem szyfrowania (Fernet)
		self.assertEqual(self.client.post(self.url_dd, dane_dd()).status_code, 302)
		self.dd = Dane_Dodatkowe.objects.get()
		self.assertFalse(surowe(self.dd.pk).startswith(sz.PREFIKS))

	def zaloguj(self, login, haslo):
		self.client.logout()
		r = self.client.post(reverse("admin:login"), {"username": login, "password": haslo, "next": reverse("admin:index")})
		self.assertEqual(r.status_code, 302)

	def wlacz(self):
		self.zaloguj("adminzm", HASLO_ADMINA)
		r = self.client.post(reverse("admin:rejs_ustawienia_wlacz_szyfrowanie"), {"potwierdzam": "tak"})
		self.assertEqual(r.status_code, 200)
		return re.search(r"((?:[A-Z2-7]{1,4} ){12}[A-Z2-7]{1,4})", r.content.decode()).group(1)

	def test_wlaczenie_szyfruje_istniejace_dane(self):
		self.wlacz()
		self.assertTrue(KluczKonta.objects.filter(uzytkownik=self.admin).exists())
		self.assertTrue(Ustawienia.biezace().klucz_awaryjny)
		self.assertTrue(surowe(self.dd.pk).startswith(sz.PREFIKS))
		self.assertTrue(surowe(self.dd.pk, "kontakt_alarmowy").startswith(sz.PREFIKS))
		d = Dane_Dodatkowe.objects.get()
		self.assertIsInstance(d.poz1, Zaszyfrowane)
		self.assertTrue(d.kompletne)
		# główny administrator widzi dane w panelu
		r = self.client.get(reverse("admin:rejs_dane_dodatkowe_change", args=[d.pk]))
		self.assertContains(r, PESEL_OK)
		self.assertContains(r, "Anna Kowalska")

	def test_bez_klucza_w_sesji_prosi_o_haslo(self):
		self.wlacz()
		url = reverse("admin:rejs_dane_dodatkowe_change", args=[self.dd.pk])
		# jak po zamknięciu przeglądarki: sesja jest, ciasteczka z kluczem nie ma
		del self.client.cookies[sz.COOKIE]
		r = self.client.get(url)
		self.assertEqual(r.status_code, 302)
		self.assertTrue(r["Location"].startswith(reverse("admin:login")))
		self.assertNotIn("_auth_user_id", self.client.session)
		r = self.client.post(r["Location"], {"username": "adminzm", "password": HASLO_ADMINA, "next": url}, follow=True)
		self.assertContains(r, PESEL_OK)

	def test_bez_klucza_koordynator_nie_jest_wylogowany(self):
		self.wlacz()
		koord = User.objects.create_user("koord", password="Koordynator-2026!", is_staff=True)
		koord.groups.add(Group.objects.get(name="Koordynator"))
		self.client.logout()
		self.client.force_login(koord)
		self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)

	def test_nowe_dane_od_razu_zaszyfrowane_i_poprawka_bez_zmian(self):
		self.wlacz()
		self.client.logout()
		r = self.client.get(self.url_dd)
		self.assertNotContains(r, PESEL_OK)
		# poprawka tylko numeru dokumentu: reszta zostaje
		pusto = {k: "" for k in Dane_Dodatkowe.POLA_SZYFROWANE}
		r = self.client.post(self.url_dd, {**pusto, "poz3": "XY999", "pos6": dane_dd()["pos6"]})
		self.assertEqual(r.status_code, 302, r.content.decode()[:3000])
		d = Dane_Dodatkowe.objects.get()
		self.assertTrue(surowe(d.pk, "poz3").startswith(sz.PREFIKS))
		klucz = klucze.klucz_rejsu(self._zadanie_admina(), self.rejs)
		d.odszyfruj(klucz)
		self.assertEqual((d.poz1, d.poz3, d.kontakt_alarmowy_telefon), (PESEL_OK, "XY999", "+48600100200"))
		html = self.client.get(self.zgl.get_absolute_url()).content.decode()
		self.assertIn("zapisane i zaszyfrowane", html)

	def _zadanie_admina(self, login="adminzm", haslo=HASLO_ADMINA):
		"""Żądanie z zalogowanym kontem (do wywołań klucze.* w teście)."""
		self.zaloguj(login, haslo)
		r = self.client.get(reverse("admin:index"))
		return r.wsgi_request

	def test_kapitan_dostaje_dostep(self):
		self.wlacz()
		kapitan = User.objects.create_user("kapitan", password=HASLO_KAPITANA, is_staff=True)
		kapitan.groups.add(Group.objects.get(name=KAPITAN))
		self.rejs.kapitanowie.add(kapitan)
		self.zaloguj("kapitan", HASLO_KAPITANA)
		self.assertTrue(KluczKonta.objects.filter(uzytkownik=kapitan).exists())
		self.assertFalse(DostepDoRejsu.objects.filter(uzytkownik=kapitan).exists())
		# główny administrator się loguje: kapitan dostaje klucz rejsu
		self.zaloguj("adminzm", HASLO_ADMINA)
		self.assertTrue(DostepDoRejsu.objects.filter(uzytkownik=kapitan, rejs=self.rejs).exists())
		self.zaloguj("kapitan", HASLO_KAPITANA)
		r = self.client.get(reverse("admin:rejs_dane_dodatkowe_change", args=[self.dd.pk]))
		self.assertContains(r, PESEL_OK)
		# raport Excel z kluczem
		req = r.wsgi_request
		b = RaportRejsuBuilder(self.rejs, kapitan, klucze.klucz_rejsu(req, self.rejs))
		self.assertEqual(b.build_dane_wrazliwe()[0]["pesel"], PESEL_OK)
		self.assertIsNone(RaportRejsuBuilder(self.rejs, kapitan).build_dane_wrazliwe())
		# kapitan odpięty od rejsu traci klucz przy najbliższym logowaniu administratora
		self.rejs.kapitanowie.remove(kapitan)
		self.zaloguj("adminzm", HASLO_ADMINA)
		self.assertFalse(DostepDoRejsu.objects.filter(uzytkownik=kapitan).exists())

	def test_kapitan_poprawia_zaszyfrowane_dane(self):
		self.wlacz()
		kapitan = User.objects.create_user("kapitan", password=HASLO_KAPITANA, is_staff=True)
		kapitan.groups.add(Group.objects.get(name=KAPITAN))
		self.rejs.kapitanowie.add(kapitan)
		self.zaloguj("kapitan", HASLO_KAPITANA)
		self.zaloguj("adminzm", HASLO_ADMINA)
		self.zaloguj("kapitan", HASLO_KAPITANA)
		url = reverse("admin:rejs_dane_dodatkowe_change", args=[self.dd.pk])
		r = self.client.get(url)
		form = r.context["adminform"].form
		self.assertIn("kontakt_alarmowy", form.fields)
		dane = {k: v for k, v in form.initial.items() if k in form.fields and v is not None}
		dane["pos6"] = form.initial["pos6"].isoformat()
		dane["kontakt_alarmowy"] = "Jan Nowak"
		r = self.client.post(url, dane)
		self.assertEqual(r.status_code, 302, r.content.decode()[:3000])
		self.assertTrue(surowe(self.dd.pk, "kontakt_alarmowy").startswith(sz.PREFIKS))
		d = Dane_Dodatkowe.objects.get()
		d.odszyfruj(klucze.klucz_rejsu(r.wsgi_request, self.rejs))
		self.assertEqual((d.kontakt_alarmowy, d.poz1), ("Jan Nowak", PESEL_OK))

	def test_zmiana_wlasnego_hasla_zachowuje_dostep(self):
		self.wlacz()
		r = self.client.post(reverse("admin:password_change"), {"old_password": HASLO_ADMINA, "new_password1": "Nowe-haslo-zm-2026", "new_password2": "Nowe-haslo-zm-2026"})
		self.assertEqual(r.status_code, 302)
		self.zaloguj("adminzm", "Nowe-haslo-zm-2026")
		r = self.client.get(reverse("admin:rejs_dane_dodatkowe_change", args=[self.dd.pk]))
		self.assertContains(r, PESEL_OK)

	def test_reset_hasla_i_klucz_awaryjny(self):
		tekst = self.wlacz()
		self.client.logout()
		self.admin.set_password("Haslo-po-resecie-1")  # np. manage.py changepassword
		self.admin.save()
		self.assertFalse(DostepDoRejsu.objects.filter(uzytkownik=self.admin).exists())
		self.zaloguj("adminzm", "Haslo-po-resecie-1")
		r = self.client.get(reverse("admin:rejs_dane_dodatkowe_change", args=[self.dd.pk]))
		self.assertNotContains(r, PESEL_OK)
		with self.assertRaises(sz.BladSzyfrowania):
			klucze.odzyskaj_dostep(sz.klucz_na_tekst(sz.nowa_para()[0]), self.admin)
		self.assertEqual(klucze.odzyskaj_dostep(tekst, self.admin), 1)
		r = self.client.get(reverse("admin:rejs_dane_dodatkowe_change", args=[self.dd.pk]))
		self.assertContains(r, PESEL_OK)

	def test_nowy_rejs_po_wlaczeniu(self):
		self.wlacz()
		nowy = utworz_rejs(nazwa="Nowy")
		self.assertTrue(hasattr(nowy, "klucz"))
		self.assertTrue(DostepDoRejsu.objects.filter(rejs=nowy, uzytkownik=self.admin).exists())
		self.assertTrue(DostepDoRejsu.objects.filter(rejs=nowy, uzytkownik__isnull=True).exists())

	def test_rejs_kapitana_od_razu_z_kluczem(self):
		from datetime import date, timedelta

		from rejs.models import Rejs

		self.wlacz()
		kapitan = User.objects.create_user("kapitan", password=HASLO_KAPITANA, is_staff=True)
		kapitan.groups.add(Group.objects.get(name=KAPITAN))
		self.zaloguj("kapitan", HASLO_KAPITANA)
		url = reverse("admin:rejs_rejs_add")
		r = self.client.get(url)
		dane = {f: "" for f in r.context["adminform"].form.fields}
		dane.update({
			"nazwa": "Rejs kapitana", "od": (date.today() + timedelta(days=90)).isoformat(), "do": (date.today() + timedelta(days=99)).isoformat(),
			"start": "Gdynia", "koniec": "Gdynia", "cena": "1500", "zaliczka": "500", "opis": "opis",
			"crew_list_kierunek": Rejs._meta.get_field("crew_list_kierunek").default,
		})
		for inline in r.context["inline_admin_formsets"]:
			dane.update({f"{inline.formset.prefix}-TOTAL_FORMS": "0", f"{inline.formset.prefix}-INITIAL_FORMS": "0"})
		self.assertEqual(self.client.post(url, dane).status_code, 302)
		rejs = Rejs.objects.get(nazwa="Rejs kapitana")
		self.assertTrue(DostepDoRejsu.objects.filter(rejs=rejs, uzytkownik=kapitan).exists())
		self.assertTrue(DostepDoRejsu.objects.filter(rejs=rejs, uzytkownik=self.admin).exists())

	def test_wylogowanie_kasuje_ciasteczko(self):
		self.wlacz()
		self.assertIn(sz.COOKIE, self.client.cookies)
		r = self.client.post(reverse("admin:logout"))
		self.assertEqual(r.cookies[sz.COOKIE].value, "")
