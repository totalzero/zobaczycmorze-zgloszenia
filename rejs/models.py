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


class Zaszyfrowane(str):
	"""Wartość zaszyfrowana kluczem publicznym rejsu (rejs.szyfrowanie).

	Serwer sam jej nie odczyta; odszyfrowuje Dane_Dodatkowe.odszyfruj() kluczem
	rejsu odblokowanym hasłem kapitana lub głównego administratora.
	"""

	def __new__(cls, szyfrogram):
		obj = super().__new__(cls, "[zaszyfrowane]")
		obj.szyfrogram = szyfrogram
		return obj


class EncryptedTextField(models.TextField):
	def validate(self, value, model_instance):
		# zaszyfrowanej wartości nie da się porównać z listą wyboru
		if isinstance(value, Zaszyfrowane):
			return
		super().validate(value, model_instance)

	def from_db_value(self, value, expression, connection):
		if value is None:
			return value
		from .szyfrowanie import PREFIKS

		if value.startswith(PREFIKS):
			return Zaszyfrowane(value)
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
		if isinstance(value, (DaneNiedostepne, Zaszyfrowane)):
			return value.szyfrogram
		return fernet.encrypt(str(value).encode()).decode()


class Char32UUIDField(models.UUIDField):
	"""UUID zawsze jako char(32), także na MariaDB 10.7+ (gdzie Django użyłby
	natywnego typu uuid i przestałby pasować do istniejących kolumn)."""

	def db_type(self, connection):
		return "char(32)"

	def get_db_prep_value(self, value, connection, prepared=False):
		value = super().get_db_prep_value(value, connection, prepared)
		if value is not None and not isinstance(value, str):
			value = value.hex
		elif isinstance(value, str) and len(value) == 36:
			value = value.replace("-", "")
		return value

	def from_db_value(self, value, expression, connection):
		return self.to_python(value)


class Stanowisko(models.Model):
	"""Stanowisko na rejsie (lista edytowana w panelu), z nazwą do Crew List."""

	nazwa = models.CharField(max_length=100, unique=True, verbose_name="nazwa")
	nazwa_en = models.CharField(max_length=100, verbose_name="nazwa angielska (Crew List)", help_text="Np. Master, Chief Officer, Trainee.")
	kolejnosc = models.PositiveIntegerField(default=100, verbose_name="kolejność na liście")
	domyslne = models.BooleanField(default=False, verbose_name="domyślne dla nowych zgłoszeń")

	class Meta:
		verbose_name = "Stanowisko"
		verbose_name_plural = "Stanowiska na rejsie"
		ordering = ["kolejnosc", "nazwa"]

	def __str__(self):
		return self.nazwa

	@classmethod
	def domyslne_id(cls):
		obj = cls.objects.filter(domyslne=True).first() or cls.objects.order_by("-kolejnosc").first()
		return obj.pk if obj else None


