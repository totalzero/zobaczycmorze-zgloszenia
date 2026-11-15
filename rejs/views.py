import logging

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.timezone import localdate

from .forms import Dane_DodatkoweForm, ZgloszenieForm
from .models import Rejs, Zgloszenie

logger = logging.getLogger(__name__)

# Pole-pułapka na boty (W8). Ukryte przed użytkownikami i czytnikami ekranu,
# wypełniają je tylko automaty.
POLE_PULAPKA = "strona_www"

KOMUNIKAT_MAIL = (
	"Zapisaliśmy dane, ale nie udało się wysłać maila z potwierdzeniem. "
	"Zachowaj adres tej strony (dodaj ją do zakładek), bo to Twój link do zgłoszenia. "
	"Prosimy też o kontakt z fundacją: fundacja@zobaczycmorze.pl."
)


def index(request):
	dzis = localdate()
	rejsy = Rejs.objects.filter(
		aktywna_rekrutacja=True,
		od__gte=dzis,
	).order_by("od")
	return render(request, "rejs/index.html", {"rejsy": rejsy})


def zgloszenie_utworz(request, rejs_id):
	rejs = get_object_or_404(Rejs, id=rejs_id)
	if not rejs.aktywna_rekrutacja or rejs.od < localdate():
		return redirect("index")
	if request.method == "POST":
		form = ZgloszenieForm(request.POST, initial={"rejs": rejs})
		if request.POST.get(POLE_PULAPKA):
			logger.warning("Odrzucono zgłoszenie z wypełnionym polem-pułapką")
			form.add_error(None, "Nie udało się wysłać formularza. Spróbuj ponownie.")
		elif form.is_valid():
			zgl = form.save(commit=False)
			zgl.rejs = rejs
			zgl.data_zgod = timezone.now()
			try:
				with transaction.atomic():
					zgl.save()
			except IntegrityError:
				# równoczesne wysłanie dwóch identycznych zgłoszeń (D10)
				form.add_error(None, "Na ten rejs istnieje już zgłoszenie dla tej osoby.")
			else:
				if getattr(zgl, "_mail_wyslany", True) is False:
					messages.warning(request, KOMUNIKAT_MAIL)
				else:
					messages.success(
						request,
						"Dziękujemy, zgłoszenie zostało zapisane. Potwierdzenie z linkiem do tej strony wysłaliśmy mailem.",
					)
				return redirect("zgloszenie_details", token=zgl.token)
	else:
		form = ZgloszenieForm(initial={"rejs": rejs})

	return render(request, "rejs/zgloszenie_form.html", {
		"form": form, "rejs": rejs, "pole_pulapka": POLE_PULAPKA,
	})


def dane_dodatkowe_form(request, token):
	zgloszenie = get_object_or_404(Zgloszenie, token=token)
	if zgloszenie.status != Zgloszenie.STATUS_ZAKWALIFIKOWANY:
		# dane do ubezpieczenia zbieramy tylko od zakwalifikowanych (W1)
		messages.info(request, "Dane do ubezpieczenia uzupełnisz po zakwalifikowaniu na rejs.")
		return redirect(zgloszenie.get_absolute_url())
	rejs = zgloszenie.rejs
	instance = getattr(zgloszenie, "dane_dodatkowe", None)
	if request.method == "POST":
		form = Dane_DodatkoweForm(request.POST, instance=instance, zgloszenie=zgloszenie)
		if form.is_valid():
			dane = form.save(commit=False)
			dane.zgloszenie = zgloszenie
			dane.save()
			messages.success(request, "Dane do ubezpieczenia zostały zapisane.")
			return redirect(zgloszenie.get_absolute_url())
	else:
		form = Dane_DodatkoweForm(instance=instance, zgloszenie=zgloszenie)

	return render(request, "rejs/dane_dodatkowe_form.html", {
		"form": form,
		"zgloszenie": zgloszenie,
		"rejs": rejs,
		"edycja": instance is not None,
	})


def zgloszenie_details(request, token):
	zgloszenie = get_object_or_404(Zgloszenie, token=token)
	brak_danych = (
		zgloszenie.status == Zgloszenie.STATUS_ZAKWALIFIKOWANY
		and not hasattr(zgloszenie, "dane_dodatkowe")
	)
	return render(request, "rejs/zgloszenie_details.html", {
		"zgloszenie": zgloszenie,
		"brak_danych_dodatkowych": brak_danych,
	})


def polityka_prywatnosci(request):
	return render(request, "rejs/polityka_prywatnosci.html")
