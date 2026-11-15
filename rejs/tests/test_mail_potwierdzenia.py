"""W2: zgłoszenie, którego mail z potwierdzeniem nie wyszedł.

Strona zgłoszenia pokazuje komunikat, link do zapisania i treść maila,
dopóki ponowna wysyłka (akcja w panelu) się nie uda.
"""
from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from rejs.models import Zgloszenie
from rejs.signals import link_zgloszenia
from rejs.tests.fabryki import dane_formularza, utworz_rejs, utworz_zgloszenie

ZLY = "rejs.tests.test_wazne.FailingBackend"
DOBRY = "django.core.mail.backends.locmem.EmailBackend"
KOMUNIKAT = "nie możemy teraz wysłać do Ciebie maila z potwierdzeniem"


@override_settings(SITE_URL="https://zgloszenia.example.org")
class MailNiewyslanyStronaTests(TestCase):
	def setUp(self):
		self.rejs = utworz_rejs(nazwa="Rejs Bałtycki")

	def zglos(self):
		with self.assertLogs("rejs.mailers", level="ERROR"):
			return self.client.post(
				reverse("zgloszenie_utworz", kwargs={"rejs_id": self.rejs.id}),
				dane_formularza(), follow=True,
			)

	@override_settings(EMAIL_BACKEND=ZLY)
	def test_blad_smtp_komunikat_link_i_tresc(self):
		response = self.zglos()
		self.assertEqual(response.status_code, 200)
		zgl = Zgloszenie.objects.get()
		self.assertFalse(zgl.mail_potwierdzenia_wyslany)
		self.assertIsNotNone(zgl.mail_potwierdzenia_proba)
		html = response.content.decode()
		self.assertIn(KOMUNIKAT, html)
		self.assertIn('id="mail-niewyslany-tytul"', html)
		# fokus tuż po wysłaniu formularza
		self.assertIn("data-fokus", html)
		# link widoczny jako tekst (działa bez JS) i przycisk kopiowania
		link = link_zgloszenia(zgl)
		self.assertTrue(link.startswith("https://zgloszenia.example.org/"))
		self.assertIn(f'<a id="link-zgloszenia" href="{link}">{link}</a>', html)
		self.assertIn("jedyna droga do Twojego zgłoszenia", html)
		self.assertIn('id="kopiuj-link"', html)
		self.assertIn('aria-live="polite"', html)
		self.assertIn("js/zgloszenie.js", html)
		# treść maila z tego samego szablonu
		self.assertIn("zostało pomyślnie zarejestrowane", html)
		self.assertIn(f"W tytule wpisz: Zgłoszenie {zgl.id}", html)
		self.assertIn("32 1140 2004 0000 3102 7660 0864", html)
		# bez wielu alertów: komunikat nie ma role="alert"
		self.assertNotIn('role="alert"', html)
		# bez osobnego komunikatu flash o sukcesie
		self.assertNotIn("wysłaliśmy mailem", html)

	@override_settings(EMAIL_BACKEND=ZLY)
	def test_komunikat_przy_kazdym_wejsciu_fokus_tylko_raz(self):
		self.zglos()
		zgl = Zgloszenie.objects.get()
		html = self.client.get(zgl.get_absolute_url()).content.decode()
		self.assertIn(KOMUNIKAT, html)
		self.assertNotIn("data-fokus", html)
		# inna przeglądarka (bez sesji) też widzi komunikat
		self.client.logout()
		self.client.cookies.clear()
		self.assertContains(self.client.get(zgl.get_absolute_url()), KOMUNIKAT)

	@override_settings(EMAIL_BACKEND=DOBRY)
	def test_mail_wyslany_bez_komunikatu(self):
		response = self.client.post(
			reverse("zgloszenie_utworz", kwargs={"rejs_id": self.rejs.id}),
			dane_formularza(), follow=True,
		)
		zgl = Zgloszenie.objects.get()
		self.assertTrue(zgl.mail_potwierdzenia_wyslany)
		self.assertEqual(len(mail.outbox), 1)
		self.assertNotContains(response, KOMUNIKAT)
		self.assertNotContains(response, "js/zgloszenie.js")
		self.assertContains(response, "wysłaliśmy mailem")

	def test_po_udanej_ponownej_wysylce_komunikat_znika(self):
		with override_settings(EMAIL_BACKEND=ZLY):
			self.zglos()
		zgl = Zgloszenie.objects.get()
		from rejs.signals import wyslij_potwierdzenie_zgloszenia
		with override_settings(EMAIL_BACKEND=DOBRY):
			self.assertTrue(wyslij_potwierdzenie_zgloszenia(zgl))
		zgl.refresh_from_db()
		self.assertTrue(zgl.mail_potwierdzenia_wyslany)
		self.assertNotContains(self.client.get(zgl.get_absolute_url()), KOMUNIKAT)

	def test_mail_i_strona_z_tego_samego_szablonu(self):
		with override_settings(EMAIL_BACKEND=DOBRY):
			zgl = utworz_zgloszenie(self.rejs)
		html_maila = mail.outbox[0].alternatives[0][0]
		Zgloszenie.objects.filter(pk=zgl.pk).update(mail_potwierdzenia_wyslany=False)
		strona = self.client.get(zgl.get_absolute_url()).content.decode()
		for fragment in (
			"Prosimy o wpłatę zaliczki w wysokości 500",
			f"W tytule wpisz: Zgłoszenie {zgl.id}",
			"pozostałej opłaty za udział w rejsie, to jest 1000",
		):
			self.assertIn(fragment, html_maila)
			self.assertIn(fragment, strona)


