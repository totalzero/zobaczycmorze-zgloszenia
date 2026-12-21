"""Dziennik zdarzeń: kto, kiedy i co zmienił albo zrobił.

Zapisuje automatycznie każdą zmianę modeli z listy SLEDZONE (z różnicą pól),
logowania do panelu i zmiany grup kont. Pozostałe działania (raporty, dostęp
do danych wrażliwych, działania uczestników, PayU) zapisuje się wprost
funkcją zapisz().

Wartości danych wrażliwych (PESEL, dokumenty, status wzroku, sekrety
ustawień, hasła) nie trafiają do dziennika, tylko informacja, że pole się
zmieniło.
"""
import contextlib
import logging
import threading

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_save
from django.dispatch import receiver

from .utils import adres_ip_klienta

logger = logging.getLogger(__name__)

_stan = threading.local()

UKRYTE = "(ukryte)"

# pola, których wartości się nie zapisuje (model -> pola)
POLA_UKRYTE = {
	"dane_dodatkowe": {"poz1", "poz2", "poz3", "pos4", "pos5", "pos6", "pos7", "kontakt_alarmowy", "kontakt_alarmowy_telefon"},
	"kluczkonta": {"sol", "prywatny"},
	"dostepdorejsu": {"klucz"},
	"zgloszenie": {"wzrok", "token"},
	"ustawienia": {"smtp_haslo", "payu_client_secret", "payu_drugi_klucz"},
	"user": {"password"},
}
# pola pomijane w różnicach (techniczne)
POLA_POMIJANE = {"last_login", "zmieniono", "mail_potwierdzenia_proba", "smtp_haslo_zmienione", "payu_client_secret_zmieniony", "payu_drugi_klucz_zmieniony", "payu_odcisk", "payu_sprawdzono"}


def _sledzone():
	from . import models as m

	modele = [m.Rejs, m.Wachta, m.Zgloszenie, m.Wplata, m.Ogloszenie, m.Dane_Dodatkowe, m.PlatnoscPayU, m.Ustawienia, m.SzablonMaila, get_user_model(), Group]
	for nazwa in ("Stanowisko",):
		if hasattr(m, nazwa):
			modele.append(getattr(m, nazwa))
	return tuple(modele)


# ---------- kto działa ----------

class DziennikMiddleware:
	"""Zapamiętuje bieżące żądanie, żeby sygnały wiedziały, kto zmienia dane."""

	def __init__(self, get_response):
		self.get_response = get_response

	def __call__(self, request):
		_stan.request = request
		try:
			return self.get_response(request)
		finally:
			_stan.request = None


def biezace_zadanie():
	return getattr(_stan, "request", None)


@contextlib.contextmanager
def jako(kto):
	"""Wymusza wykonawcę zdarzeń w bloku, np. jako("PayU") albo jako("system: cron")."""
	poprzedni = getattr(_stan, "kto", None)
	_stan.kto = kto
	try:
		yield
	finally:
		_stan.kto = poprzedni


def wykonawca(request=None):
	"""(etykieta, konto albo None, ip)"""
	request = request or biezace_zadanie()
	wymuszony = getattr(_stan, "kto", None)
	ip = adres_ip_klienta(request) if request is not None else None
	if wymuszony:
		return wymuszony, None, ip
	if request is None:
		return "system", None, None
	user = getattr(request, "user", None)
	if user is not None and user.is_authenticated:
		return user.get_username(), user, ip
	if request.path.startswith("/payu/webhook"):
		return "PayU", None, ip
	return "uczestnik (strona)", None, ip


@contextlib.contextmanager
def wylaczony():
	"""Bez zapisu do dziennika (migracje: tabela może jeszcze nie istnieć)."""
	poprzedni = getattr(_stan, "wylaczony", False)
	_stan.wylaczony = True
	try:
		yield
	finally:
		_stan.wylaczony = poprzedni


def nazwa_konta(request=None):
	return wykonawca(request)[0]


# ---------- zapis ----------

