"""Usuwanie i anonimizacja danych osobowych po okresie retencji (K6).

Okresy liczone są od daty zakończenia rejsu (Rejs.do) i pochodzą z ustawień
RETENCJA_DANYCH_DODATKOWYCH_DNI oraz RETENCJA_ZGLOSZEN_DNI (.env), chyba że wpisano je w Ustawieniach w panelu.

1. Dane dodatkowe (PESEL, dokument, miejsce urodzenia, obywatelstwo) są
   usuwane po RETENCJA_DANYCH_DODATKOWYCH_DNI.
2. Zgłoszenia są anonimizowane po RETENCJA_ZGLOSZEN_DNI: imię, nazwisko,
   e-mail, telefon, adres, uwagi znikają, data urodzenia zostaje tylko jako
   rok, token (link z maila) jest wymieniany. Wpłaty i płatności zostają
   (dokumentacja finansowa), ale nie wskazują już osoby.

Uruchamiać z crona, np. raz dziennie:  manage.py anonimizuj_dane
Podgląd bez zmian:                       manage.py anonimizuj_dane --dry-run
"""

import datetime
import uuid

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from rejs import konfiguracja
from rejs.dziennik import jako, zapisz
from rejs.models import Dane_Dodatkowe, Mail, Zdarzenie, Zgloszenie


def anonimizuj_zgloszenie(zgl, teraz=None):
	"""Anonimizuje jedno zgłoszenie (bez wysyłania maili)."""
	teraz = teraz or timezone.now()
	rok = zgl.data_urodzenia.year if zgl.data_urodzenia else 1900
	from rejs.models import Mail, Zdarzenie

	Dane_Dodatkowe.objects.filter(zgloszenie=zgl).delete()
	# dziennik i historia maili też zawierają dane osoby
	Zdarzenie.objects.filter(zgloszenie=zgl).update(zmiany=None, obiekt_nazwa=f"Zanonimizowano #{zgl.pk}")
	Mail.objects.filter(zgloszenie=zgl).update(
		adresat=f"anonim-{zgl.pk}@invalid.invalid", tresc_txt="[usunięto przy anonimizacji]", tresc_html="",
	)
	# update() zamiast save(): bez sygnałów, więc bez maili
	Zgloszenie.objects.filter(pk=zgl.pk).update(
		imie="Zanonimizowano",
		nazwisko=f"#{zgl.pk}",
		email=f"anonim-{zgl.pk}@invalid.invalid",
		telefon="",
		adres="",
		kod_pocztowy="",
		miejscowosc="",
		uwagi=None,
		data_urodzenia=datetime.date(rok, 1, 1),
		token=uuid.uuid4(),
		zanonimizowano=teraz,
	)


class Command(BaseCommand):
	help = "Usuwa dane dodatkowe i anonimizuje zgłoszenia po okresie retencji."

	def add_arguments(self, parser):
		parser.add_argument("--dry-run", action="store_true", help="tylko pokaż, co zostałoby zmienione")

	def handle(self, *args, dry_run=False, **options):
		dzis = timezone.localdate()
		granica_dd = dzis - datetime.timedelta(days=konfiguracja.retencja_danych_dodatkowych_dni())
		granica_zgl = dzis - datetime.timedelta(days=konfiguracja.retencja_zgloszen_dni())

		dane = Dane_Dodatkowe.objects.filter(zgloszenie__rejs__do__lt=granica_dd)
		zgloszenia = Zgloszenie.objects.filter(rejs__do__lt=granica_zgl, zanonimizowano__isnull=True)

		n_dd = dane.count()
		n_zgl = zgloszenia.count()
		tryb = "(podgląd, bez zmian) " if dry_run else ""
		self.stdout.write(
			f"{tryb}Dane dodatkowe do usunięcia (rejsy zakończone przed {granica_dd}): {n_dd}"
		)
		self.stdout.write(
			f"{tryb}Zgłoszenia do anonimizacji (rejsy zakończone przed {granica_zgl}): {n_zgl}"
		)
		if dry_run:
			return

		teraz = timezone.now()
		with transaction.atomic(), jako("system: retencja danych"):
			dane.delete()
			for zgl in zgloszenia.select_related("rejs"):
				anonimizuj_zgloszenie(zgl, teraz)
			if n_dd or n_zgl:
				zapisz("system", f"Retencja: usunięto dane dodatkowe {n_dd}, zanonimizowano zgłoszeń {n_zgl}")
			# dziennik zdarzeń i maili: po okresie z Ustawień
			granica = teraz - datetime.timedelta(days=konfiguracja.ustawienia().retencja_dziennika_dni)
			Mail.objects.filter(utworzono__lt=granica).delete()
			Zdarzenie.objects.filter(czas__lt=granica).delete()
		self.stdout.write(self.style.SUCCESS("Gotowe."))
