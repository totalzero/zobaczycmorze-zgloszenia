import logging
import uuid
from decimal import Decimal

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import models
from django.db.models import Case, Sum, When
from django.forms import ValidationError
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)


def _zbuduj_szyfrator():
	"""Aktualny klucz szyfruje, stare (DJANGO_FIELD_ENCRYPTION_OLD_KEYS) tylko odczytują."""
	klucze = [settings.DJANGO_FIELD_ENCRYPTION_KEY] + list(
		getattr(settings, "DJANGO_FIELD_ENCRYPTION_OLD_KEYS", [])
	)
	try:
		return MultiFernet([Fernet(k.encode()) for k in klucze])
	except (ValueError, TypeError) as e:
		raise ImproperlyConfigured(
			"DJANGO_FIELD_ENCRYPTION_KEY (lub klucz z DJANGO_FIELD_ENCRYPTION_OLD_KEYS) "
			"nie jest poprawnym kluczem Fernet."
		) from e


fernet = _zbuduj_szyfrator()


class DaneNiedostepne(str):
	"""Wartość, której nie dało się odszyfrować (zły lub utracony klucz).

	Wyświetla się jako „[dane niedostępne]”, a przy zapisie obiektu do bazy
	wraca oryginalny szyfrogram, więc dane nie zostają nadpisane.
	"""

	def __new__(cls, szyfrogram):
		obj = super().__new__(cls, "[dane niedostępne]")
		obj.szyfrogram = szyfrogram
		return obj


class EncryptedTextField(models.TextField):
	def from_db_value(self, value, expression, connection):
		if value is None:
			return value
		try:
			return fernet.decrypt(value.encode()).decode()
		except InvalidToken:
			logger.error(
				"Nie udało się odszyfrować pola %s (zły klucz DJANGO_FIELD_ENCRYPTION_KEY?)",
				self.name,
			)
			return DaneNiedostepne(value)

	def get_prep_value(self, value):
		if value is None:
			return value
		if isinstance(value, DaneNiedostepne):
			return value.szyfrogram
		return fernet.encrypt(str(value).encode()).decode()


class Rejs(models.Model):
	nazwa = models.CharField(max_length=200, null=False, blank=False)
	od = models.DateField(null=False, blank=False, verbose_name="data od")
	do = models.DateField(null=False, blank=False, verbose_name="data do")
	start = models.CharField(
		max_length=200, null=False, blank=False, verbose_name="port początkowy"
	)
	koniec = models.CharField(
		max_length=200, null=False, blank=False, verbose_name="port końcowy"
	)
	cena = models.DecimalField(default=1500, max_digits=10, decimal_places=2)
	zaliczka = models.DecimalField(default=500, max_digits=10, decimal_places=2)
	opis = models.TextField(default="tutaj opis rejsu", blank=False, null=False)
	aktywna_rekrutacja = models.BooleanField(default=True, verbose_name="aktywna rekrutacja")

	def __str__(self) -> str:
		return self.nazwa

	@property
	def reszta_do_zaplaty(self):
		return self.cena - self.zaliczka

	def clean(self):
		super().clean()
		if self.od and self.do and self.od > self.do:
			raise ValidationError(
				{"od": "Data rozpoczęcia nie może być późniejsza niż data zakończenia."}
			)


	class Meta:
		verbose_name = "Rejs"
		verbose_name_plural = "Rejsy"


class Wachta(models.Model):
	rejs = models.ForeignKey(Rejs, on_delete=models.CASCADE, related_name="wachty")
	nazwa = models.CharField(max_length=200)

	class Meta:
		verbose_name = "Wachta"
		verbose_name_plural = "Wachty"

	def __str__(self):
		return f"Wachta {self.nazwa} - {self.rejs}"


