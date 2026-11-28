"""Role kont w panelu i dostęp do danych wrażliwych.

Role to grupy Django zakładane migracją (rejs/migrations/*_role.py):
Administrator, Koordynator, Księgowy, Kapitan, Podgląd archiwum.
Superużytkownik (główny administrator) ma dostęp do wszystkiego.
"""

ADMINISTRATOR = "Administrator"
KOORDYNATOR = "Koordynator"
KSIEGOWY = "Księgowy"
KAPITAN = "Kapitan"
PODGLAD_ARCHIWUM = "Podgląd archiwum"
ROLE = (ADMINISTRATOR, KOORDYNATOR, KSIEGOWY, KAPITAN, PODGLAD_ARCHIWUM)


def ma_role(user, *nazwy):
	if not getattr(user, "is_authenticated", False) or not user.is_active:
		return False
	if user.is_superuser:
		return True
	return user.groups.filter(name__in=nazwy).exists()


def jest_administratorem(user):
	return ma_role(user, ADMINISTRATOR)