def zapisz(kategoria, opis, obiekt=None, zmiany=None, request=None, rejs=None, zgloszenie=None, kto=None, usuniety=False):
	"""Dopisuje zdarzenie. Błąd zapisu dziennika nie przerywa działania aplikacji."""
	from .models import Rejs, Zdarzenie, Zgloszenie

	if getattr(_stan, "wylaczony", False):
		return
	try:
		etykieta, konto, ip = wykonawca(request)
		if kto:
			etykieta = kto
		if obiekt is not None and not usuniety:
			if rejs is None:
				if isinstance(obiekt, Rejs):
					rejs = obiekt
				elif getattr(obiekt, "rejs_id", None):
					rejs = obiekt.rejs_id
				elif getattr(obiekt, "zgloszenie_id", None):
					rejs = Zgloszenie.objects.filter(pk=obiekt.zgloszenie_id).values_list("rejs_id", flat=True).first()
			if zgloszenie is None:
				if isinstance(obiekt, Zgloszenie):
					zgloszenie = obiekt
				elif getattr(obiekt, "zgloszenie_id", None):
					zgloszenie = obiekt.zgloszenie_id
		if usuniety:
			# przy usuwaniu (także kaskadowym) wpis nie wskazuje kluczem obcym
			# na rekordy, które za chwilę mogą zniknąć; zostaje opis i numer
			zgloszenie = rejs = None
		rejs_id = rejs.pk if isinstance(rejs, Rejs) else rejs
		zgloszenie_id = zgloszenie.pk if isinstance(zgloszenie, Zgloszenie) else zgloszenie
		if rejs_id is not None and not Rejs.objects.filter(pk=rejs_id).exists():
			rejs_id = None
		if zgloszenie_id is not None and not Zgloszenie.objects.filter(pk=zgloszenie_id).exists():
			zgloszenie_id = None
		# savepoint: błąd dziennika nie psuje transakcji, w której trwa zmiana
		with transaction.atomic():
			_utworz(Zdarzenie, kategoria, etykieta, konto, ip, opis, obiekt, zmiany, rejs_id, zgloszenie_id)
	except Exception:
		logger.exception("Nie udało się zapisać zdarzenia w dzienniku: %s", opis)


def _utworz(Zdarzenie, kategoria, etykieta, konto, ip, opis, obiekt, zmiany, rejs_id, zgloszenie_id):
	Zdarzenie.objects.create(
		kategoria=kategoria,
		kto=etykieta[:150],
		uzytkownik=konto if konto is not None and konto.pk else None,
		ip=ip or None,
		opis=opis,
		obiekt_typ=obiekt._meta.verbose_name if obiekt is not None else "",
		obiekt_id=str(obiekt.pk) if obiekt is not None and obiekt.pk is not None else "",
		obiekt_nazwa=str(obiekt)[:300] if obiekt is not None else "",
		zmiany=zmiany or None,
		rejs_id=rejs_id,
		zgloszenie_id=zgloszenie_id,
	)


# ---------- automatyczne śledzenie zmian ----------

def _wartosc(obj, pole):
	if pole.many_to_many or pole.one_to_many:
		return None
	if pole.choices:
		return str(getattr(obj, f"get_{pole.name}_display")())
	if pole.is_relation:
		pk = getattr(obj, pole.attname)
		if pk is None:
			return ""
		try:
			return f"{getattr(obj, pole.name)} (#{pk})"
		except Exception:
			return f"#{pk}"
	w = getattr(obj, pole.attname)
	if w is None:
		return ""
	if isinstance(w, bool):
		return "tak" if w else "nie"
	return str(w)


def _pola(obj):
	return [p for p in obj._meta.concrete_fields if p.name not in POLA_POMIJANE and not p.primary_key]


def _roznica(stary, nowy):
	ukryte = POLA_UKRYTE.get(nowy._meta.model_name, set())
	zmiany = {}
	for p in _pola(nowy):
		if stary is not None and getattr(stary, p.attname) == getattr(nowy, p.attname):
			continue
		nazwa = str(p.verbose_name)
		if p.name in ukryte:
			if stary is None and not getattr(nowy, p.attname):
				continue
			zmiany[nazwa] = [UKRYTE, UKRYTE] if stary is not None else UKRYTE
			continue
		if stary is None:
			w = _wartosc(nowy, p)
			if w:
				zmiany[nazwa] = w
		else:
			zmiany[nazwa] = [_wartosc(stary, p), _wartosc(nowy, p)]
	return zmiany


