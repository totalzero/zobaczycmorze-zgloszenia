"""Bezpieczne wartości domyślne ustawień (K5)."""
import os
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase

BASE = Path(__file__).resolve().parents[2]
FERNET = "x" * 43 + "="

KOD = (
	"import django,os;os.environ['DJANGO_SETTINGS_MODULE']='zm_zgloszenia.settings';"
	"from django.conf import settings as s;"
	"print(s.DEBUG, s.SECURE_SSL_REDIRECT, s.SESSION_COOKIE_SECURE, s.CSRF_COOKIE_SECURE,"
	" s.SECURE_HSTS_SECONDS, s.SECURE_PROXY_SSL_HEADER is not None)"
)


def uruchom(**env):
	czyste = {k: v for k, v in os.environ.items() if k not in (
		"DEBUG", "SECRET_KEY", "DJANGO_FIELD_ENCRYPTION_KEY", "HTTPS", "SECURE_SSL_REDIRECT",
		"SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE", "SECURE_HSTS_SECONDS", "SECURE_PROXY_SSL_HEADER",
		"DJANGO_SETTINGS_MODULE")}
	czyste.update(env)
	# katalog tymczasowy jako cwd, a load_dotenv czyta .env z BASE_DIR; żeby
	# lokalny .env programisty nie wpływał na wynik, wyłączamy go zmienną
	czyste["DOTENV_DISABLED"] = "1"
	return subprocess.run(
		[sys.executable, "-c", KOD], cwd=BASE, env=czyste, capture_output=True, text=True
	)


class UstawieniaTests(SimpleTestCase):
	def test_domyslnie_debug_false_i_https(self):
		r = uruchom(SECRET_KEY="k" * 50, DJANGO_FIELD_ENCRYPTION_KEY=FERNET)
		self.assertEqual(r.returncode, 0, r.stderr)
		self.assertEqual(r.stdout.split(), ["False", "True", "True", "True", "3600", "True"])

	def test_https_mozna_wylaczyc(self):
		r = uruchom(SECRET_KEY="k" * 50, DJANGO_FIELD_ENCRYPTION_KEY=FERNET, HTTPS="False")
		self.assertEqual(r.returncode, 0, r.stderr)
		self.assertEqual(r.stdout.split(), ["False", "False", "False", "False", "0", "True"])

	def test_brak_secret_key_bez_debug_przerywa_start(self):
		r = uruchom(DJANGO_FIELD_ENCRYPTION_KEY=FERNET)
		self.assertNotEqual(r.returncode, 0)
		self.assertIn("SECRET_KEY", r.stderr)
		self.assertNotIn("dev-only", r.stdout)

	def test_pusty_secret_key_bez_debug_przerywa_start(self):
		r = uruchom(SECRET_KEY="", DJANGO_FIELD_ENCRYPTION_KEY=FERNET)
		self.assertNotEqual(r.returncode, 0)

	def test_debug_dopuszcza_klucz_deweloperski(self):
		r = uruchom(DEBUG="True", DJANGO_FIELD_ENCRYPTION_KEY=FERNET)
		self.assertEqual(r.returncode, 0, r.stderr)
		self.assertTrue(r.stdout.startswith("True False False False 0"))

	def test_brak_klucza_szyfrowania_czytelny_blad(self):
		r = uruchom(SECRET_KEY="k" * 50)
		self.assertNotEqual(r.returncode, 0)
		self.assertIn("DJANGO_FIELD_ENCRYPTION_KEY", r.stderr)