class Rejs(models.Model):
	PRZYJAZD = "arrival"
	WYJAZD = "departure"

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
	limit_miejsc = models.PositiveIntegerField(null=True, blank=True, verbose_name="limit miejsc", help_text="Puste: bez limitu. Po zapełnieniu nowe zgłoszenia trafiają na listę rezerwową.")
	termin_zapisow = models.DateField(null=True, blank=True, verbose_name="termin zapisów", help_text="Ostatni dzień przyjmowania zgłoszeń. Puste: do dnia rozpoczęcia rejsu.")
	kapitanowie = models.ManyToManyField(
		settings.AUTH_USER_MODEL, blank=True, related_name="rejsy_kapitana", verbose_name="kapitan (konta w panelu)",
		help_text="Konta z rolą Kapitan, które widzą ten rejs, jego załogę i dane do Crew List.",
	)

	# nagłówek Crew List (IMO FAL Form 5)
	statek_nazwa = models.CharField(max_length=100, blank=True, verbose_name="nazwa statku")
	statek_imo = models.CharField(max_length=20, blank=True, verbose_name="numer IMO")
	statek_sygnal = models.CharField(max_length=20, blank=True, verbose_name="sygnał wywoławczy (call sign)")
	statek_bandera = models.CharField(max_length=60, blank=True, verbose_name="bandera (państwo)")
	numer_podrozy = models.CharField(max_length=40, blank=True, verbose_name="numer podróży (voyage number)")
	crew_list_kierunek = models.CharField(
		max_length=10, choices=[(WYJAZD, "wyjście z portu (departure)"), (PRZYJAZD, "wejście do portu (arrival)")],
		default=WYJAZD, verbose_name="Crew List: przyjście czy wyjście",
	)
	crew_list_port = models.CharField(max_length=100, blank=True, verbose_name="Crew List: port", help_text="Puste: port początkowy rejsu.")
	crew_list_data = models.DateField(null=True, blank=True, verbose_name="Crew List: data", help_text="Puste: data rozpoczęcia rejsu.")
	crew_list_ostatni_port = models.CharField(max_length=100, blank=True, verbose_name="Crew List: ostatni port zawinięcia")

	def __str__(self) -> str:
		return self.nazwa

	@property
	def archiwalny(self):
		"""Rejs po dacie zakończenia trafia do archiwum (tylko podgląd)."""
		return self.do < timezone.localdate()

	@property
	def ostatni_dzien_zapisow(self):
		return min(self.termin_zapisow, self.od) if self.termin_zapisow else self.od

	@property
	def zapisy_otwarte(self):
		dzis = timezone.localdate()
		if not self.aktywna_rekrutacja or self.od < dzis:
			return False
		return not (self.termin_zapisow and self.termin_zapisow < dzis)

	def zajete_miejsca(self):
		return self.zgloszenia.filter(status__in=Zgloszenie.STATUSY_ZAJMUJACE_MIEJSCE, zanonimizowano__isnull=True).count()

	@property
	def wolne_miejsca(self):
		if self.limit_miejsc is None:
			return None
		return max(self.limit_miejsc - self.zajete_miejsca(), 0)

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


class RejsArchiwalny(Rejs):
	"""Rejsy po dacie zakończenia (osobna sekcja panelu, tylko podgląd)."""

	class Meta:
		proxy = True
		verbose_name = "Rejs archiwalny"
		verbose_name_plural = "Archiwum rejsów"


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
	STATUS_REZERWOWA = "Rezerwowa"
	STATUS_REZYGNACJA = "Rezygnacja"
	statusy = [
		(STATUS_NIEZAKWALIFIKOWANY, "Niezakwalifikowany"),
		(STATUS_ZAKWALIFIKOWANY, "Zakwalifikowany"),
		(STATUS_REZERWOWA, "Lista rezerwowa"),
		(STATUS_REZYGNACJA, "Rezygnacja"),
		(STATUS_ODRZUCONE, "Odrzucone"),
	]
	STATUSY_ZAJMUJACE_MIEJSCE = (STATUS_NIEZAKWALIFIKOWANY, STATUS_ZAKWALIFIKOWANY)
	STATUSY_NIEAKTYWNE = (STATUS_ODRZUCONE, STATUS_REZYGNACJA)
	wzrok_statusy = [
		("WIDZI", "widzący"),
		("NIEWIDOMY", "niewidomy"),
		("SLABO-WIDZACY", "słabo widzący"),
		("lekko-slabo-widzacy", "lekko słabo widzący"),
		("bardzo-slabo-widzacy", "bardzo słabo widzący"),
		("prawie-niewidzacy", "prawie niewidomy"),
	]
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
	stanowisko = models.ForeignKey(
		Stanowisko, on_delete=models.PROTECT, null=True, blank=True, related_name="zgloszenia",
		default=Stanowisko.domyslne_id, verbose_name="stanowisko na rejsie",
	)
	data_rezygnacji = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="data rezygnacji")
	# PROTECT: usunięcie rejsu nie może skasować zgłoszeń z historią wpłat (W13)
	rejs = models.ForeignKey(Rejs, on_delete=models.PROTECT, related_name="zgloszenia")
	wachta = models.ForeignKey(
		Wachta,
		related_name="czlonkowie",
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
	)
	token = Char32UUIDField(default=uuid.uuid4, unique=True, editable=False)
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

	@property
	def nazwa_stanowiska(self):
		return self.stanowisko.nazwa if self.stanowisko_id else ""

	@property
	def stan_platnosci(self):
		"""Stan płatności tekstem (lista w panelu, raporty)."""
		return opis_stanu_platnosci(self.suma_wplat, self.rejs.zaliczka, self.rejs.cena)

	def brakujace_dane_crew_list(self):
		"""Czego brakuje do Crew List i ubezpieczenia (bez odczytu szyfrowanych pól)."""
		d = getattr(self, "dane_dodatkowe", None)
		if d is None:
			return ["PESEL, dokument tożsamości, miejsce urodzenia, obywatelstwo, kontakt alarmowy"]
		braki = list(d.braki or [])
		if d.pos6 and d.pos6 < self.rejs.do:
			braki.append(f"ważny dokument (obecny traci ważność {d.pos6:%d.%m.%Y}, przed końcem rejsu)")
		return braki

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



