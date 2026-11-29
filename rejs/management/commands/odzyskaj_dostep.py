"""Przywraca kontu dostęp do zaszyfrowanych danych wszystkich rejsów kluczem awaryjnym.

Użycie (np. po utracie hasła głównego administratora i ustawieniu nowego):
1. manage.py changepassword adminzm, potem zaloguj się raz w panelu (tworzy się nowy klucz konta);
2. manage.py odzyskaj_dostep adminzm i wpisz klucz awaryjny z kartki.
"""
from getpass import getpass

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from rejs import klucze, szyfrowanie


class Command(BaseCommand):
	help = "Kluczem awaryjnym nadaje kontu dostęp do danych wrażliwych wszystkich rejsów."

	def add_arguments(self, parser):
		parser.add_argument("konto")

	def handle(self, *args, **options):
		user = get_user_model().objects.filter(username=options["konto"]).first()
		if user is None:
			raise CommandError("Nie ma takiego konta.")
		try:
			n = klucze.odzyskaj_dostep(getpass("Klucz awaryjny: "), user)
		except szyfrowanie.BladSzyfrowania as e:
			raise CommandError(str(e))
		self.stdout.write(f"Dostęp przywrócony do {n} rejsów.")