def _pre_save(sender, instance, raw=False, **kwargs):
	instance._dziennik_stary = None
	if raw or not instance.pk:
		return
	instance._dziennik_stary = sender._default_manager.filter(pk=instance.pk).first()


def _post_save(sender, instance, created, raw=False, update_fields=None, **kwargs):
	if raw:
		return
	stary = getattr(instance, "_dziennik_stary", None)
	instance._dziennik_stary = None
	zmiany = _roznica(None if created else stary, instance)
	if not created and not zmiany:
		return
	typ = instance._meta.verbose_name
	if created:
		zapisz("dodanie", f"Dodano: {typ} „{instance}”", obiekt=instance, zmiany=zmiany)
	else:
		lista = ", ".join(zmiany)
		zapisz("zmiana", f"Zmieniono: {typ} „{instance}” ({lista})", obiekt=instance, zmiany=zmiany)


def _post_delete(sender, instance, **kwargs):
	zapisz("usuniecie", f"Usunięto: {instance._meta.verbose_name} „{instance}”", obiekt=instance, usuniety=True)


def podlacz():
	for model in _sledzone():
		uid = f"dziennik-{model._meta.label_lower}"
		pre_save.connect(_pre_save, sender=model, dispatch_uid=uid + "-pre", weak=False)
		post_save.connect(_post_save, sender=model, dispatch_uid=uid + "-post", weak=False)
		post_delete.connect(_post_delete, sender=model, dispatch_uid=uid + "-del", weak=False)
	m2m_changed.connect(_grupy_konta, sender=get_user_model().groups.through, dispatch_uid="dziennik-grupy", weak=False)


def _grupy_konta(sender, instance, action, pk_set, reverse=False, model=None, **kwargs):
	if action not in ("post_add", "post_remove", "post_clear"):
		return
	if reverse:
		# zmiana z poziomu grupy: instance to grupa
		nazwy = ", ".join(str(u) for u in get_user_model().objects.filter(pk__in=pk_set or []))
		opis = f"Grupa „{instance}”: {'dodano' if action == 'post_add' else 'usunięto'} konta: {nazwy or 'wszystkie'}"
	else:
		nazwy = ", ".join(g.name for g in Group.objects.filter(pk__in=pk_set or []))
		if action == "post_add":
			opis = f"Konto „{instance}”: nadano role {nazwy}"
		elif action == "post_remove":
			opis = f"Konto „{instance}”: odebrano role {nazwy}"
		else:
			opis = f"Konto „{instance}”: odebrano wszystkie role"
	zapisz("zmiana", opis, obiekt=instance)


# ---------- logowanie ----------

@receiver(user_logged_in, dispatch_uid="dziennik-login")
def _zalogowano(sender, request, user, **kwargs):
	zapisz("logowanie", f"Zalogowano do panelu: {user.get_username()}", request=request, kto=user.get_username())


@receiver(user_logged_out, dispatch_uid="dziennik-logout")
def _wylogowano(sender, request, user, **kwargs):
	if user is not None:
		zapisz("logowanie", f"Wylogowano: {user.get_username()}", request=request, kto=user.get_username())


@receiver(user_login_failed, dispatch_uid="dziennik-login-failed")
def _nieudane_logowanie(sender, credentials, request=None, **kwargs):
	nazwa = str(credentials.get("username", ""))[:100]
	zapisz("bezpieczenstwo", f"Nieudane logowanie do panelu na konto „{nazwa}”", request=request, kto=f"nieznany ({nazwa})")


try:
	from axes.signals import user_locked_out

	@receiver(user_locked_out, dispatch_uid="dziennik-axes")
	def _zablokowano(sender, request, username=None, ip_address=None, **kwargs):
		zapisz("bezpieczenstwo", f"Zablokowano logowanie po zbyt wielu próbach: konto „{username}”, adres {ip_address}", request=request, kto=f"nieznany ({username})")
except ImportError:  # pragma: no cover
	pass
