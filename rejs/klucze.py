"""Klucze kont i rejsów: logowanie, nadawanie dostępu, włączenie szyfrowania.

Kto dostaje klucz prywatny rejsu: główni administratorzy (superużytkownicy)
i kapitanowie rejsu, o ile mają klucz konta, oraz klucz awaryjny. Klucz
rejsu dla nowej osoby może zaszyfrować tylko ktoś, kto już go ma i jest
zalogowany (albo klucz awaryjny, komenda odzyskaj_dostep).
"""
import base64

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.db import transaction
from django.dispatch import receiver
from django.utils import timezone

from . import szyfrowanie as sz


def _b64(b):
	return base64.b64encode(b).decode()


def wlaczone():
	from .konfiguracja import ustawienia

	return bool(ustawienia().klucz_awaryjny)


# ---------- klucz konta ----------

def utworz_klucz_konta(user, haslo):
	"""Nowa para kluczy konta; stare dostępy tracą ważność i są usuwane."""
	from .models import DostepDoRejsu, KluczKonta

	prywatny, publiczny = sz.nowa_para()
	sol, zamkniety = sz.zamknij_haslem(prywatny, haslo)
	KluczKonta.objects.update_or_create(uzytkownik=user, defaults={"publiczny": _b64(publiczny), "sol": sol, "prywatny": zamkniety})
	DostepDoRejsu.objects.filter(uzytkownik=user).delete()
	return prywatny


def klucz_konta(request):
	return sz.z_sesji(request)


class Backend(ModelBackend):
	"""ModelBackend, który zapamiętuje hasło do końca żądania logowania,
	żeby odblokować klucz konta (sygnał user_logged_in)."""

	def authenticate(self, request, username=None, password=None, **kwargs):
		user = super().authenticate(request, username=username, password=password, **kwargs)
		if user is not None and request is not None:
			request._zm_haslo = password
		return user


@receiver(user_logged_in)
def po_zalogowaniu(sender, request, user, **kwargs):
	haslo = getattr(request, "_zm_haslo", None)
	if request is None or not haslo:
		return
	request._zm_haslo = None
	from .models import KluczKonta

	kk = KluczKonta.objects.filter(uzytkownik=user).first()
	prywatny = None
	if kk is not None:
		try:
			prywatny = sz.otworz_haslem(kk.sol, kk.prywatny, haslo)
		except sz.BladSzyfrowania:
			prywatny = None
	if prywatny is None:
		# brak klucza albo hasło zmienione poza panelem: nowy klucz, dostęp
		# do rejsów nada ponownie główny administrator
		prywatny = utworz_klucz_konta(user, haslo)
	sz.do_sesji(request, prywatny)
	if hasattr(request, "_zm_klucz_konta"):
		del request._zm_klucz_konta
	if wlaczone():
		uzupelnij_dostepy(request)


@receiver(user_logged_out)
def po_wylogowaniu(sender, request, user, **kwargs):
	if request is not None:
		request._zm_usun_ciasteczko = True


class ZmianaHasla:
	"""„Walidator” haseł, który tylko reaguje na zmianę hasła (Django woła
	password_changed przy każdym zapisie nowego hasła)."""

	def validate(self, password, user=None):
		return None

	def get_help_text(self):
		return ""

	def password_changed(self, password, user):
		from .dziennik import biezace_zadanie
		from .models import KluczKonta

		if user is None or user.pk is None:
			return
		request = biezace_zadanie()
		kk = KluczKonta.objects.filter(uzytkownik=user).first()
		wlasne = request is not None and getattr(request, "user", None) is not None and request.user.pk == user.pk
		prywatny = sz.z_sesji(request) if (kk is not None and wlasne) else None
		if prywatny is not None:
			# zmiana własnego hasła: ten sam klucz, nowe zabezpieczenie
			kk.sol, kk.prywatny = sz.zamknij_haslem(prywatny, password)
			kk.save(update_fields=["sol", "prywatny", "utworzono"])
			return
		utworz_klucz_konta(user, password)
		if request is not None and wlaczone() and sz.z_sesji(request) is not None:
			uzupelnij_dostepy(request)


# ---------- klucz rejsu ----------

def odbiorcy(rejs):
	"""Konta, które powinny mieć klucz rejsu (z kluczem konta)."""
	User = get_user_model()
	from django.db.models import Q

	return User.objects.filter(Q(is_superuser=True) | Q(rejsy_kapitana=rejs), is_active=True, klucz_zm__isnull=False).distinct().select_related("klucz_zm")


def _zaszyfruj_klucz_rejsu(prywatny_rejsu, publiczny_odbiorcy, rejs, user):
	return sz.zaszyfruj_dla(publiczny_odbiorcy, prywatny_rejsu, f"rejs:{rejs.pk}:konto:{user.pk if user else 'awaryjny'}")


def zaloz_klucz_rejsu(rejs):
	"""Klucz nowego rejsu: dla odbiorców i klucza awaryjnego. Zwraca klucz prywatny albo None."""
	from .konfiguracja import ustawienia
	from .models import DostepDoRejsu, KluczRejsu

	u = ustawienia()
	if not u.klucz_awaryjny or KluczRejsu.objects.filter(rejs=rejs).exists():
		return None
	prywatny, publiczny = sz.nowa_para()
	KluczRejsu.objects.create(rejs=rejs, publiczny=_b64(publiczny))
	DostepDoRejsu.objects.create(rejs=rejs, uzytkownik=None, klucz=_zaszyfruj_klucz_rejsu(prywatny, base64.b64decode(u.klucz_awaryjny), rejs, None))
	for user in odbiorcy(rejs):
		DostepDoRejsu.objects.create(rejs=rejs, uzytkownik=user, klucz=_zaszyfruj_klucz_rejsu(prywatny, user.klucz_zm.publiczny_bajty, rejs, user))
	return prywatny


