"""Dziennik zdarzeń, maile w tabeli Mail, kolejka, ustawienia i szablony z panelu."""
from datetime import timedelta
from unittest import mock
from decimal import Decimal

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from rejs import poczta
from rejs.models import Dane_Dodatkowe, Mail, Ogloszenie, SzablonMaila, Ustawienia, Wplata, Zdarzenie, Zgloszenie

from .fabryki import dane_formularza, utworz_rejs, utworz_zgloszenie

ZLY = "rejs.tests.test_wazne.FailingBackend"


class DziennikZmianTests(TestCase):
	def setUp(self):
		self.admin = User.objects.create_superuser("admin", "a@example.com", "haslo-admina-123")
		self.rejs = utworz_rejs()

	def test_zmiana_statusu_z_panelu_w_dzienniku(self):
		zgl = utworz_zgloszenie(self.rejs)
		self.client.force_login(self.admin)
		url = reverse("admin:rejs_zgloszenie_change", args=[zgl.pk])
		r = self.client.get(url)
		self.assertEqual(r.status_code, 200)
		zgl.status = Zgloszenie.STATUS_ZAKWALIFIKOWANY
		from rejs import dziennik
		from django.test import RequestFactory
		req = RequestFactory().get("/admin/")
		req.user = self.admin
		dziennik._stan.request = req
		try:
			zgl.save()
		finally:
			dziennik._stan.request = None
		z = Zdarzenie.objects.filter(kategoria="zmiana", zgloszenie=zgl).first()
		self.assertIsNotNone(z)
		self.assertEqual(z.kto, "admin")
		self.assertEqual(z.rejs_id, self.rejs.pk)
		self.assertEqual(z.zmiany["status"], ["Niezakwalifikowany", "Zakwalifikowany"])

	def test_zgloszenie_przez_strone_jako_uczestnik(self):
		self.client.post(reverse("zgloszenie_utworz", args=[self.rejs.pk]), dane_formularza())
		z = Zdarzenie.objects.get(kategoria="dodanie", obiekt_typ="Zgłoszenie")
		self.assertEqual(z.kto, "uczestnik (strona)")
		# status wzroku (dane o zdrowiu) bez wartości
		self.assertEqual(z.zmiany["Status wzroku"], "(ukryte)")

	def test_dane_wrazliwe_bez_wartosci(self):
		zgl = utworz_zgloszenie(self.rejs, status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)
		Dane_Dodatkowe.objects.create(zgloszenie=zgl, poz1="90051012345", poz2="paszport", poz3="AB123", pos4="Gdynia", pos5="polskie", pos6=self.rejs.do)
		z = Zdarzenie.objects.get(obiekt_typ="dane dodatkowe")
		self.assertNotIn("90051012345", str(z.zmiany))
		self.assertNotIn("AB123", str(z.zmiany))

	def test_logowanie_i_nieudane(self):
		self.client.post(reverse("admin:login"), {"username": "admin", "password": "zle", "next": "/admin/"})
		self.assertTrue(Zdarzenie.objects.filter(kategoria="bezpieczenstwo").exists())
		self.client.post(reverse("admin:login"), {"username": "admin", "password": "haslo-admina-123", "next": "/admin/"})
		self.assertTrue(Zdarzenie.objects.filter(kategoria="logowanie", kto="admin").exists())

	def test_raport_w_dzienniku(self):
		self.client.force_login(self.admin)
		self.client.post(reverse("admin:rejs_rejs_changelist"), {"action": "generate_report", "_selected_action": [self.rejs.pk]})
		self.assertTrue(Zdarzenie.objects.filter(kategoria="eksport", rejs=self.rejs).exists())

	def test_podglad_dziennika_i_maili_w_panelu(self):
		zgl = utworz_zgloszenie(self.rejs)
		self.client.force_login(self.admin)
		self.assertEqual(self.client.get(reverse("admin:rejs_zdarzenie_changelist")).status_code, 200)
		self.assertEqual(self.client.get(reverse("admin:rejs_mail_changelist")).status_code, 200)
		m = Mail.objects.get(zgloszenie=zgl)
		r = self.client.get(reverse("admin:rejs_mail_change", args=[m.pk]))
		self.assertContains(r, "srcdoc=")
		self.assertContains(r, "Potwierdzenie zgłoszenia")
		z = Zdarzenie.objects.filter(zgloszenie=zgl).first()
		self.assertEqual(self.client.get(reverse("admin:rejs_zdarzenie_change", args=[z.pk])).status_code, 200)
		r = self.client.get(reverse("admin:rejs_zgloszenie_change", args=[zgl.pk]))
		self.assertContains(r, "Historia korespondencji")

	def test_zwykly_pracownik_nie_widzi_dziennika(self):
		u = User.objects.create_user("koord", password="x", is_staff=True)
		self.client.force_login(u)
		self.assertEqual(self.client.get(reverse("admin:rejs_zdarzenie_changelist")).status_code, 403)
		self.assertEqual(self.client.get(reverse("admin:rejs_mail_changelist")).status_code, 403)