class Zgloszenie(models.Model):
	STATUS_ZAKWALIFIKOWANY = "Zakwalifikowany"
	STATUS_NIEZAKWALIFIKOWANY = "Niezakwalifikowany"
	STATUS_ODRZUCONE = "Odrzucone"
	statusy = [
		(STATUS_NIEZAKWALIFIKOWANY, "Niezakwalifikowany"),
		(STATUS_ZAKWALIFIKOWANY, "Zakwalifikowany"),
		(STATUS_ODRZUCONE, "Odrzucone"),
	]
	wzrok_statusy = [
		("WIDZI", "widzący"),
		("NIEWIDOMY", "niewidomy"),
		("SLABO-WIDZACY", "słabo widzący"),
		("lekko-slabo-widzacy", "lekko słabo widzący"),
		("bardzo-slabo-widzacy", "bardzo słabo widzący"),
		("prawie-niewidzacy", "prawie niewidomy"),
	]
	role_pola = [("ZALOGANT", "załogant"), ("OFICER-WACHTY", "oficer wachty"), ("starszy-oficer", "starszy oficer")]
	rozmiary_koszulek = [
		("XS", "XS"),
		("S", "S"),
		("M", "M"),
		("L", "L"),
		("XL", "XL"),
		("XXL", "XXL"),
		("XXXL", "XXXL")
	]
	obecnosc_pola = [("tak", "tak"), ("nie", "nie")]
	plec_pola = [("kobieta", "kobieta"), ("mezczyzna", "mężczyzna"), ("inna", "inna")]

	imie = models.CharField(
		max_length=100, null=False, blank=False, verbose_name="Imię"
	)
	nazwisko = models.CharField(
		max_length=100, null=False, blank=False, verbose_name="Nazwisko"
	)
	email = models.EmailField(null=False, blank=False, verbose_name="Adres e-mail")
	# do 15 cyfr i opcjonalny „+” (D9)
	telefon = models.CharField(
		max_length=16, blank=False, null=False, verbose_name="Numer telefonu"
	)
	data_urodzenia = models.DateField(blank=False, null=False, verbose_name="data urodzenia")
	plec = models.CharField(verbose_name="płeć", choices=plec_pola, max_length=10)
	adres = models.CharField(null=False, blank=False, max_length=120)
	kod_pocztowy = models.CharField(null=False, blank=False, verbose_name="kod pocztowy", max_length=12)
	miejscowosc = models.CharField(null=False, blank=False, max_length=255)
	obecnosc = models.CharField(
		max_length=3,
		choices=obecnosc_pola,
		verbose_name="uczestnictwo w zobaczyć morze")
	rodo = models.BooleanField(verbose_name="zgoda na przetwarzanie danych osobowych", help_text="zgadzam się na przetwarzanie danych osobowych zgodnie z polityką prywatności zobaczyć morze.")
	# Art. 9 RODO: status wzroku to dane dotyczące zdrowia, potrzebna osobna,
	# wyraźna zgoda (K6).
	zgoda_dane_zdrowotne = models.BooleanField(
		default=False,
		verbose_name="zgoda na przetwarzanie danych o stanie zdrowia (wzrok)",
	)
	data_zgod = models.DateTimeField(
		null=True, blank=True, editable=False, verbose_name="data wyrażenia zgód"
	)
	zanonimizowano = models.DateTimeField(
		null=True, blank=True, editable=False, verbose_name="data anonimizacji"
	)
	status = models.CharField(max_length=20, choices=statusy, default=STATUS_NIEZAKWALIFIKOWANY)
	rozmiar_koszulki = models.CharField(choices=rozmiary_koszulek, max_length=5, default="M", verbose_name="rozmiar koszulki")
	uwagi = models.TextField(max_length=800, blank=True, null=True)
	wzrok = models.CharField(
		max_length=25,
		choices=wzrok_statusy,
		verbose_name="Status wzroku",
	)
	rola = models.CharField(max_length=25, default="ZALOGANT", choices=role_pola)
	# PROTECT: usunięcie rejsu nie może skasować zgłoszeń z historią wpłat (W13)
	rejs = models.ForeignKey(Rejs, on_delete=models.PROTECT, related_name="zgloszenia")
	wachta = models.ForeignKey(
		Wachta,
		related_name="czlonkowie",
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
	)
	token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
	data_zgloszenia = models.DateTimeField(auto_now_add=True, editable=False)
	# Wynik wysyłki maila z potwierdzeniem zgłoszenia (W2). Dopóki mail nie
	# wyjdzie, strona zgłoszenia pokazuje link do zapisania i treść maila.
	mail_potwierdzenia_wyslany = models.BooleanField(
		default=False, editable=False, verbose_name="mail z potwierdzeniem wysłany"
	)
	mail_potwierdzenia_proba = models.DateTimeField(
		null=True, blank=True, editable=False,
		verbose_name="ostatnia próba wysłania potwierdzenia",
	)

	def wiek_w_dniu(self, dzien) -> int:
		born = self.data_urodzenia
		return dzien.year - born.year - ((dzien.month, dzien.day) < (born.month, born.day))

	@property
	def wiek(self) -> int:
		"""Wiek dziś (czas lokalny, nie UTC serwera)."""
		return self.wiek_w_dniu(timezone.localdate())

	@property
	def wiek_na_rejsie(self) -> int:
		"""Wiek w dniu rozpoczęcia rejsu (ubezpieczenie, crew list)."""
		return self.wiek_w_dniu(self.rejs.od)


	@property
	def suma_wplat(self) -> Decimal:
		"""Oblicza sumę wpłat minus zwroty (zoptymalizowane - jedno zapytanie SQL)."""
		result = self.wplaty.aggregate(
			wplaty_sum=Sum(
				Case(
					When(rodzaj__in=["wplata", "payu"], then="kwota"),
					default=Decimal("0"),
				)
			),
			zwroty_sum=Sum(
				Case(
					When(rodzaj="zwrot", then="kwota"),
					default=Decimal("0"),
				)
			),
		)
		wplaty = result["wplaty_sum"] or Decimal("0")
		zwroty = result["zwroty_sum"] or Decimal("0")
		return wplaty - zwroty

	@property
	def rejs_cena(self):
		return self.rejs.cena

	@property
	def do_zaplaty(self):
		return self.rejs.cena - self.suma_wplat

	@property
	def nadplata(self):
		return max(Decimal("0"), -self.do_zaplaty)

	@property
	def brakujaca_zaliczka(self):
		return max(Decimal("0"), self.rejs.zaliczka - self.suma_wplat)

	def __str__(self):
		return f"{self.imie} {self.nazwisko}"

	def clean(self):
		if self.wachta and self.wachta.rejs_id != self.rejs_id:
			raise ValidationError(
				"Wachta musi należeć do tego samego rejsu co zgłoszenie."
			)

	def get_absolute_url(self):
		return reverse("zgloszenie_details", kwargs={"token": self.token})

	class Meta:
		verbose_name = "Zgłoszenie"
		verbose_name_plural = "Zgłoszenia"
		constraints = [
			models.UniqueConstraint(
				fields=["rejs", "imie", "nazwisko", "email"],
				name="unique_zgloszenie_na_rejs_dla_osoby",
			)
		]



