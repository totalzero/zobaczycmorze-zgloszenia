from django.urls import reverse

from . import konfiguracja


def ustawienia_strony(request):
	u = konfiguracja.ustawienia()
	return {
		"polityka_prywatnosci_url": konfiguracja.polityka_prywatnosci_url(u)
		or reverse("polityka_prywatnosci"),
		# przyciski PayU tylko wtedy, gdy są klucze (inaczej płatność i tak by nie zadziałała)
		"payu_wlaczone": konfiguracja.payu_wlaczone(u),
		"fundacja": u,
	}