@override_settings(EMAIL_BACKEND=ZLY)
class MailNiewyslanyAdminTests(TestCase):
	def setUp(self):
		self.admin = User.objects.create_superuser("admin", "a@example.com", "haslo-admina-123")
		self.client.force_login(self.admin)
		self.rejs = utworz_rejs()
		with self.assertLogs("rejs.mailers", level="ERROR"):
			self.zgl = utworz_zgloszenie(self.rejs)
		self.lista = reverse("admin:rejs_zgloszenie_changelist")

	def test_filtr_i_kolumna(self):
		html = self.client.get(self.lista + "?mail_potwierdzenia=nie").content.decode()
		self.assertIn("NIE WYSŁANY", html)
		self.assertIn("Wyślij ponownie mail z potwierdzeniem", html)
		Zgloszenie.objects.update(mail_potwierdzenia_wyslany=True)
		html = self.client.get(self.lista + "?mail_potwierdzenia=nie").content.decode()
		self.assertNotIn("NIE WYSŁANY", html)

	def test_akcja_ponownej_wysylki_sukces(self):
		with override_settings(EMAIL_BACKEND=DOBRY):
			response = self.client.post(self.lista, {
				"action": "wyslij_ponownie_potwierdzenie",
				"_selected_action": [self.zgl.pk],
			}, follow=True)
		self.assertContains(response, "Wysłano maile z potwierdzeniem: 1.")
		self.assertEqual(len(mail.outbox), 1)
		self.assertEqual(mail.outbox[0].to, [self.zgl.email])
		self.zgl.refresh_from_db()
		self.assertTrue(self.zgl.mail_potwierdzenia_wyslany)
		self.assertNotContains(self.client.get(self.zgl.get_absolute_url()), KOMUNIKAT)

	def test_akcja_ponownej_wysylki_blad(self):
		with self.assertLogs("rejs.mailers", level="ERROR"):
			response = self.client.post(self.lista, {
				"action": "wyslij_ponownie_potwierdzenie",
				"_selected_action": [self.zgl.pk],
			}, follow=True)
		self.assertContains(response, "Nie udało się wysłać maili: 1.")
		self.zgl.refresh_from_db()
		self.assertFalse(self.zgl.mail_potwierdzenia_wyslany)
		self.assertContains(self.client.get(self.zgl.get_absolute_url()), KOMUNIKAT)


@override_settings(MAILE_BEZ_ON_COMMIT=False, EMAIL_BACKEND=ZLY)
class MailNiewyslanyOnCommitTests(TransactionTestCase):
	"""Prawdziwy on_commit: wynik wysyłki jest w bazie przed odpowiedzią."""

	def test_on_commit_wynik_znany_przy_renderowaniu(self):
		rejs = utworz_rejs()
		with self.assertLogs("rejs.mailers", level="ERROR"):
			response = self.client.post(
				reverse("zgloszenie_utworz", kwargs={"rejs_id": rejs.id}), dane_formularza(),
			)
		self.assertEqual(response.status_code, 302)
		zgl = Zgloszenie.objects.get()
		self.assertFalse(zgl.mail_potwierdzenia_wyslany)
		html = self.client.get(response["Location"]).content.decode()
		self.assertIn(KOMUNIKAT, html)
		self.assertIn("data-fokus", html)

	def test_wysylka_po_odpowiedzi_jak_przy_atomic_requests(self):
		"""Gdy on_commit wykona się dopiero po widoku (ATOMIC_REQUESTS), stan
		z bazy i tak trafia na stronę zgłoszenia przy następnym żądaniu."""
		from django.db import transaction
		rejs = utworz_rejs()
		with self.assertLogs("rejs.mailers", level="ERROR"):
			with transaction.atomic():
				response = self.client.post(
					reverse("zgloszenie_utworz", kwargs={"rejs_id": rejs.id}), dane_formularza(),
				)
				# mail jeszcze nie poszedł
				self.assertIsNone(Zgloszenie.objects.get().mail_potwierdzenia_proba)
		self.assertContains(self.client.get(response["Location"]), KOMUNIKAT)

	@override_settings(EMAIL_BACKEND=DOBRY)
	def test_on_commit_sukces(self):
		rejs = utworz_rejs()
		response = self.client.post(
			reverse("zgloszenie_utworz", kwargs={"rejs_id": rejs.id}), dane_formularza(), follow=True,
		)
		self.assertTrue(Zgloszenie.objects.get().mail_potwierdzenia_wyslany)
		self.assertNotContains(response, KOMUNIKAT)
		self.assertContains(response, "wysłaliśmy mailem")
