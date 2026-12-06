"""Role kont w panelu, zakres widocznych rejsów i dostęp do danych wrażliwych.

Role to grupy Django, zakładane i uzgadniane po każdej migracji (ustaw_role):
- Administrator: wszystko, ustawienia, konta, dziennik, maile, archiwum;
- Koordynator: rejsy, zgłoszenia, statusy, wachty, ogłoszenia, szablony maili;
- Księgowy: wpłaty i płatności PayU, bez danych wrażliwych i o zdrowiu;
- Operator: podgląd wszystkich rejsów, uczestników, wacht i wpłat, bez
  edycji i bez danych wrażliwych;
- Kapitan: tylko swoje rejsy (pole „kapitan” przy rejsie), w nich pełny
  dostęp, także po zakończeniu rejsu: zakłada rejsy (zostaje ich kapitanem),
  zmienia i usuwa je, zmienia i usuwa zgłoszenia, wachty i ogłoszenia, wpisuje
  i poprawia wpłaty, zmienia dane wrażliwe swojej załogi; poprawia szablony
  maili i stanowiska;
- Podgląd archiwum: podgląd zakończonych rejsów.
Dane wrażliwe (PESEL, dokumenty) widzi tylko kapitan swojego rejsu i
superużytkownik (główny administrator).
"""
from django.utils import timezone

ADMINISTRATOR = "Administrator"
KOORDYNATOR = "Koordynator"
KSIEGOWY = "Księgowy"
KAPITAN = "Kapitan"
OPERATOR = "Operator"
PODGLAD_ARCHIWUM = "Podgląd archiwum"
ROLE = (ADMINISTRATOR, KOORDYNATOR, KSIEGOWY, OPERATOR, KAPITAN, PODGLAD_ARCHIWUM)

_V, _A, _C, _D = "view", "add", "change", "delete"
UPRAWNIENIA_ROL = {
	ADMINISTRATOR: {
		"rejs": (_V, _A, _C, _D), "rejsarchiwalny": (_V, _C), "zgloszenie": (_V, _A, _C, _D), "wachta": (_V, _A, _C, _D),
		"ogloszenie": (_V, _A, _C, _D), "wplata": (_V, _A, _C), "platnoscpayu": (_V,), "dane_dodatkowe": (_V,),
		"stanowisko": (_V, _A, _C, _D), "szablonmaila": (_V, _C), "ustawienia": (_V, _C), "mail": (_V,), "zdarzenie": (_V,),
		"auth.user": (_V, _A, _C), "auth.group": (_V,),
	},
	KOORDYNATOR: {
		"rejs": (_V, _A, _C), "rejsarchiwalny": (_V,), "zgloszenie": (_V, _A, _C), "wachta": (_V, _A, _C, _D),
		"ogloszenie": (_V, _A, _C, _D), "wplata": (_V,), "platnoscpayu": (_V,), "stanowisko": (_V, _A, _C),
		"szablonmaila": (_V, _C),
	},
	KSIEGOWY: {"rejs": (_V,), "rejsarchiwalny": (_V,), "zgloszenie": (_V,), "wplata": (_V, _A, _C), "platnoscpayu": (_V,)},
	OPERATOR: {
		"rejs": (_V,), "rejsarchiwalny": (_V,), "zgloszenie": (_V,), "wachta": (_V,), "wplata": (_V,), "platnoscpayu": (_V,),
	},
	KAPITAN: {
		"rejs": (_V, _A, _C, _D), "rejsarchiwalny": (_V, _C), "zgloszenie": (_V, _A, _C, _D), "wachta": (_V, _A, _C, _D),
		"ogloszenie": (_V, _A, _C, _D), "dane_dodatkowe": (_V, _C), "wplata": (_V, _A, _C), "platnoscpayu": (_V,),
		"stanowisko": (_V, _A, _C), "szablonmaila": (_V, _C),
	},
	PODGLAD_ARCHIWUM: {"rejsarchiwalny": (_V,), "zgloszenie": (_V,), "wachta": (_V,), "ogloszenie": (_V,)},
}


def ustaw_role(**kwargs):
	"""Zakłada grupy ról i ustawia im uprawnienia (po migracji, idempotentnie)."""
	from django.apps import apps
	from django.contrib.auth.management import create_permissions
	from django.contrib.auth.models import Group, Permission

	from .dziennik import wylaczony

	with wylaczony():
		_ustaw_role(apps, create_permissions, Group, Permission)


def _ustaw_role(apps, create_permissions, Group, Permission):
	# uprawnienia nowych modeli mogą jeszcze nie istnieć (kolejność sygnałów)
	for app in ("rejs", "auth"):
		create_permissions(apps.get_app_config(app), verbosity=0)
	for rola, modele in UPRAWNIENIA_ROL.items():
		grupa, _ = Group.objects.get_or_create(name=rola)
		perms = []
		for model, akcje in modele.items():
			app, _, nazwa = model.rpartition(".")
			app = app or "rejs"
			for a in akcje:
				p = Permission.objects.filter(content_type__app_label=app, codename=f"{a}_{nazwa}").first()
				if p:
					perms.append(p)
		grupa.permissions.set(perms)


def role(user):
	if not getattr(user, "is_authenticated", False) or not user.is_active:
		return set()
	if not hasattr(user, "_role_zm"):
		user._role_zm = set(user.groups.values_list("name", flat=True))
	return user._role_zm


def ma_role(user, *nazwy):
	if not getattr(user, "is_authenticated", False) or not user.is_active:
		return False
	return user.is_superuser or bool(role(user) & set(nazwy))


def jest_administratorem(user):
	return ma_role(user, ADMINISTRATOR)


def widzi_wszystkie_rejsy(user):
	# konto bez żadnej roli (uprawnienia nadane ręcznie) widzi wszystkie rejsy
	return ma_role(user, ADMINISTRATOR, KOORDYNATOR, KSIEGOWY, OPERATOR) or not (role(user) & set(ROLE))


def tylko_ksiegowy(user):
	"""Księgowy bez innych ról: widzi tylko dane potrzebne do rozliczeń."""
	return not user.is_superuser and KSIEGOWY in role(user) and not (role(user) & {ADMINISTRATOR, KOORDYNATOR, KAPITAN})


def widoczne_rejsy(user):
	from django.db.models import Q

	from .models import Rejs

	if widzi_wszystkie_rejsy(user):
		return Rejs.objects.all()
	warunek = Q(pk__in=[])
	r = role(user)
	if KAPITAN in r:
		warunek |= Q(kapitanowie=user)
	if PODGLAD_ARCHIWUM in r:
		warunek |= Q(do__lt=timezone.localdate())
	return Rejs.objects.filter(warunek).distinct()


def moze_dane_wrazliwe(user, rejs):
	"""PESEL i dokumenty: superużytkownik albo kapitan tego rejsu."""
	if not getattr(user, "is_authenticated", False) or not user.is_active:
		return False
	if user.is_superuser:
		return True
	if rejs is None or KAPITAN not in role(user):
		return False
	return rejs.kapitanowie.filter(pk=user.pk).exists()


def moze_edytowac_archiwum(user, rejs=None):
	"""Administrator wszystkie zakończone rejsy, kapitan swoje."""
	if jest_administratorem(user):
		return True
	if rejs is None or KAPITAN not in role(user):
		return False
	return rejs.kapitanowie.filter(pk=user.pk).exists()
