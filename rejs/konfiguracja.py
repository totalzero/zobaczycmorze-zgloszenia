"""Konfiguracja platformy: ustawienia z panelu, a gdy pole puste, z .env.

Kod aplikacji pyta tutaj (a nie bezpośrednio settings) o pocztę, PayU,
adres strony, politykę prywatności i okresy retencji.
"""
from django.conf import settings
from django.core.mail import get_connection
from django.db.utils import DatabaseError


def ustawienia():
	from .models import Ustawienia

	try:
		return Ustawienia.biezace()
	except DatabaseError:
		# tabela jeszcze nie istnieje (przed migracją)
		return Ustawienia()


def _lista(tekst):
	return [a.strip() for a in (tekst or "").split(",") if a.strip()]


def site_url(u=None):
	u = u or ustawienia()
	return (u.site_url or settings.SITE_URL).rstrip("/")


def polityka_prywatnosci_url(u=None):
	u = u or ustawienia()
	return u.polityka_prywatnosci_url or settings.POLITYKA_PRYWATNOSCI_URL


def retencja_danych_dodatkowych_dni(u=None):
	u = u or ustawienia()
	return u.retencja_danych_dodatkowych_dni or settings.RETENCJA_DANYCH_DODATKOWYCH_DNI


def retencja_zgloszen_dni(u=None):
	u = u or ustawienia()
	return u.retencja_zgloszen_dni or settings.RETENCJA_ZGLOSZEN_DNI


def wartosci_z_env():
	"""Wartości z .env (settings) dla pól Ustawień, bez sekretów.

	Panel wpisuje je w puste pola formularza, żeby było widać, co działa.
	"""
	szyfrowanie = "ssl" if getattr(settings, "EMAIL_USE_SSL", False) else ("tls" if settings.EMAIL_USE_TLS else "brak")
	p = settings.PAYU
	return {
		"email_backend": settings.EMAIL_BACKEND,
		"smtp_host": settings.EMAIL_HOST,
		"smtp_port": settings.EMAIL_PORT,
		"smtp_uzytkownik": settings.EMAIL_HOST_USER,
		"smtp_szyfrowanie": szyfrowanie,
		"nadawca": settings.DEFAULT_FROM_EMAIL,
		"odpowiedz_do": ", ".join(getattr(settings, "EMAIL_REPLY_TO", None) or []),
		"adresy_bledow": ", ".join(a for _, a in settings.ADMINS),
		"payu_env": p.get("ENV") or "sandbox",
		"payu_pos_id": p.get("POS_ID") or "",
		"payu_client_id": p.get("CLIENT_ID") or "",
		"site_url": settings.SITE_URL,
		"polityka_prywatnosci_url": settings.POLITYKA_PRYWATNOSCI_URL,
		"retencja_danych_dodatkowych_dni": settings.RETENCJA_DANYCH_DODATKOWYCH_DNI,
		"retencja_zgloszen_dni": settings.RETENCJA_ZGLOSZEN_DNI,
	}


def sekrety_z_env():
	"""Które sekrety są ustawione w .env (bez ich wartości)."""
	return {
		"smtp_haslo": bool(settings.EMAIL_HOST_PASSWORD),
		"payu_client_secret": bool(settings.PAYU.get("CLIENT_SECRET")),
		"payu_drugi_klucz": bool(settings.PAYU.get("WEBHOOK_SECRET")),
	}


# ---------- poczta ----------

def nadawca(u=None):
	u = u or ustawienia()
	return u.nadawca or settings.DEFAULT_FROM_EMAIL


def odpowiedz_do(u=None):
	u = u or ustawienia()
	return _lista(u.odpowiedz_do) or list(getattr(settings, "EMAIL_REPLY_TO", None) or [])


def adresy_bledow(u=None):
	u = u or ustawienia()
	return _lista(u.adresy_bledow) or [a for _, a in settings.ADMINS]


def polaczenie_smtp(u=None):
	"""Połączenie do wysyłki maili według ustawień z panelu (puste pola: .env)."""
	u = u or ustawienia()
	backend = u.email_backend or settings.EMAIL_BACKEND
	opcje = {}
	if backend.endswith("smtp.EmailBackend"):
		opcje = {
			"host": u.smtp_host or settings.EMAIL_HOST,
			"port": u.smtp_port or settings.EMAIL_PORT,
			"username": u.smtp_uzytkownik or settings.EMAIL_HOST_USER,
			"password": u.smtp_haslo or settings.EMAIL_HOST_PASSWORD,
			"timeout": settings.EMAIL_TIMEOUT,
		}
		if u.smtp_szyfrowanie == "ssl":
			opcje.update(use_ssl=True, use_tls=False)
		elif u.smtp_szyfrowanie == "tls":
			opcje.update(use_tls=True, use_ssl=False)
		elif u.smtp_szyfrowanie == "brak":
			opcje.update(use_tls=False, use_ssl=False)
	return get_connection(backend, fail_silently=False, **opcje)


# ---------- PayU ----------

def payu(u=None):
	"""Słownik jak settings.PAYU, z wartościami z panelu tam, gdzie są wpisane."""
	u = u or ustawienia()
	z_env = settings.PAYU
	return {
		"ENV": u.payu_env or z_env.get("ENV") or "sandbox",
		"CLIENT_ID": u.payu_client_id or z_env.get("CLIENT_ID"),
		"CLIENT_SECRET": u.payu_client_secret or z_env.get("CLIENT_SECRET"),
		"POS_ID": u.payu_pos_id or z_env.get("POS_ID"),
		"WEBHOOK_SECRET": u.payu_drugi_klucz or z_env.get("WEBHOOK_SECRET"),
	}


def payu_wlaczone(u=None):
	p = payu(u)
	return all((p.get(k) or "").strip() for k in ("CLIENT_ID", "CLIENT_SECRET", "POS_ID", "WEBHOOK_SECRET"))


# ---------- raporty o błędach ----------

from django.utils.log import AdminEmailHandler  # noqa: E402


class MailBledowHandler(AdminEmailHandler):
	"""Raport o błędzie 500 na adresy z Ustawień (puste: ADMINS z .env),
	przez pocztę skonfigurowaną w panelu."""

	def send_mail(self, subject, message, *args, **kwargs):
		from django.core.mail import EmailMultiAlternatives

		try:
			u = ustawienia()
			adresy = adresy_bledow(u)
			if not adresy:
				return
			m = EmailMultiAlternatives(
				subject=f"[Zgłoszenia] {subject}"[:250], body=message, from_email=nadawca(u), to=adresy,
				connection=polaczenie_smtp(u),
			)
			if kwargs.get("html_message"):
				m.attach_alternative(kwargs["html_message"], "text/html")
			m.send(fail_silently=True)
		except Exception:
			pass