def opis_stanu_platnosci(suma, zaliczka, cena):
	if suma <= 0:
		return "brak wpłat"
	if suma < zaliczka:
		return "zaliczka niepełna"
	if suma < cena:
		return "zaliczka wpłacona"
	if suma == cena:
		return "opłacone w całości"
	return "nadpłata"


class Wplata(models.Model):
	RODZAJ_PAYU = "payu"
	rodzaje = [("wplata", "Wpłata"), ("zwrot", "Zwrot"), ("payu", "payu")]
	kwota = models.DecimalField(
		default=0, blank=False, null=False, max_digits=10, decimal_places=2
	)
	data = models.DateTimeField(default=timezone.now, verbose_name="data wpłaty", help_text="Data przelewu lub wpłaty (domyślnie teraz).")
	wprowadzono = models.DateTimeField(auto_now_add=True, null=True, verbose_name="wprowadzono do systemu")
	rodzaj = models.CharField(max_length=7, default="wplata", choices=rodzaje)
	opis = models.CharField(max_length=255, blank=True, null=True)
	zrodlo_id = models.CharField(null=True, blank=True, max_length=255, editable=False)
	# PROTECT: dowody wpłat trzeba przechowywać (W13); zamiast usuwać, anonimizować
	zgloszenie = models.ForeignKey(
		Zgloszenie,
		related_name="wplaty",
		on_delete=models.PROTECT,
		verbose_name="zgłoszenie",
	)

	class Meta:
		verbose_name = "Wpłata"
		verbose_name_plural = "Wpłaty"
		constraints = [
			# jedna wpłata na jedno zamówienie PayU (webhook i powrót uczestnika
			# mogą przyjść równocześnie)
			# bez warunku: MySQL nie obsługuje indeksów warunkowych, a puste
			# (NULL) wartości i tak się nie wykluczają
			models.UniqueConstraint(fields=["zrodlo_id"], name="unikalna_wplata_zrodlo_id")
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
	pos7 = EncryptedTextField(blank=True, default="", verbose_name="państwo wydania dokumentu", max_length=60)
	kontakt_alarmowy = EncryptedTextField(blank=True, default="", verbose_name="kontakt alarmowy: imię i nazwisko", max_length=120)
	kontakt_alarmowy_telefon = EncryptedTextField(blank=True, default="", verbose_name="kontakt alarmowy: telefon", max_length=20)
	# lista brakujących pól liczona przy zapisie, żeby kompletność dało się
	# sprawdzić bez odszyfrowywania danych
	braki = models.JSONField(default=list, blank=True, editable=False)
	kompletne = models.BooleanField(default=False, editable=False, verbose_name="komplet danych")

	POLA_WYMAGANE = (
		("poz1", "PESEL"), ("poz2", "typ dokumentu"), ("poz3", "numer dokumentu"), ("pos4", "miejsce urodzenia"),
		("pos5", "obywatelstwo"), ("pos7", "państwo wydania dokumentu"), ("kontakt_alarmowy", "kontakt alarmowy"),
		("kontakt_alarmowy_telefon", "telefon kontaktu alarmowego"),
	)

	# pola szyfrowane kluczem publicznym rejsu, gdy szyfrowanie jest włączone
	POLA_SZYFROWANE = ("poz1", "poz2", "poz3", "pos4", "pos5", "pos7", "kontakt_alarmowy", "kontakt_alarmowy_telefon")

	def policz_braki(self):
		return [opis for pole, opis in self.POLA_WYMAGANE if not str(getattr(self, pole) or "").strip()]

	def _aad(self, pole):
		return f"dane:{self.zgloszenie_id}:{pole}"

	@property
	def zaszyfrowane(self):
		return any(isinstance(getattr(self, p), Zaszyfrowane) for p in self.POLA_SZYFROWANE)

	def zaszyfruj(self):
		"""Szyfruje jawne wartości kluczem publicznym rejsu (jeśli rejs go ma)."""
		from .szyfrowanie import zaszyfruj_dla

		klucz = KluczRejsu.objects.filter(rejs_id=self.zgloszenie.rejs_id).first()
		if klucz is None:
			return False
		publiczny = klucz.publiczny_bajty
		for pole in self.POLA_SZYFROWANE:
			v = getattr(self, pole)
			if v and not isinstance(v, (Zaszyfrowane, DaneNiedostepne)):
				setattr(self, pole, Zaszyfrowane(zaszyfruj_dla(publiczny, str(v).encode(), self._aad(pole))))
		return True

	def odszyfruj(self, prywatny_rejsu):
		"""Zamienia zaszyfrowane wartości na jawne (tylko w pamięci)."""
		from .szyfrowanie import BladSzyfrowania, odszyfruj

		for pole in self.POLA_SZYFROWANE:
			v = getattr(self, pole)
			if isinstance(v, Zaszyfrowane):
				try:
					setattr(self, pole, odszyfruj(prywatny_rejsu, v.szyfrogram, self._aad(pole)).decode())
				except BladSzyfrowania:
					logger.error("Nie udało się odszyfrować pola %s danych %s", pole, self.pk)
		return self

	def save(self, *args, **kwargs):
		self.zaszyfruj()
		self.braki = self.policz_braki()
		self.kompletne = not self.braki
		uf = kwargs.get("update_fields")
		if uf is not None:
			kwargs["update_fields"] = list(set(uf) | {"braki", "kompletne"})
		super().save(*args, **kwargs)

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
		if isinstance(self.poz1, Zaszyfrowane):
			return "zapisany (zaszyfrowany)"
		return self._maskuj(self.poz1)

	@property
	def masked_dokument(self):
		if isinstance(self.poz3, Zaszyfrowane):
			return "zapisany (zaszyfrowany)"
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

	class Meta:
		verbose_name = "Płatność PayU"
		verbose_name_plural = "Płatności PayU"

	def __str__(self):
		return f"{self.zgloszenie} – {self.typ} – {self.kwota} PLN"


# ==============================================================================
# Ustawienia w panelu, szablony maili, dziennik maili i zdarzeń
# ==============================================================================


class Ustawienia(models.Model):
	"""Jeden rekord (pk=1) z konfiguracją edytowaną w panelu.

	Puste pole znaczy „użyj wartości z .env” (settings), więc instancja bez
	wypełnionych ustawień działa jak dotąd. Sekrety są zaszyfrowane i w panelu
	tylko do wpisania (rejs.admin.UstawieniaForm).
	"""

	BACKENDY = [
		("", "z pliku .env"),
		("django.core.mail.backends.smtp.EmailBackend", "SMTP (prawdziwa wysyłka)"),
		("django.core.mail.backends.console.EmailBackend", "konsola (tylko log, bez wysyłki)"),
		("django.core.mail.backends.filebased.EmailBackend", "pliki (bez wysyłki)"),
	]
	SZYFROWANIE_SMTP = [("", "z pliku .env"), ("tls", "STARTTLS (zwykle port 587)"), ("ssl", "SSL (zwykle port 465)"), ("brak", "bez szyfrowania")]
	PAYU_ENV = [("", "z pliku .env"), ("sandbox", "sandbox (testy)"), ("production", "produkcja")]

	# dane fundacji używane w mailach i na stronie
	nazwa_fundacji = models.CharField(max_length=200, default="Fundacja Zobaczyć Morze im. Tomka Opoki")
	adres_fundacji = models.TextField(default="ul. Gryfa Pomorskiego 87b / 1\n81-572 Gdynia", verbose_name="adres fundacji")
	email_fundacji = models.EmailField(default="fundacja@zobaczycmorze.pl", verbose_name="adres e-mail fundacji")
	kontakt_telefoniczny = models.CharField(max_length=200, blank=True, default="Robert: +48 601 323 630", verbose_name="kontakt telefoniczny", help_text="Pokazywany w mailach, np. „Robert: +48 601 323 630”.")
	numer_konta = models.CharField(max_length=60, default="32 1140 2004 0000 3102 7660 0864", verbose_name="numer rachunku bankowego")
	nazwa_banku = models.CharField(max_length=100, blank=True, default="mBank", verbose_name="nazwa banku")
	strona_www = models.URLField(blank=True, default="https://www.zobaczycmorze.pl", verbose_name="strona internetowa fundacji")
	termin_zaliczki_dni = models.PositiveIntegerField(default=15, verbose_name="termin wpłaty zaliczki (dni od zgłoszenia)")
	termin_doplaty_dni = models.PositiveIntegerField(default=14, verbose_name="termin dopłaty (dni od zakwalifikowania)")
	stopka_maila = models.TextField(
		blank=True,
		default="{{ nazwa_fundacji }}\n{{ adres_fundacji }}\n{{ email_fundacji }}",
		verbose_name="stopka maili",
		help_text="Dopisywana na końcu każdego maila. Można używać tych samych zmiennych co w szablonach maili.",
	)

	# poczta
	email_backend = models.CharField(max_length=100, blank=True, choices=BACKENDY, verbose_name="sposób wysyłki maili")
	smtp_host = models.CharField(max_length=200, blank=True, verbose_name="serwer SMTP")
	smtp_port = models.PositiveIntegerField(null=True, blank=True, verbose_name="port SMTP")
	smtp_uzytkownik = models.CharField(max_length=200, blank=True, verbose_name="użytkownik SMTP")
	smtp_haslo = EncryptedTextField(blank=True, default="", verbose_name="hasło SMTP")
	smtp_szyfrowanie = models.CharField(max_length=5, blank=True, choices=SZYFROWANIE_SMTP, verbose_name="szyfrowanie SMTP")
	nadawca = models.CharField(max_length=200, blank=True, verbose_name="adres nadawcy", help_text="Np. „Fundacja Zobaczyć Morze <zgloszenia@zobaczycmorze.pl>”. Puste: z .env.")
	odpowiedz_do = models.CharField(max_length=500, blank=True, verbose_name="adres do odpowiedzi (Reply-To)", help_text="Kilka adresów oddziel przecinkami. Puste: z .env.")
	adresy_bledow = models.CharField(max_length=500, blank=True, verbose_name="adresy do raportów o błędach", help_text="Kilka adresów oddziel przecinkami. Puste: z .env (ADMINS).")
	limit_maili_na_przebieg = models.PositiveIntegerField(default=50, verbose_name="limit maili z kolejki na jedno uruchomienie", help_text="Kolejkę (ogłoszenia, ponaglenia, maile do wielu osób) wysyła zadanie cron. Limit chroni przed przekroczeniem dziennego limitu hostingu.")

	# PayU
	payu_env = models.CharField(max_length=10, blank=True, choices=PAYU_ENV, verbose_name="środowisko PayU")
	payu_pos_id = models.CharField(max_length=50, blank=True, verbose_name="PayU: identyfikator punktu (POS ID)")
	payu_client_id = models.CharField(max_length=100, blank=True, verbose_name="PayU: client_id (OAuth)")
	payu_client_secret = EncryptedTextField(blank=True, default="", verbose_name="PayU: client_secret (OAuth)")
	payu_drugi_klucz = EncryptedTextField(blank=True, default="", verbose_name="PayU: drugi klucz (MD5)")
	payu_odcisk = models.CharField(max_length=64, blank=True, default="", editable=False)
	payu_sprawdzono = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="ostatnie sprawdzenie połączenia z PayU")

	# strona i RODO
	site_url = models.URLField(blank=True, verbose_name="adres strony (w linkach w mailach)", help_text="Np. https://zgloszenia.zobaczycmorze.pl. Puste: z .env.")
	polityka_prywatnosci_url = models.URLField(blank=True, verbose_name="adres polityki prywatności", help_text="Puste: strona /polityka-prywatnosci/ albo wartość z .env.")
	retencja_danych_dodatkowych_dni = models.PositiveIntegerField(null=True, blank=True, verbose_name="usuwanie PESEL-i i dokumentów (dni po rejsie)", help_text="Puste: z .env (domyślnie 30).")
	retencja_zgloszen_dni = models.PositiveIntegerField(null=True, blank=True, verbose_name="anonimizacja zgłoszeń (dni po rejsie)", help_text="Puste: z .env (domyślnie 365).")
	retencja_dziennika_dni = models.PositiveIntegerField(default=730, verbose_name="przechowywanie dziennika zdarzeń i maili (dni)")

	# szyfrowanie kluczem publicznym (rejs.klucze): klucz publiczny klucza awaryjnego
	klucz_awaryjny = models.CharField(max_length=60, blank=True, editable=False)
	szyfrowanie_wlaczono = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="szyfrowanie kluczem publicznym włączone")

	zmieniono = models.DateTimeField(auto_now=True, verbose_name="ostatnia zmiana")
	smtp_haslo_zmienione = models.DateTimeField(null=True, blank=True, editable=False)
	payu_client_secret_zmieniony = models.DateTimeField(null=True, blank=True, editable=False)
	payu_drugi_klucz_zmieniony = models.DateTimeField(null=True, blank=True, editable=False)

	SEKRETY = ("smtp_haslo", "payu_client_secret", "payu_drugi_klucz")

	class Meta:
		verbose_name = "Ustawienia"
		verbose_name_plural = "Ustawienia"

	def __str__(self):
		return "Ustawienia platformy"

	def save(self, *args, **kwargs):
		self.pk = 1
		super().save(*args, **kwargs)

	@classmethod
	def biezace(cls):
		obj = cls.objects.filter(pk=1).first()
		if obj is None:
			obj, _ = cls.objects.get_or_create(pk=1)
		return obj