def klucz_rejsu(request, rejs):
	"""Klucz prywatny rejsu dla zalogowanego konta albo None."""
	from .models import DostepDoRejsu

	cache = request.__dict__.setdefault("_zm_klucze_rejsow", {})
	if rejs.pk in cache:
		return cache[rejs.pk]
	wynik = None
	prywatny_konta = sz.z_sesji(request)
	if prywatny_konta is not None:
		d = DostepDoRejsu.objects.filter(rejs=rejs, uzytkownik=request.user).first()
		if d is not None:
			try:
				wynik = sz.odszyfruj(prywatny_konta, d.klucz, f"rejs:{rejs.pk}:konto:{request.user.pk}")
			except sz.BladSzyfrowania:
				wynik = None
	cache[rejs.pk] = wynik
	return wynik


def uzupelnij_dostepy(request, rejsy=None):
	"""Nadaje brakujące dostępy (jeśli zalogowany ma klucz rejsu) i usuwa
	dostępy kont, które już nie są kapitanem ani głównym administratorem.
	Zwraca listę (rejs, konto), którym nie dało się nadać dostępu."""
	from .models import DostepDoRejsu, Rejs

	if rejsy is None:
		rejsy = Rejs.objects.filter(klucz__isnull=False)
	brakujace = []
	for rejs in rejsy:
		if not hasattr(rejs, "klucz"):
			continue
		maja = set(DostepDoRejsu.objects.filter(rejs=rejs, uzytkownik__isnull=False).values_list("uzytkownik_id", flat=True))
		powinni = {u.pk: u for u in odbiorcy(rejs)}
		DostepDoRejsu.objects.filter(rejs=rejs, uzytkownik_id__in=maja - set(powinni)).delete()
		nowi = [u for pk, u in powinni.items() if pk not in maja]
		if not nowi:
			continue
		prywatny = klucz_rejsu(request, rejs)
		for user in nowi:
			if prywatny is None:
				brakujace.append((rejs, user))
			else:
				DostepDoRejsu.objects.create(rejs=rejs, uzytkownik=user, klucz=_zaszyfruj_klucz_rejsu(prywatny, user.klucz_zm.publiczny_bajty, rejs, user))
	return brakujace


# ---------- włączenie i odzyskiwanie ----------

@transaction.atomic
def wlacz(request):
	"""Tworzy klucz awaryjny i klucze rejsów, szyfruje istniejące dane.
	Zwraca klucz awaryjny jako tekst do zapisania (pokazywany tylko raz)."""
	from .konfiguracja import ustawienia
	from .models import Dane_Dodatkowe, DaneNiedostepne, Rejs, Ustawienia

	if not request.user.is_superuser or sz.z_sesji(request) is None:
		raise sz.BladSzyfrowania("Włączyć szyfrowanie może tylko główny administrator po ponownym zalogowaniu.")
	u = Ustawienia.objects.select_for_update().get(pk=ustawienia().pk)
	if u.klucz_awaryjny:
		raise sz.BladSzyfrowania("Szyfrowanie jest już włączone.")
	nieczytelne = [d.pk for d in Dane_Dodatkowe.objects.all() if any(isinstance(getattr(d, p), DaneNiedostepne) for p in Dane_Dodatkowe.POLA_SZYFROWANE)]
	if nieczytelne:
		raise sz.BladSzyfrowania(f"Części danych nie da się odczytać obecnym kluczem (rekordy {nieczytelne}); szyfrowanie nie zostało włączone.")
	prywatny_awaryjny, publiczny_awaryjny = sz.nowa_para()
	u.klucz_awaryjny = _b64(publiczny_awaryjny)
	u.szyfrowanie_wlaczono = timezone.now()
	u.save(update_fields=["klucz_awaryjny", "szyfrowanie_wlaczono"])
	for rejs in Rejs.objects.all():
		zaloz_klucz_rejsu(rejs)
	n = 0
	for d in Dane_Dodatkowe.objects.select_related("zgloszenie"):
		d.save()
		n += 1
	return sz.klucz_na_tekst(prywatny_awaryjny), n


def odzyskaj_dostep(tekst_klucza, user):
	"""Kluczem awaryjnym nadaje kontu dostęp do wszystkich rejsów. Zwraca liczbę rejsów."""
	from .konfiguracja import ustawienia
	from .models import DostepDoRejsu, KluczKonta, Rejs

	prywatny = sz.tekst_na_klucz(tekst_klucza)
	if _b64(sz.publiczny_z_prywatnego(prywatny)) != ustawienia().klucz_awaryjny:
		raise sz.BladSzyfrowania("To nie jest klucz awaryjny tej platformy.")
	kk = KluczKonta.objects.filter(uzytkownik=user).first()
	if kk is None:
		raise sz.BladSzyfrowania("Konto nie ma jeszcze klucza: niech się najpierw zaloguje.")
	n = 0
	for rejs in Rejs.objects.filter(klucz__isnull=False):
		d = DostepDoRejsu.objects.filter(rejs=rejs, uzytkownik__isnull=True).first()
		if d is None:
			continue
		klucz = sz.odszyfruj(prywatny, d.klucz, f"rejs:{rejs.pk}:konto:awaryjny")
		DostepDoRejsu.objects.update_or_create(rejs=rejs, uzytkownik=user, defaults={"klucz": _zaszyfruj_klucz_rejsu(klucz, kk.publiczny_bajty, rejs, user)})
		n += 1
	return n
