import logging

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.timezone import localdate

from .forms import Dane_DodatkoweForm, ZgloszenieForm
from .models import Rejs, Zgloszenie
from .dziennik import zapisz
from .signals import kontekst_potwierdzenia

logger = logging.getLogger(__name__)

# Pole-pułapka na boty (W8). Ukryte przed użytkownikami i czytnikami ekranu,
# wypełniają je tylko automaty.
POLE_PULAPKA = "strona_www"

# Klucz w sesji: tuż po wysłaniu formularza fokus idzie na komunikat o
# niewysłanym mailu (raz, nie przy każdym wejściu na stronę).
SESJA_FOKUS_MAIL = "fokus_mail_niewyslany"


def index(request):
	dzis = localdate()
	rejsy = [r for r in Rejs.objects.filter(aktywna_rekrutacja=True, od__gte=dzis).order_by("od") if r.zapisy_otwarte]
	return render(request, "rejs/index.html", {"rejsy": rejsy})


def zgloszenie_utworz(request, rejs_id):
	rejs = get_object_or_404(Rejs, id=rejs_id)
	if not rejs.zapisy_otwarte:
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
					# blokada rejsu: dwa równoczesne zgłoszenia nie przekroczą limitu
					rejs = Rejs.objects.select_for_update().get(pk=rejs.pk)
					if rejs.limit_miejsc is not None and rejs.zajete_miejsca() >= rejs.limit_miejsc:
						zgl.status = Zgloszenie.STATUS_REZERWOWA
					zgl.save()
			except IntegrityError:
				# równoczesne wysłanie dwóch identycznych zgłoszeń (D10)
				form.add_error(None, "Na ten rejs istnieje już zgłoszenie dla tej osoby.")
			else:
				# Wynik wysyłki czytamy z bazy: mail idzie po commit, a stan
				# zapisuje signals.wyslij_potwierdzenie_zgloszenia (W2).
				zgl.refresh_from_db(fields=["mail_potwierdzenia_wyslany"])
				if zgl.mail_potwierdzenia_wyslany:
					messages.success(
						request,
						"Dziękujemy, zgłoszenie zostało zapisane. Potwierdzenie z linkiem do tej strony wysłaliśmy mailem.",
					)
				else:
					# bez osobnego komunikatu: strona zgłoszenia pokazuje ramkę
					# o niewysłanym mailu i przenosi na nią fokus
					request.session[SESJA_FOKUS_MAIL] = str(zgl.token)
				return redirect("zgloszenie_details", token=zgl.token)
	else:
		form = ZgloszenieForm(initial={"rejs": rejs})

	return render(request, "rejs/zgloszenie_form.html", {
		"form": form, "rejs": rejs, "pole_pulapka": POLE_PULAPKA,
	})


def dane_dodatkowe_form(request, token):
	zgloszenie = get_object_or_404(Zgloszenie, token=token)
	if zgloszenie.rejs.archiwalny:
		messages.info(request, "Rejs się zakończył, danych nie trzeba już uzupełniać.")
		return redirect(zgloszenie.get_absolute_url())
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
	po_rejsie = zgloszenie.rejs.archiwalny
	brak_danych = (
		zgloszenie.status == Zgloszenie.STATUS_ZAKWALIFIKOWANY
		and not po_rejsie
		and zgloszenie.brakujace_dane_crew_list()
	)
	kontekst = {
		"zgloszenie": zgloszenie,
		"brak_danych_dodatkowych": brak_danych,
		"braki_crew_list": zgloszenie.brakujace_dane_crew_list() if brak_danych else [],
		"po_rejsie": po_rejsie,
		"mozna_zrezygnowac": mozna_zrezygnowac(zgloszenie),
	}
	fokus_mail = request.session.pop(SESJA_FOKUS_MAIL, None) == str(token)
	if not zgloszenie.mail_potwierdzenia_wyslany and not zgloszenie.zanonimizowano:
		# Mail z potwierdzeniem nie wyszedł: pokazujemy link i treść maila,
		# dopóki ponowna wysyłka (akcja w panelu) się nie uda (W2).
		kontekst["mail_niewyslany"] = kontekst_potwierdzenia(zgloszenie)
		kontekst["fokus_mail"] = fokus_mail
	return render(request, "rejs/zgloszenie_details.html", kontekst)


def polityka_prywatnosci(request):
	return render(request, "rejs/polityka_prywatnosci.html")


def mozna_zrezygnowac(zgl):
	return (
		not zgl.zanonimizowano
		and zgl.status not in Zgloszenie.STATUSY_NIEAKTYWNE
		and zgl.rejs.od >= localdate()
	)


def rezygnacja(request, token):
	"""Uczestnik rezygnuje z rejsu ze swojego linku (z potwierdzeniem)."""
	zgloszenie = get_object_or_404(Zgloszenie, token=token)
	if not mozna_zrezygnowac(zgloszenie):
		messages.info(request, "Tego zgłoszenia nie można już wycofać przez stronę. Napisz do fundacji.")
		return redirect(zgloszenie.get_absolute_url())
	if request.method == "POST" and request.POST.get("potwierdzam") == "tak":
		poprzedni = zgloszenie.get_status_display()
		zgloszenie.status = Zgloszenie.STATUS_REZYGNACJA
		zgloszenie.data_rezygnacji = timezone.now()
		zgloszenie.wachta = None
		with transaction.atomic():
			zgloszenie.save()
		zapisz("uczestnik", f"Uczestnik zrezygnował z rejsu przez stronę zgłoszenia (poprzedni status: {poprzedni})", obiekt=zgloszenie, request=request)
		messages.success(request, "Twoja rezygnacja została zapisana. Potwierdzenie wysłaliśmy mailem.")
		return redirect(zgloszenie.get_absolute_url())
	return render(request, "rejs/rezygnacja.html", {"zgloszenie": zgloszenie})


def przewodnik(request):
	"""Przewodnik po panelu dla pracowników fundacji (tylko po zalogowaniu)."""
	from django.contrib import admin

	from . import uprawnienia

	return render(request, "admin/przewodnik.html", {
		**admin.site.each_context(request),
		"title": "Przewodnik po panelu",
		"role": sorted(uprawnienia.role(request.user) & set(uprawnienia.ROLE)),
		"adres_strony": request.build_absolute_uri(reverse("index")),
		"adres_panelu": request.build_absolute_uri(reverse("admin:index")),
	})