class Wplata(models.Model):
	RODZAJ_PAYU = "payu"
	rodzaje = [("wplata", "Wpłata"), ("zwrot", "Zwrot"), ("payu", "payu")]
	kwota = models.DecimalField(
		default=0, blank=False, null=False, max_digits=10, decimal_places=2
	)
	data = models.DateTimeField(auto_now_add=True)
	rodzaj = models.CharField(max_length=7, default="wplata", choices=rodzaje)
	opis = models.CharField(max_length=255, blank=True, null=True)
	zrodlo_id = models.CharField(null=True, blank=True, max_length=255, editable=False)
	# PROTECT: dowody wpłat trzeba przechowywać (W13); zamiast usuwać, anonimizować
	zgloszenie = models.ForeignKey(
		Zgloszenie,
		related_name="wplaty",
		on_delete=models.PROTECT,
	)

	class Meta:
		verbose_name = "Wpłata"
		verbose_name_plural = "Wpłaty"
		constraints = [
			# jedna wpłata na jedno zamówienie PayU (webhook i powrót uczestnika
			# mogą przyjść równocześnie)
			models.UniqueConstraint(
				fields=["zrodlo_id"],
				condition=models.Q(zrodlo_id__isnull=False),
				name="unikalna_wplata_zrodlo",
			)
		]

	def __str__(self):
		return f"Wpłata: {self.kwota} zł"


