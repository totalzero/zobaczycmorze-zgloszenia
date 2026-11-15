from django.conf import settings
from django.urls import reverse


def ustawienia_strony(request):
	return {
		"polityka_prywatnosci_url": settings.POLITYKA_PRYWATNOSCI_URL
		or reverse("polityka_prywatnosci"),
	}
