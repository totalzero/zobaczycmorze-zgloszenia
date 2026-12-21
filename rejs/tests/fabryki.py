"""Wspólne fabryki danych testowych.

Daty rejsów liczone są względem dzisiejszej daty, bo widoki odrzucają
rejsy z przeszłości.
"""
from datetime import date, timedelta
from decimal import Decimal

from rejs.models import Rejs, Zgloszenie


def dzis():
	return date.today()


def utworz_rejs(**pola):
	od = pola.pop("od", dzis() + timedelta(days=30))
	dane = {
		"nazwa": "Rejs testowy",
		"od": od,
		"do": od + timedelta(days=13),
		"start": "Gdynia",
		"koniec": "Sztokholm",
		"cena": Decimal("1500.00"),
		"zaliczka": Decimal("500.00"),
		"opis": "Opis testowego rejsu",
	}
	dane.update(pola)
	return Rejs.objects.create(**dane)


def dane_zgloszenia(**pola):
	"""Słownik pól zgłoszenia (do tworzenia obiektu w bazie)."""
	dane = {
		"imie": "Jan",
		"nazwisko": "Kowalski",
		"email": "jan@example.com",
		"telefon": "123456789",
		"data_urodzenia": date(1990, 5, 10),
		"plec": "mezczyzna",
		"adres": "ul. Morska 1",
		"kod_pocztowy": "81-001",
		"miejscowosc": "Gdynia",
		"obecnosc": "nie",
		"rodo": True,
		"zgoda_dane_zdrowotne": True,
		"wzrok": "NIEWIDOMY",
	}
	dane.update(pola)
	return dane


def utworz_zgloszenie(rejs, **pola):
	return Zgloszenie.objects.create(rejs=rejs, **dane_zgloszenia(**pola))


def dane_formularza(**pola):
	"""Dane POST formularza zgłoszenia (jak z przeglądarki)."""
	dane = {
		"imie": "Jan",
		"nazwisko": "Kowalski",
		"email": "jan@example.com",
		"telefon": "123456789",
		"data_urodzenia": "10.05.1990",
		"plec": "mezczyzna",
		"adres": "ul. Morska 1",
		"kod_pocztowy": "81-001",
		"miejscowosc": "Gdynia",
		"obecnosc": "nie",
		"rozmiar_koszulki": "M",
		"wzrok": "NIEWIDOMY",
		"uwagi": "",
		"rodo": "on",
		"zgoda_dane_zdrowotne": "on",
	}
	dane.update(pola)
	return {k: v for k, v in dane.items() if v is not None}


def wlacz_payu():
	"""Oznacza bieżące klucze PayU jako sprawdzone (jak po udanym „Sprawdź połączenie”)."""
	from rejs import konfiguracja
	from rejs.models import Ustawienia

	u = Ustawienia.biezace()
	Ustawienia.objects.filter(pk=u.pk).update(payu_odcisk=konfiguracja.payu_odcisk(u))