class Ogloszenie(models.Model):
	rejs = models.ForeignKey(Rejs, on_delete=models.CASCADE, related_name="ogloszenia")
	data = models.DateTimeField(auto_now_add=True)
	tytul = models.CharField(
		default="nowe ogłoszenie",
		max_length=100,
		null=False,
		blank=False,
		verbose_name="Tytuł",
	)
	text = models.TextField(default="krótka informacja o rejsie", verbose_name="Tekst")

	class Meta:
		verbose_name = "Ogłoszenie"
		verbose_name_plural = "Ogłoszenia"

	def __str__(self):
		return self.tytul

class Dane_Dodatkowe(models.Model):
	typ_dokumentu = [
		("paszport", "paszport"),
		("dowod-osobisty", "dowód osobisty")
	]
	
	zgloszenie = models.OneToOneField(
		Zgloszenie,
		on_delete=models.CASCADE,
		related_name="dane_dodatkowe"
	)
	poz1 = EncryptedTextField(max_length=11,
						   null=False,
						   blank=False,
						   verbose_name="PESEL")
	poz2 = EncryptedTextField(max_length=14,
								  choices=typ_dokumentu,
								  verbose_name="typ dokumentu")
	poz3 = EncryptedTextField(blank=False,
						   null=False,
						   max_length=30,
						   verbose_name="numer dokumentu")
	pos4 = EncryptedTextField(null=False, blank=False, verbose_name="miejsce urodzenia", default="", max_length=100)
	pos5 = EncryptedTextField(null=False, blank=False, default="", verbose_name="obywatelstwo", max_length=50)
	pos6 = models.DateField(verbose_name="data ważności dokumentu", max_length=10, null=False, blank=False)

	class Meta:
		verbose_name = "dane dodatkowe"
		verbose_name_plural = "dane dodatkowe"
		permissions = [
			("export_sensitive_data", "Może eksportować dane wrażliwe do raportów"),
		]

	def __str__(self) -> str:
		return f"dane dodatkowe dla zgłoszenia: {self.zgloszenie_id}"

	@staticmethod
	def _maskuj(wartosc, widoczne=4):
		"""Pokazuje najwyżej `widoczne` ostatnich znaków (krótsze wartości w całości ukryte)."""
		wartosc = wartosc or ""
		if len(wartosc) <= widoczne:
			return "*" * len(wartosc)
		return "*" * (len(wartosc) - widoczne) + wartosc[-widoczne:]

	@property
	def masked_pesel(self):
		return self._maskuj(self.poz1)

	@property
	def masked_dokument(self):
		return self._maskuj(self.poz3)


class PlatnoscPayU(models.Model):
	# Statusy zamówienia PayU (https://developers.payu.com, „Order statuses”).
	STATUS_NEW = "NEW"
	STATUS_PENDING = "PENDING"
	STATUS_WAITING = "WAITING_FOR_CONFIRMATION"
	STATUS_COMPLETED = "COMPLETED"
	STATUS_CANCELED = "CANCELED"

	STATUS_CHOICES = [
		(STATUS_NEW, "Nowa"),
		(STATUS_PENDING, "W toku"),
		(STATUS_WAITING, "Oczekuje na odbiór"),
		(STATUS_COMPLETED, "Zakończona"),
		(STATUS_CANCELED, "Anulowana"),
	]
	STATUSY_W_TOKU = (STATUS_NEW, STATUS_PENDING, STATUS_WAITING)

	TYP_CHOICES = [
		("zaliczka", "Zaliczka"),
		("reszta", "Reszta"),
	]

	zgloszenie = models.ForeignKey(
		"Zgloszenie",
		on_delete=models.PROTECT,
		related_name="platnosci_payu",
	)

	payu_order_id = models.CharField(max_length=64, blank=True, null=True)
	redirect_uri = models.URLField(max_length=1000, blank=True, default="")
	kwota = models.DecimalField(max_digits=10, decimal_places=2)
	typ = models.CharField(max_length=20, choices=TYP_CHOICES)
	status = models.CharField(
		max_length=30,
		choices=STATUS_CHOICES,
		default=STATUS_NEW,
	)
	utworzona = models.DateTimeField(auto_now_add=True)

	def __str__(self):
		return f"{self.zgloszenie} – {self.typ} – {self.kwota} PLN"
