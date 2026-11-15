"""Ponowne zaszyfrowanie danych wrażliwych aktualnym kluczem (rotacja, W12).

Procedura:
1. Nowy klucz: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
2. W .env: DJANGO_FIELD_ENCRYPTION_KEY=<nowy>, DJANGO_FIELD_ENCRYPTION_OLD_KEYS=<stary>
3. Restart aplikacji, potem: manage.py zaszyfruj_ponownie
4. Po sprawdzeniu usunąć stary klucz z DJANGO_FIELD_ENCRYPTION_OLD_KEYS.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from rejs.models import Dane_Dodatkowe, DaneNiedostepne

POLA = ("poz1", "poz2", "poz3", "pos4", "pos5")


class Command(BaseCommand):
	help = "Szyfruje ponownie dane dodatkowe aktualnym kluczem DJANGO_FIELD_ENCRYPTION_KEY."

	def handle(self, *args, **options):
		nieczytelne = []
		n = 0
		with transaction.atomic():
			for d in Dane_Dodatkowe.objects.select_for_update():
				if any(isinstance(getattr(d, p), DaneNiedostepne) for p in POLA):
					nieczytelne.append(d.pk)
					continue
				d.save(update_fields=list(POLA))
				n += 1
		self.stdout.write(f"Zaszyfrowano ponownie: {n}")
		if nieczytelne:
			raise CommandError(
				f"Nie dało się odczytać rekordów {nieczytelne} żadnym kluczem. "
				"Dodaj brakujący klucz do DJANGO_FIELD_ENCRYPTION_OLD_KEYS."
			)
