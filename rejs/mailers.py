import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


def send_simple_mail(subject, to_mail, template_base, context):
	"""Wysyła maila w formacie HTML z wersją tekstową.

	Wymaga template_base.html i/lub template_base.txt. Błąd wysyłki jest
	logowany i nie jest rzucany dalej (W2): zapis danych nie może zależeć od
	działania serwera poczty. Zwraca True, gdy mail został wysłany.
	"""
	txt_content = None
	html_content = None

	try:
		txt_content = render_to_string(template_base + ".txt", context)
	except Exception:
		logger.exception("Błąd szablonu %s.txt", template_base)

	try:
		html_content = render_to_string(template_base + ".html", context)
	except Exception:
		logger.exception("Błąd szablonu %s.html", template_base)

	if not txt_content and not html_content:
		logger.error(
			"Brak szablonów email dla %s - email nie zostanie wysłany", template_base
		)
		return False

	email = EmailMultiAlternatives(
		subject=subject,
		body=txt_content or "",
		from_email=settings.DEFAULT_FROM_EMAIL,
		to=[to_mail],
		reply_to=getattr(settings, "EMAIL_REPLY_TO", None) or None,
	)
	if html_content:
		email.attach_alternative(html_content, "text/html")

	try:
		email.send(fail_silently=False)
	except Exception:
		# adresu nie logujemy w całości (dane osobowe), wystarczy domena
		domena = to_mail.rsplit("@", 1)[-1] if to_mail else "?"
		logger.exception("Błąd wysyłania maila %r do adresu w domenie %s", template_base, domena)
		return False
	logger.info("Wysłano mail %s", template_base)
	return True
