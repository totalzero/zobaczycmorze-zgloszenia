"""Przewodnik po panelu: dostępny po zalogowaniu, podlinkowany na każdej stronie panelu."""
from django.test import TestCase
from django.urls import reverse

from rejs import uprawnienia

from .test_role import konto


class PrzewodnikTests(TestCase):
	def test_bez_logowania_przekierowuje_do_logowania(self):
		odp = self.client.get(reverse("przewodnik"))
		self.assertEqual(odp.status_code, 302)
		self.assertIn(reverse("admin:login"), odp["Location"])

	def test_kapitan_widzi_przewodnik_i_swoja_role(self):
		self.client.force_login(konto("kapitan", uprawnienia.KAPITAN))
		html = self.client.get(reverse("przewodnik")).content.decode()
		self.assertIn("<h1 id=\"gora\">Przewodnik po panelu</h1>", html)
		self.assertIn("Twoje konto ma rolę: Kapitan", html)

	def test_link_na_stronie_glownej_i_w_naglowku(self):
		self.client.force_login(konto("operator", uprawnienia.OPERATOR))
		for adres in (reverse("admin:index"), reverse("admin:rejs_zgloszenie_changelist")):
			html = self.client.get(adres).content.decode()
			self.assertIn(f'href="{reverse("przewodnik")}"', html)
		self.assertIn("Pierwszy raz w panelu?", self.client.get(reverse("admin:index")).content.decode())