class SzablonMaila(models.Model):
	"""Treść maila edytowana w panelu. Zmienne w podwójnych klamrach, np. {{ imie }}."""

	ZGLOSZENIE_UTWORZONE = "zgloszenie_utworzone"
	ZAKWALIFIKOWANY = "zakwalifikowany"
	ODRZUCONY = "odrzucony"
	LISTA_REZERWOWA = "lista_rezerwowa"
	REZYGNACJA = "rezygnacja"
	WACHTA = "wachta"
	WPLATA = "wplata"
	ZWROT = "zwrot"
	OGLOSZENIE = "ogloszenie"
	PONAGLENIE_ZALICZKA = "ponaglenie_zaliczka"
	PONAGLENIE_DOPLATA = "ponaglenie_doplata"
	PONAGLENIE_DANE = "ponaglenie_dane"
	KODY = [
		(ZGLOSZENIE_UTWORZONE, "Potwierdzenie zgłoszenia"),
		(ZAKWALIFIKOWANY, "Zakwalifikowanie na rejs"),
		(ODRZUCONY, "Odrzucenie zgłoszenia"),
		(LISTA_REZERWOWA, "Wpisanie na listę rezerwową"),
		(REZYGNACJA, "Potwierdzenie rezygnacji"),
		(WACHTA, "Przydział do wachty"),
		(WPLATA, "Potwierdzenie wpłaty"),
		(ZWROT, "Potwierdzenie zwrotu"),
		(OGLOSZENIE, "Nowe ogłoszenie"),
		(PONAGLENIE_ZALICZKA, "Ponaglenie: zaliczka"),
		(PONAGLENIE_DOPLATA, "Ponaglenie: dopłata"),
		(PONAGLENIE_DANE, "Ponaglenie: dane do ubezpieczenia i Crew List"),
	]

	kod = models.CharField(max_length=40, choices=KODY, unique=True, verbose_name="rodzaj maila")
	temat = models.CharField(max_length=300)
	tresc = models.TextField(verbose_name="treść")
	zmieniono = models.DateTimeField(auto_now=True, verbose_name="ostatnia zmiana")

	class Meta:
		verbose_name = "Szablon maila"
		verbose_name_plural = "Szablony maili"
		ordering = ["kod"]

	def __str__(self):
		return self.get_kod_display()


