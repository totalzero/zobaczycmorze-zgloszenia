from django.conf import settings
from django.urls import reverse


def ustawienia_strony(request):
	return {
		"polityka_prywatnosci_url": settings.POLITYKA_PRYWATNOSCI_URL
		or reverse("polityka_prywatnosci"),
		# przyciski PayU tylko wtedy, gdy są klucze (inaczej płatność i tak by nie zadziałała)
		"payu_wlaczone": all(
			(settings.PAYU.get(k) or "").strip() for k in ("CLIENT_ID", "CLIENT_SECRET", "POS_ID", "WEBHOOK_SECRET")
		),
	}
