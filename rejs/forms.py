import datetime

from django import forms
from django.core.validators import RegexValidator
from django.utils import timezone

from .konfiguracja import ustawienia
from .models import Dane_Dodatkowe, Zgloszenie

telefon_validator = RegexValidator(
	regex=r"^\+?\d{9,15}$",
	message="Numer telefonu musi zawierać od 9 do 15 cyfr, opcjonalnie z + na początku.",
)

kod_pocztowy_validator = RegexValidator(
	regex=r"^\d{2}-\d{3}$",
	message="Kod pocztowy musi mieć format XX-XXX (np. 00-001).",
)

# Pusta opcja list wyboru. Czytnik ekranu odczytuje ją jako słowa, a nie
# „minus minus minus” jak domyślne „---------” (W17).
PUSTA_OPCJA = ("", "— wybierz —")

FORMATY_DATY = ["%d.%m.%Y", "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"]


def sprawdz_pesel(pesel):
	"""Zwraca datę urodzenia zakodowaną w PESEL-u albo rzuca ValidationError."""
	if len(pesel) != 11 or not pesel.isdigit():
		raise forms.ValidationError("PESEL musi składać się z 11 cyfr.")
	wagi = (1, 3, 7, 9, 1, 3, 7, 9, 1, 3)
	suma = sum(int(c) * w for c, w in zip(pesel[:10], wagi))
	if (10 - suma % 10) % 10 != int(pesel[10]):
		raise forms.ValidationError("Numer PESEL jest niepoprawny (błędna cyfra kontrolna). Sprawdź, czy nie ma literówki.")
	rok, miesiac, dzien = int(pesel[0:2]), int(pesel[2:4]), int(pesel[4:6])
	stulecia = {0: 1900, 20: 2000, 40: 2100, 60: 2200, 80: 1800}
	przesuniecie = (miesiac // 20) * 20
	try:
		return datetime.date(stulecia[przesuniecie] + rok, miesiac - przesuniecie, dzien)
	except (KeyError, ValueError):
		raise forms.ValidationError("Numer PESEL jest niepoprawny (błędna data).")


class DostepnyFormularzMixin:
	"""aria-describedby ze wskazówką i błędem oraz aria-invalid przy błędzie.

	Atrybuty błędów ustawiane są po walidacji (full_clean), a nie w
	konstruktorze, więc samo utworzenie formularza niczego nie waliduje (D17).
	"""

	def _ustaw_aria(self):
		for name, field in self.fields.items():
			describedby = []
			if field.help_text:
				describedby.append(f"id_{name}-hint")
			if self.is_bound and hasattr(self, "_errors") and self._errors and self._errors.get(name):
				describedby.append(f"id_{name}-error")
				field.widget.attrs["aria-invalid"] = "true"
			else:
				field.widget.attrs.pop("aria-invalid", None)
			if describedby:
				field.widget.attrs["aria-describedby"] = " ".join(describedby)

	def full_clean(self):
		super().full_clean()
		self._ustaw_aria()

	def _pusta_opcja(self, *nazwy):
		for name in nazwy:
			field = self.fields[name]
			field.choices = [PUSTA_OPCJA] + [c for c in field.choices if c[0] != ""]


class ZgloszenieForm(DostepnyFormularzMixin, forms.ModelForm):
	data_urodzenia = forms.DateField(
		label="Data urodzenia",
		input_formats=FORMATY_DATY,
		help_text="Format: dd.mm.rrrr, np. 05.10.1990",
		widget=forms.DateInput(
			format="%d.%m.%Y",
			attrs={"autocomplete": "bday", "placeholder": "dd.mm.rrrr"},
		),
	)

	class Meta:
		model = Zgloszenie
		fields = ["imie", "nazwisko", "plec", "email", "telefon", "data_urodzenia", "adres", "kod_pocztowy", "miejscowosc", "wzrok", "obecnosc", "rozmiar_koszulki", "uwagi", "rodo", "zgoda_dane_zdrowotne"]
		labels = {
			"imie": "Imię",
			"nazwisko": "Nazwisko",
			"plec": "Płeć",
			"email": "Adres e-mail",
			"telefon": "Numer telefonu",
			"adres": "Adres (ulica i numer)",
			"kod_pocztowy": "Kod pocztowy",
			"miejscowosc": "Miejscowość",
			"wzrok": "Status wzroku",
			"obecnosc": "Udział w poprzednich rejsach",
			"rozmiar_koszulki": "Rozmiar koszulki",
			"uwagi": "Uwagi",
			"rodo": "Zgoda na przetwarzanie danych osobowych",
			"zgoda_dane_zdrowotne": "Zgoda na przetwarzanie informacji o stanie wzroku",
		}
		help_texts = {
			"telefon": "Od 9 do 15 cyfr, np. 123456789 lub +48123456789",
			"kod_pocztowy": "Format: 00-000",
			"wzrok": "Wybierz opcję najbliższą Twojej sytuacji",
			"obecnosc": "Czy brałeś lub brałaś już udział w rejsach Zobaczyć Morze?",
			"rozmiar_koszulki": "Rozmiar koszulki, którą otrzymasz na rejsie",
			"uwagi": "Pole nieobowiązkowe. Nie musisz tu podawać informacji o zdrowiu.",
			"rodo": "Wyrażam zgodę na przetwarzanie moich danych osobowych w celu rekrutacji i organizacji rejsu, zgodnie z klauzulą informacyjną i polityką prywatności (odnośnik nad przyciskiem wysyłania).",
			"zgoda_dane_zdrowotne": "Wyrażam wyraźną zgodę na przetwarzanie informacji o stanie mojego wzroku (dane dotyczące zdrowia, art. 9 RODO) w celu kwalifikacji i organizacji rejsu. Zgodę mogę w każdej chwili wycofać.",
		}
		widgets = {
			"imie": forms.TextInput(attrs={"autocomplete": "given-name"}),
			"nazwisko": forms.TextInput(attrs={"autocomplete": "family-name"}),
			"email": forms.EmailInput(attrs={"autocomplete": "email"}),
			"telefon": forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"}),
			"adres": forms.TextInput(attrs={"autocomplete": "street-address"}),
			"kod_pocztowy": forms.TextInput(attrs={"autocomplete": "postal-code", "inputmode": "numeric"}),
			"miejscowosc": forms.TextInput(attrs={"autocomplete": "address-level2"}),
			"uwagi": forms.Textarea(attrs={"rows": 4}),
		}

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._pusta_opcja("plec", "wzrok", "obecnosc")
		self._ustaw_aria()

	def clean(self):
		cleaned = super().clean()
		imie = cleaned.get("imie")
		nazwisko = cleaned.get("nazwisko")
		email = cleaned.get("email")

		if not (imie and nazwisko and email):
			return cleaned

		rejs = self.initial.get("rejs") or (self.instance.rejs if self.instance.rejs_id else None)

		if rejs:
			istnieje = Zgloszenie.objects.filter(
				rejs=rejs,
				imie__iexact=imie,
				nazwisko__iexact=nazwisko,
				email__iexact=email,
			).exists()

			if istnieje:
				raise forms.ValidationError(
					"Na ten rejs istnieje już zgłoszenie dla tej osoby. Link do zgłoszenia "
					"wysłaliśmy mailem po pierwszym zapisie. Jeśli go nie masz, napisz do "
					f"fundacji: {ustawienia().email_fundacji}.",
					code="duplikat",
				)

		return cleaned

	def clean_telefon(self):
		telefon = self.cleaned_data.get("telefon", "")
		cleaned = (
			telefon.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
		)
		telefon_validator(cleaned)
		return cleaned

	def clean_kod_pocztowy(self):
		kod = self.cleaned_data.get("kod_pocztowy", "").strip()

		# normalizacja: usuń spacje
		kod = kod.replace(" ", "")

		# jeśli użytkownik wpisał 5 cyfr (np. 00123) → zamień na 00-123
		if kod.isdigit() and len(kod) == 5:
			kod = f"{kod[:2]}-{kod[2:]}"

		kod_pocztowy_validator(kod)
		return kod

	def clean_rodo(self):
		rodo = self.cleaned_data.get("rodo")
		if rodo is not True:
			raise forms.ValidationError(
				"Aby wysłać formularz, musisz wyrazić zgodę na przetwarzanie danych osobowych."
			)
		return rodo

	def clean_zgoda_dane_zdrowotne(self):
		zgoda = self.cleaned_data.get("zgoda_dane_zdrowotne")
		if zgoda is not True:
			raise forms.ValidationError(
				"Bez zgody na przetwarzanie informacji o stanie wzroku nie możemy rozpatrzyć zgłoszenia."
			)
		return zgoda

	def clean_data_urodzenia(self):
		data = self.cleaned_data.get("data_urodzenia")
		if data is None:
			return data
		dzis = timezone.localdate()
		if data > dzis:
			raise forms.ValidationError("Data urodzenia nie może być w przyszłości.")
		if data.year < dzis.year - 120:
			raise forms.ValidationError("Sprawdź rok urodzenia, wygląda na błędny.")
		return data


class Dane_DodatkoweForm(DostepnyFormularzMixin, forms.ModelForm):
	pos6 = forms.DateField(
		label="Data ważności dokumentu",
		input_formats=FORMATY_DATY,
		help_text="Format: dd.mm.rrrr. Dokument musi być ważny do końca rejsu.",
		widget=forms.DateInput(format="%d.%m.%Y", attrs={"placeholder": "dd.mm.rrrr", "autocomplete": "off"}),
	)

	class Meta:
		model = Dane_Dodatkowe
		fields = [
			"poz1",
			"poz2",
			"poz3",
			"pos6",
			"pos7",
			"pos4",
			"pos5",
			"kontakt_alarmowy",
			"kontakt_alarmowy_telefon",
		]
		labels = {
			"poz1": "PESEL",
			"poz2": "Typ dokumentu",
			"poz3": "Numer dokumentu",
			"pos4": "Miejsce urodzenia",
			"pos5": "Obywatelstwo",
			"pos7": "Państwo wydania dokumentu",
			"kontakt_alarmowy": "Kontakt alarmowy: imię i nazwisko",
			"kontakt_alarmowy_telefon": "Kontakt alarmowy: numer telefonu",
		}
		help_texts = {
			"poz1": "11 cyfr",
			"poz2": "Dokument, który oddasz przy zaokrętowaniu",
			"poz3": "Numer dokumentu, który oddasz przy zaokrętowaniu",
			"pos4": "Miejscowość urodzenia zgodnie z dokumentem",
			"pos5": "Np. polskie",
			"pos7": "Np. Polska",
			"kontakt_alarmowy": "Osoba, którą powiadomimy w razie wypadku, np. Anna Kowalska (żona)",
			"kontakt_alarmowy_telefon": "Od 9 do 15 cyfr, np. 123456789 lub +48123456789",
		}
		widgets = {
			"poz1": forms.TextInput(attrs={"inputmode": "numeric", "maxlength": "11", "autocomplete": "off"}),
			"poz2": forms.Select(),
			"poz3": forms.TextInput(attrs={"autocomplete": "off", "maxlength": "30"}),
			"pos4": forms.TextInput(attrs={"maxlength": "100"}),
			"pos5": forms.TextInput(attrs={"maxlength": "50"}),
			"pos7": forms.TextInput(attrs={"maxlength": "60", "autocomplete": "country-name"}),
			"kontakt_alarmowy": forms.TextInput(attrs={"maxlength": "120"}),
			"kontakt_alarmowy_telefon": forms.TextInput(attrs={"autocomplete": "off", "inputmode": "tel", "maxlength": "20"}),
		}

	def __init__(self, *args, zgloszenie=None, **kwargs):
		self.zgloszenie = zgloszenie
		super().__init__(*args, **kwargs)
		self.fields["poz2"].choices = [PUSTA_OPCJA] + list(Dane_Dodatkowe.typ_dokumentu)
		for pole in ("pos7", "kontakt_alarmowy", "kontakt_alarmowy_telefon"):
			self.fields[pole].required = True
		# wartości zaszyfrowane kluczem rejsu: nie da się ich pokazać, więc
		# pole jest puste, a puste przy zapisie zostawia zapisaną wartość
		from .models import Zaszyfrowane

		self._zachowane = {}
		for pole in Dane_Dodatkowe.POLA_SZYFROWANE:
			v = getattr(self.instance, pole, None) if self.instance.pk else None
			if isinstance(v, Zaszyfrowane):
				self._zachowane[pole] = v
				self.initial[pole] = ""
				f = self.fields[pole]
				f.required = False
				f.help_text = "Zapisane i zaszyfrowane, więc nie widać poprzedniej wartości. Zostaw puste, żeby jej nie zmieniać, albo wpisz nową."
		if not self.initial.get("pos7") and "pos7" not in self._zachowane:
			self.initial["pos7"] = "Polska"
		self._ustaw_aria()

	def clean(self):
		cleaned = super().clean()
		for pole, v in self._zachowane.items():
			if not cleaned.get(pole) and pole not in self.errors:
				cleaned[pole] = v
		return cleaned

	def clean_poz1(self):
		pesel = (self.cleaned_data.get("poz1") or "").replace(" ", "")
		if not pesel and "poz1" in self._zachowane:
			return ""
		data = sprawdz_pesel(pesel)
		zgl = self.zgloszenie
		if zgl is not None and zgl.data_urodzenia and data != zgl.data_urodzenia:
			raise forms.ValidationError(
				"PESEL nie zgadza się z datą urodzenia podaną w zgłoszeniu "
				f"({zgl.data_urodzenia:%d.%m.%Y}). Sprawdź numer albo napisz do fundacji."
			)
		return pesel

	def clean_kontakt_alarmowy_telefon(self):
		telefon = (self.cleaned_data.get("kontakt_alarmowy_telefon") or "")
		for znak in " -()":
			telefon = telefon.replace(znak, "")
		if not telefon and "kontakt_alarmowy_telefon" in self._zachowane:
			return ""
		telefon_validator(telefon)
		return telefon

	def clean_poz3(self):
		return (self.cleaned_data.get("poz3") or "").strip().upper()

	def clean_pos6(self):
		data = self.cleaned_data.get("pos6")
		if data is None:
			return data
		koniec = self.zgloszenie.rejs.do if self.zgloszenie is not None else timezone.localdate()
		if data < koniec:
			raise forms.ValidationError(
				f"Dokument musi być ważny co najmniej do końca rejsu ({koniec:%d.%m.%Y})."
			)
		return data