class Mail(models.Model):
	"""Każdy mail wychodzący: treść, adresat, stan wysyłki (kolejka i historia)."""

	OCZEKUJE = "oczekuje"
	WYSLANY = "wyslany"
	BLAD = "blad"
	ANULOWANY = "anulowany"
	STATUSY = [
		(OCZEKUJE, "w kolejce"),
		(WYSLANY, "wysłany"),
		(BLAD, "błąd wysyłki"),
		(ANULOWANY, "anulowany"),
	]
	MAKS_PROB = 5

	utworzono = models.DateTimeField(auto_now_add=True, db_index=True)
	adresat = models.CharField(max_length=254, verbose_name="do")
	temat = models.CharField(max_length=300)
	tresc_txt = models.TextField(verbose_name="treść (tekst)")
	tresc_html = models.TextField(blank=True, verbose_name="treść (HTML)")
	rodzaj = models.CharField(max_length=40, blank=True, verbose_name="rodzaj")
	status = models.CharField(max_length=10, choices=STATUSY, default=OCZEKUJE, db_index=True)
	proby = models.PositiveIntegerField(default=0, verbose_name="liczba prób")
	ostatni_blad = models.TextField(blank=True, verbose_name="ostatni błąd")
	wyslano = models.DateTimeField(null=True, blank=True, verbose_name="wysłano")
	ostatnia_proba = models.DateTimeField(null=True, blank=True, verbose_name="ostatnia próba")
	zgloszenie = models.ForeignKey(Zgloszenie, null=True, blank=True, on_delete=models.SET_NULL, related_name="maile")
	rejs = models.ForeignKey(Rejs, null=True, blank=True, on_delete=models.SET_NULL, related_name="maile")
	zlecil = models.CharField(max_length=150, blank=True, verbose_name="zlecił", help_text="Konto w panelu albo „system”.")

	class Meta:
		verbose_name = "Mail wychodzący"
		verbose_name_plural = "Maile wychodzące"
		ordering = ["-utworzono"]

	def __str__(self):
		return f"{self.temat} → {self.adresat}"