class MaileTabelaTests(TestCase):
	def setUp(self):
		self.rejs = utworz_rejs()

	def test_kazdy_mail_zapisany(self):
		zgl = utworz_zgloszenie(self.rejs)
		Wplata.objects.create(zgloszenie=zgl, kwota=Decimal("100"))
		maile = list(Mail.objects.filter(zgloszenie=zgl).order_by("utworzono"))
		self.assertEqual([m.rodzaj for m in maile], ["zgloszenie_utworzone", "wplata"])
		self.assertTrue(all(m.status == Mail.WYSLANY for m in maile))
		self.assertIn("100,00", maile[1].tresc_txt)
		self.assertEqual(len(mail.outbox), 2)

	@override_settings(EMAIL_BACKEND=ZLY)
	def test_blad_zapisany_i_ponowiony_z_kolejki(self):
		with self.assertLogs("rejs.poczta", level="ERROR"):
			zgl = utworz_zgloszenie(self.rejs)
		m = Mail.objects.get(zgloszenie=zgl)
		self.assertEqual(m.status, Mail.BLAD)
		self.assertIn("SMTP", m.ostatni_blad)
		Mail.objects.filter(pk=m.pk).update(ostatnia_proba=timezone.now() - timedelta(minutes=6))
		with override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
			self.assertEqual(poczta.wyslij_kolejke(), (1, 0))
		m.refresh_from_db()
		self.assertEqual(m.status, Mail.WYSLANY)
		zgl.refresh_from_db()
		self.assertTrue(zgl.mail_potwierdzenia_wyslany)

	@override_settings(EMAIL_BACKEND=ZLY)
	def test_ponowienie_dopiero_po_przerwie(self):
		with self.assertLogs("rejs.poczta", level="ERROR"):
			utworz_zgloszenie(self.rejs)
		self.assertEqual(poczta.do_ponowienia().count(), 0)

	def test_ogloszenie_w_kolejce_z_limitem(self):
		for i in range(3):
			utworz_zgloszenie(self.rejs, imie=f"Os{i}", email=f"o{i}@example.com")
		mail.outbox.clear()
		Ogloszenie.objects.create(rejs=self.rejs, tytul="Zbiórka", text="O 10:00")
		self.assertEqual(Mail.objects.filter(status=Mail.OCZEKUJE).count(), 3)
		self.assertEqual(poczta.wyslij_kolejke(limit=2), (2, 0))
		self.assertEqual(poczta.wyslij_kolejke(), (1, 0))
		self.assertIn("Zbiórka", mail.outbox[0].body)

	def test_anonimizacja_czysci_maile_i_dziennik(self):
		from rejs.management.commands.anonimizuj_dane import anonimizuj_zgloszenie

		zgl = utworz_zgloszenie(self.rejs, email="tajny@example.com")
		anonimizuj_zgloszenie(zgl)
		self.assertFalse(Mail.objects.filter(adresat="tajny@example.com").exists())
		self.assertFalse(Mail.objects.filter(tresc_txt__contains="Kowalski").exists())
		self.assertFalse(Zdarzenie.objects.filter(zgloszenie=zgl, zmiany__isnull=False).exists())


