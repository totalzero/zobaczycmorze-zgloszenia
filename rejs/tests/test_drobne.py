"""Drobne poprawki (D)."""
from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from rejs.forms import ZgloszenieForm
from rejs.models import Wachta, Zgloszenie
from rejs.tests.fabryki import dane_formularza, utworz_rejs, utworz_zgloszenie


class DrobneTests(TestCase):
	def setUp(self):
		self.rejs = utworz_rejs()

	def test_d9_telefon_plus_15_cyfr(self):
		form = ZgloszenieForm(data=dane_formularza(telefon="+481234567890123"), initial={"rejs": self.rejs})
		self.assertTrue(form.is_valid(), form.errors)
		form.instance.rejs = self.rejs
		form.save()
		self.assertEqual(Zgloszenie.objects.get().telefon, "+481234567890123")

	def test_d9_za_dlugi_telefon_sensowny_komunikat(self):
		form = ZgloszenieForm(data=dane_formularza(telefon="1234567890123456"), initial={"rejs": self.rejs})
		self.assertIn("od 9 do 15 cyfr", str(form.errors["telefon"]))

	def test_d10_duplikat_wielkosc_liter(self):
		url = reverse("zgloszenie_utworz", kwargs={"rejs_id": self.rejs.id})
		self.client.post(url, dane_formularza())
		r = self.client.post(url, dane_formularza(imie="jan", nazwisko="KOWALSKI", email="JAN@example.com"))
		self.assertEqual(r.status_code, 200)
		self.assertEqual(Zgloszenie.objects.count(), 1)

	def test_d12_nowy_link(self):
		admin = User.objects.create_superuser("admin", "a@example.com", "haslo-admina-123")
		self.client.force_login(admin)
		zgl = utworz_zgloszenie(self.rejs)
		stary = zgl.get_absolute_url()
		mail.outbox.clear()
		self.client.post("/admin/rejs/zgloszenie/", {"action": "nowy_link", "_selected_action": [zgl.pk]})
		zgl.refresh_from_db()
		self.assertNotEqual(zgl.get_absolute_url(), stary)
		self.assertEqual(self.client.get(stary).status_code, 404)
		self.assertEqual(len(mail.outbox), 0)

	def test_d18_przeniesienie_miedzy_wachtami_wysyla_mail(self):
		a = Wachta.objects.create(rejs=self.rejs, nazwa="A")
		b = Wachta.objects.create(rejs=self.rejs, nazwa="B")
		zgl = utworz_zgloszenie(self.rejs, wachta=a)
		mail.outbox.clear()
		zgl.wachta = b
		zgl.save()
		self.assertEqual(len(mail.outbox), 1)
		self.assertIn("B", mail.outbox[0].subject)
		mail.outbox.clear()
		zgl.save()
		self.assertEqual(len(mail.outbox), 0)

	def test_d4_literowki(self):
		html = self.client.get(reverse("zgloszenie_utworz", kwargs={"rejs_id": self.rejs.id})).content.decode()
		self.assertIn("Rozmiar koszulki", html)
		self.assertNotIn("aria-required", html)

	def test_d5_martwe_szablony_usuniete(self):
		from django.template import TemplateDoesNotExist
		from django.template.loader import get_template
		with self.assertRaises(TemplateDoesNotExist):
			get_template("rejs/__base.html")