class Zdarzenie(models.Model):
	"""Dziennik: kto, kiedy i co zrobił (panel, uczestnik, PayU, system)."""

	LOGOWANIE = "logowanie"
	DODANIE = "dodanie"
	ZMIANA = "zmiana"
	USUNIECIE = "usuniecie"
	MAIL = "mail"
	PLATNOSC = "platnosc"
	UCZESTNIK = "uczestnik"
	DANE_WRAZLIWE = "dane_wrazliwe"
	EKSPORT = "eksport"
	AKCJA = "akcja"
	SYSTEM = "system"
	BEZPIECZENSTWO = "bezpieczenstwo"
	KATEGORIE = [
		(LOGOWANIE, "logowanie do panelu"),
		(DODANIE, "dodanie"),
		(ZMIANA, "zmiana"),
		(USUNIECIE, "usunięcie"),
		(MAIL, "mail"),
		(PLATNOSC, "płatność"),
		(UCZESTNIK, "działanie uczestnika"),
		(DANE_WRAZLIWE, "dostęp do danych wrażliwych"),
		(EKSPORT, "eksport, raport"),
		(AKCJA, "akcja w panelu"),
		(SYSTEM, "system"),
		(BEZPIECZENSTWO, "bezpieczeństwo"),
	]

	czas = models.DateTimeField(auto_now_add=True, db_index=True)
	kategoria = models.CharField(max_length=20, choices=KATEGORIE, db_index=True)
	kto = models.CharField(max_length=150, verbose_name="kto", help_text="Konto w panelu, „uczestnik”, „PayU” albo „system”.")
	uzytkownik = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", verbose_name="konto")
	ip = models.GenericIPAddressField(null=True, blank=True, verbose_name="adres IP")
	opis = models.TextField()
	obiekt_typ = models.CharField(max_length=60, blank=True, verbose_name="rodzaj obiektu")
	obiekt_id = models.CharField(max_length=40, blank=True, verbose_name="identyfikator obiektu")
	obiekt_nazwa = models.CharField(max_length=300, blank=True, verbose_name="obiekt")
	zmiany = models.JSONField(null=True, blank=True)
	rejs = models.ForeignKey(Rejs, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
	zgloszenie = models.ForeignKey(Zgloszenie, null=True, blank=True, on_delete=models.SET_NULL, related_name="zdarzenia")

	class Meta:
		verbose_name = "Zdarzenie"
		verbose_name_plural = "Dziennik zdarzeń"
		ordering = ["-czas", "-id"]

	def __str__(self):
		return f"{self.czas:%Y-%m-%d %H:%M} {self.kto}: {self.opis[:80]}"


# ==============================================================================
# Klucze do szyfrowania danych wrażliwych (rejs.szyfrowanie, rejs.klucze)
# ==============================================================================


class KluczKonta(models.Model):
	"""Para kluczy konta; prywatny zaszyfrowany kluczem z hasła logowania."""

	uzytkownik = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="klucz_zm")
	publiczny = models.CharField(max_length=60)
	sol = models.CharField(max_length=40)
	prywatny = models.CharField(max_length=120)
	utworzono = models.DateTimeField(auto_now=True)

	class Meta:
		verbose_name = "klucz konta"
		verbose_name_plural = "klucze kont"

	@property
	def publiczny_bajty(self):
		import base64

		return base64.b64decode(self.publiczny)


class KluczRejsu(models.Model):
	rejs = models.OneToOneField(Rejs, on_delete=models.CASCADE, related_name="klucz")
	publiczny = models.CharField(max_length=60)
	utworzono = models.DateTimeField(auto_now_add=True)

	class Meta:
		verbose_name = "klucz rejsu"
		verbose_name_plural = "klucze rejsów"

	@property
	def publiczny_bajty(self):
		import base64

		return base64.b64decode(self.publiczny)


class DostepDoRejsu(models.Model):
	"""Klucz prywatny rejsu zaszyfrowany dla jednego konta (puste konto: klucz awaryjny)."""

	rejs = models.ForeignKey(Rejs, on_delete=models.CASCADE, related_name="dostepy")
	uzytkownik = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="dostepy_zm")
	klucz = models.TextField()
	utworzono = models.DateTimeField(auto_now_add=True)

	class Meta:
		verbose_name = "dostęp do danych rejsu"
		verbose_name_plural = "dostępy do danych rejsów"
		constraints = [models.UniqueConstraint(fields=["rejs", "uzytkownik"], name="dostep_rejs_konto")]