class UstawieniaPaneluTests(TestCase):
	def setUp(self):
		self.admin = User.objects.create_superuser("admin", "a@example.com", "haslo-admina-123")
		self.client.force_login(self.admin)
		self.rejs = utworz_rejs()

	def test_dane_fundacji_z_panelu_w_mailu(self):
		u = Ustawienia.biezace()
		u.numer_konta = "11 2222 3333"
		u.save()
		utworz_zgloszenie(self.rejs)
		self.assertIn("11 2222 3333", mail.outbox[-1].body)

	def test_szablon_z_panelu(self):
		SzablonMaila.objects.filter(kod="wplata").update(temat="Dziękujemy, {{ imie }}", tresc="Wpłata {{ kwota }} zł na {{ rejs }}.")
		zgl = utworz_zgloszenie(self.rejs)
		Wplata.objects.create(zgloszenie=zgl, kwota=Decimal("250"))
		self.assertEqual(mail.outbox[-1].subject, "Dziękujemy, Jan")
		self.assertIn("Wpłata 250,00 zł na Rejs testowy.", mail.outbox[-1].body)

	def test_szablony_z_pliku_w_panelu(self):
		from rejs.szablony_domyslne import DOMYSLNE, uzupelnij_szablony

		# brakujący szablon zakłada się, pusty wypełnia, poprawiony zostaje
		SzablonMaila.objects.filter(kod="zwrot").delete()
		SzablonMaila.objects.filter(kod="wplata").update(temat="", tresc="")
		SzablonMaila.objects.filter(kod="wachta").update(temat="Mój temat")
		uzupelnij_szablony()
		self.assertEqual(SzablonMaila.objects.get(kod="zwrot").tresc, DOMYSLNE["zwrot"][1])
		self.assertEqual(SzablonMaila.objects.get(kod="wplata").temat, DOMYSLNE["wplata"][0])
		self.assertEqual(SzablonMaila.objects.get(kod="wachta").temat, "Mój temat")
		# pusty szablon: panel pokazuje treść z pliku, mail też z niej idzie
		s = SzablonMaila.objects.get(kod="wplata")
		SzablonMaila.objects.filter(pk=s.pk).update(tresc="")
		r = self.client.get(reverse("admin:rejs_szablonmaila_change", args=[s.pk]))
		self.assertEqual(r.context["adminform"].form.initial["tresc"], DOMYSLNE["wplata"][1])
		self.assertContains(r, "Wpisano treść domyślną z pliku.")
		zgl = utworz_zgloszenie(self.rejs)
		Wplata.objects.create(zgloszenie=zgl, kwota=Decimal("250"))
		self.assertIn("250,00", mail.outbox[-1].body)
		# przywrócenie treści domyślnej
		SzablonMaila.objects.filter(pk=s.pk).update(temat="x", tresc="y")
		self.client.post(reverse("admin:rejs_szablonmaila_changelist"), {"action": "przywroc_domyslne", "_selected_action": [s.pk]})
		self.assertEqual(SzablonMaila.objects.get(pk=s.pk).tresc, DOMYSLNE["wplata"][1])

	def test_zly_szablon_odrzucony(self):
		s = SzablonMaila.objects.get(kod="wplata")
		r = self.client.post(reverse("admin:rejs_szablonmaila_change", args=[s.pk]), {"temat": "x", "tresc": "{% if %}"})
		self.assertEqual(r.status_code, 200)
		self.assertContains(r, "Błąd w zmiennych")

	def test_sekret_tylko_do_zapisu(self):
		url = reverse("admin:rejs_ustawienia_change", args=[1])
		r = self.client.get(url)
		self.assertEqual(r.status_code, 200)
		dane = {k: v for k, v in r.context["adminform"].form.initial.items() if v is not None and not isinstance(v, (list,))}
		dane.update({"smtp_haslo": "tajne-haslo-smtp", "payu_client_secret": "", "payu_drugi_klucz": ""})
		r = self.client.post(url, dane)
		self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["adminform"].form.errors)
		u = Ustawienia.biezace()
		self.assertEqual(u.smtp_haslo, "tajne-haslo-smtp")
		self.assertIsNotNone(u.smtp_haslo_zmienione)
		r = self.client.get(url)
		self.assertNotContains(r, "tajne-haslo-smtp")
		self.assertContains(r, "Ustawiony")
		# zapis bez wpisywania hasła zostawia stare
		dane["smtp_haslo"] = ""
		self.client.post(url, dane)
		self.assertEqual(Ustawienia.biezace().smtp_haslo, "tajne-haslo-smtp")
		# w dzienniku bez wartości
		z = Zdarzenie.objects.filter(obiekt_typ="Ustawienia").first()
		self.assertNotIn("tajne-haslo-smtp", str(z.zmiany))

	@override_settings(
		EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend", EMAIL_HOST="smtp.example.com", EMAIL_PORT=465,
		EMAIL_USE_TLS=False, EMAIL_USE_SSL=True, EMAIL_HOST_USER="zgloszenia@example.com", EMAIL_HOST_PASSWORD="haslo-z-env",
		DEFAULT_FROM_EMAIL="Fundacja <zgloszenia@example.com>",
	)
	def test_puste_pola_wypelnione_z_env(self):
		u = Ustawienia.biezace()
		u.smtp_port = 2525
		u.save()
		r = self.client.get(reverse("admin:rejs_ustawienia_change", args=[1]))
		form = r.context["adminform"].form
		self.assertEqual(form.initial["smtp_host"], "smtp.example.com")
		self.assertEqual(form.initial["smtp_szyfrowanie"], "ssl")
		self.assertEqual(form.initial["email_backend"], "django.core.mail.backends.smtp.EmailBackend")
		self.assertEqual(form.initial["nadawca"], "Fundacja <zgloszenia@example.com>")
		self.assertEqual(form.initial["smtp_port"], 2525)  # wartość z panelu zostaje
		self.assertEqual(form.initial["smtp_haslo"], "")
		self.assertNotContains(r, "haslo-z-env")
		self.assertContains(r, "Działa wartość z .env.")

	def test_mail_testowy(self):
		r = self.client.post(reverse("admin:rejs_ustawienia_test_mail"), {"adres": "test@example.com"})
		self.assertEqual(r.status_code, 302)
		self.assertEqual(mail.outbox[-1].to, ["test@example.com"])
		self.assertTrue(Mail.objects.filter(rodzaj="test", status=Mail.WYSLANY).exists())

	def test_payu_z_panelu(self):
		from rejs import konfiguracja

		u = Ustawienia.biezace()
		u.payu_pos_id, u.payu_client_id, u.payu_client_secret, u.payu_drugi_klucz = "1", "2", "3", "4"
		u.save()
		# same niepuste pola nie włączają płatności, dopiero sprawdzenie połączenia
		self.assertTrue(konfiguracja.payu_komplet())
		self.assertFalse(konfiguracja.payu_wlaczone())
		with mock.patch("rejs.payu.PayUClient.get_token", return_value="t"):
			ok, _ = konfiguracja.sprawdz_payu()
		self.assertTrue(ok)
		self.assertTrue(konfiguracja.payu_wlaczone())
		u = Ustawienia.biezace()
		u.payu_client_id = "inny"
		u.save()
		self.assertFalse(konfiguracja.payu_wlaczone())
		self.assertEqual(konfiguracja.payu()["WEBHOOK_SECRET"], "4")


class DziennikUsuwanieTests(TestCase):
	def test_usuniecie_zgloszenia_z_danymi(self):
		rejs = utworz_rejs()
		zgl = utworz_zgloszenie(rejs, status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)
		Dane_Dodatkowe.objects.create(zgloszenie=zgl, poz1="90051012345", poz2="paszport", poz3="AB1", pos4="G", pos5="p", pos6=rejs.do)
		pk = zgl.pk
		zgl.delete()
		self.assertFalse(Zgloszenie.objects.filter(pk=pk).exists())
		self.assertTrue(Zdarzenie.objects.filter(kategoria="usuniecie", obiekt_id=str(pk)).exists())
