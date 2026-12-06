"""Maile: szablony z panelu, zapis każdego maila (rejs.models.Mail) i wysyłka.

Każdy mail najpierw trafia do tabeli Mail (historia korespondencji, podgląd
w panelu), potem jest wysyłany:
- pojedyncze maile (potwierdzenia, statusy, wpłaty) od razu po zatwierdzeniu
  transakcji, a nieudane ponawia zadanie cron (manage.py wyslij_maile);
- maile do wielu osób (ogłoszenia, ponaglenia, wiadomości) czekają w kolejce
  i wysyła je zadanie cron, żeby panel nie czekał na serwer poczty.

Błąd poczty nigdy nie przerywa zapisu danych (W2).
"""
import logging
from datetime import timedelta

from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template import Context, Template, TemplateSyntaxError
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format, number_format
from django.utils.html import escape, urlize
from django.utils.safestring import mark_safe

from . import konfiguracja
from .dziennik import nazwa_konta

logger = logging.getLogger(__name__)

OPIS_ZMIENNYCH = [
	("imie", "imię uczestnika"),
	("nazwisko", "nazwisko uczestnika"),
	("email", "adres e-mail uczestnika"),
	("id_zgloszenia", "numer zgłoszenia (do tytułu przelewu)"),
	("link", "link do strony zgłoszenia"),
	("status", "status zgłoszenia"),
	("stanowisko", "stanowisko na rejsie"),
	("rejs", "nazwa rejsu"),
	("rejs_od", "data rozpoczęcia rejsu"),
	("rejs_do", "data zakończenia rejsu"),
	("port_start", "port początkowy"),
	("port_koniec", "port końcowy"),
	("cena", "cena rejsu"),
	("zaliczka", "kwota zaliczki"),
	("reszta_do_zaplaty", "cena minus zaliczka"),
	("suma_wplat", "suma wpłat uczestnika (po zwrotach)"),
	("do_zaplaty", "ile zostało do zapłaty"),
	("brakujaca_zaliczka", "ile brakuje do zaliczki"),
	("brakujace_dane", "czego brakuje do Crew List (ponaglenie o dane)"),
	("kwota", "kwota wpłaty lub zwrotu (maile o wpłacie)"),
	("wachta", "nazwa wachty (mail o wachcie)"),
	("tytul_ogloszenia", "tytuł ogłoszenia"),
	("tresc_ogloszenia", "treść ogłoszenia"),
	("nazwa_fundacji", "z Ustawień"),
	("adres_fundacji", "z Ustawień"),
	("email_fundacji", "z Ustawień"),
	("kontakt_telefoniczny", "z Ustawień"),
	("numer_konta", "z Ustawień"),
	("nazwa_banku", "z Ustawień"),
	("strona_www", "z Ustawień"),
	("termin_zaliczki_dni", "z Ustawień"),
	("termin_doplaty_dni", "z Ustawień"),
]


def kwota(k):
	return number_format(k, 2) if k is not None else ""


def data(d):
	return date_format(d, "j E Y") if d else ""


def link_zgloszenia(zgl):
	return konfiguracja.site_url() + reverse("zgloszenie_details", kwargs={"token": zgl.token})


def zmienne_fundacji(u=None):
	u = u or konfiguracja.ustawienia()
	return {
		"nazwa_fundacji": u.nazwa_fundacji,
		"adres_fundacji": u.adres_fundacji,
		"email_fundacji": u.email_fundacji,
		"kontakt_telefoniczny": u.kontakt_telefoniczny,
		"numer_konta": u.numer_konta,
		"nazwa_banku": u.nazwa_banku,
		"strona_www": u.strona_www,
		"termin_zaliczki_dni": str(u.termin_zaliczki_dni),
		"termin_doplaty_dni": str(u.termin_doplaty_dni),
	}


def zmienne_rejsu(rejs):
	return {
		"rejs": rejs.nazwa,
		"rejs_od": data(rejs.od),
		"rejs_do": data(rejs.do),
		"port_start": rejs.start,
		"port_koniec": rejs.koniec,
		"cena": kwota(rejs.cena),
		"zaliczka": kwota(rejs.zaliczka),
		"reszta_do_zaplaty": kwota(rejs.reszta_do_zaplaty),
	}


def zmienne_zgloszenia(zgl, u=None):
	z = zmienne_fundacji(u)
	z.update(zmienne_rejsu(zgl.rejs))
	suma = zgl.suma_wplat
	cena = zgl.rejs.cena
	z.update({
		"imie": zgl.imie,
		"nazwisko": zgl.nazwisko,
		"email": zgl.email,
		"id_zgloszenia": str(zgl.pk),
		"link": link_zgloszenia(zgl),
		"status": zgl.get_status_display(),
		"stanowisko": zgl.nazwa_stanowiska,
		"suma_wplat": kwota(suma),
		"do_zaplaty": kwota(max(cena - suma, 0)),
		"brakujaca_zaliczka": kwota(max(zgl.rejs.zaliczka - suma, 0)),
	})
	if hasattr(zgl, "brakujace_dane_crew_list"):
		z["brakujace_dane"] = ", ".join(zgl.brakujace_dane_crew_list()) or "brak"
	return z


def sprawdz_szablon(tekst):
	"""Rzuca TemplateSyntaxError, jeśli tekst szablonu jest błędny."""
	Template(tekst)


def renderuj(tekst, zmienne):
	return Template(tekst).render(Context(zmienne, autoescape=False))


def tekst_na_html(tekst):
	"""Treść tekstowa jako prosty HTML: akapity, łamania wierszy, klikalne linki."""
	akapity = [a for a in tekst.replace("\r\n", "\n").split("\n\n") if a.strip()]
	czesci = []
	for a in akapity:
		html = urlize(a.strip(), nofollow=True, autoescape=True).replace("\n", "<br>\n")
		czesci.append(f"<p>{html}</p>")
	return mark_safe("\n".join(czesci))


def html_maila(temat, tekst):
	return (
		'<!DOCTYPE html>\n<html lang="pl">\n<head>\n<meta charset="utf-8">\n'
		'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
		f"<title>{escape(temat)}</title>\n</head>\n<body>\n{tekst_na_html(tekst)}\n</body>\n</html>\n"
	)


def przygotuj(kod=None, zmienne=None, temat=None, tresc=None):
	"""(temat, treść tekstowa ze stopką) z szablonu z panelu albo z podanego tekstu."""
	from .models import SzablonMaila
	from .szablony_domyslne import DOMYSLNE

	u = konfiguracja.ustawienia()
	zmienne = {**zmienne_fundacji(u), **(zmienne or {})}
	if temat is None or tresc is None:
		szablon = SzablonMaila.objects.filter(kod=kod).first()
		temat_s, tresc_s = DOMYSLNE[kod]
		# puste pole w panelu: treść domyślna z pliku
		if szablon is not None and (szablon.temat or "").strip():
			temat_s = szablon.temat
		if szablon is not None and (szablon.tresc or "").strip():
			tresc_s = szablon.tresc
		temat = temat if temat is not None else temat_s
		tresc = tresc if tresc is not None else tresc_s
	temat_gotowy = " ".join(renderuj(temat, zmienne).split())
	tekst = renderuj(tresc, zmienne).strip()
	stopka = renderuj(u.stopka_maila or "", zmienne).strip()
	if stopka:
		tekst = f"{tekst}\n\n{stopka}"
	return temat_gotowy, tekst + "\n"


def utworz(adresat, kod=None, zmienne=None, temat=None, tresc=None, zgloszenie=None, rejs=None, zlecil=None):
	"""Zapisuje mail w kolejce (bez wysyłania) i go zwraca."""
	from .models import Mail

	temat_gotowy, tekst = przygotuj(kod, zmienne, temat, tresc)
	if rejs is None and zgloszenie is not None:
		rejs = zgloszenie.rejs
	return Mail.objects.create(
		adresat=adresat,
		temat=temat_gotowy[:300],
		tresc_txt=tekst,
		tresc_html=html_maila(temat_gotowy, tekst),
		rodzaj=kod or "wiadomosc",
		zgloszenie=zgloszenie,
		rejs=rejs,
		zlecil=(zlecil or nazwa_konta())[:150],
	)


def wyslij_mail(mail, polaczenie=None):
	"""Próba wysłania jednego maila z tabeli. Zwraca True przy sukcesie."""
	from .models import Mail, Zgloszenie

	u = konfiguracja.ustawienia()
	teraz = timezone.now()
	try:
		polaczenie = polaczenie or konfiguracja.polaczenie_smtp(u)
		email = EmailMultiAlternatives(
			subject=mail.temat,
			body=mail.tresc_txt,
			from_email=konfiguracja.nadawca(u),
			to=[mail.adresat],
			reply_to=konfiguracja.odpowiedz_do(u) or None,
			connection=polaczenie,
		)
		if mail.tresc_html:
			email.attach_alternative(mail.tresc_html, "text/html")
		email.send(fail_silently=False)
	except Exception as e:
		domena = mail.adresat.rsplit("@", 1)[-1] if mail.adresat else "?"
		logger.exception("Błąd wysyłania maila %s (%r) do adresu w domenie %s", mail.pk, mail.rodzaj, domena)
		Mail.objects.filter(pk=mail.pk).update(
			status=Mail.BLAD, proby=mail.proby + 1, ostatni_blad=f"{type(e).__name__}: {e}"[:2000], ostatnia_proba=teraz,
		)
		mail.status, mail.proby = Mail.BLAD, mail.proby + 1
		ok = False
	else:
		Mail.objects.filter(pk=mail.pk).update(
			status=Mail.WYSLANY, proby=mail.proby + 1, wyslano=teraz, ostatni_blad="", ostatnia_proba=teraz,
		)
		mail.status, mail.proby, mail.wyslano = Mail.WYSLANY, mail.proby + 1, teraz
		logger.info("Wysłano mail %s (%s)", mail.pk, mail.rodzaj)
		ok = True
	if mail.rodzaj in ("zgloszenie_utworzone", "lista_rezerwowa") and mail.zgloszenie_id:
		pola = {"mail_potwierdzenia_proba": teraz}
		if ok:
			pola["mail_potwierdzenia_wyslany"] = True
		Zgloszenie.objects.filter(pk=mail.zgloszenie_id).update(**pola)
	return ok


def po_zapisie(funkcja):
	"""Uruchamia funkcję po commit (w testach na TestCase od razu)."""
	from django.conf import settings

	if getattr(settings, "MAILE_BEZ_ON_COMMIT", False):
		funkcja()
	else:
		transaction.on_commit(funkcja)


def wyslij_do_zgloszenia(kod, zgl, dodatkowe=None, natychmiast=True, temat=None, tresc=None):
	"""Mail do uczestnika z szablonu `kod`. Natychmiast: wysyłka po commit,
	inaczej kolejka. Zwraca zapisany Mail."""
	zmienne = zmienne_zgloszenia(zgl)
	zmienne.update(dodatkowe or {})
	mail = utworz(zgl.email, kod, zmienne, temat=temat, tresc=tresc, zgloszenie=zgl)
	if natychmiast:
		po_zapisie(lambda: wyslij_mail(mail))
	return mail


def do_ponowienia():
	"""Maile czekające w kolejce i nieudane, które czas ponowić."""
	from django.db.models import Q

	from .models import Mail

	teraz = timezone.now()
	qs = Mail.objects.filter(status=Mail.OCZEKUJE)
	bledne = Mail.objects.filter(status=Mail.BLAD, proby__lt=Mail.MAKS_PROB)
	# kolejne próby coraz rzadziej: po 5, 10, 20, 40 minutach
	warunek = Q()
	for n in range(1, Mail.MAKS_PROB):
		warunek |= Q(proby=n, ostatnia_proba__lte=teraz - timedelta(minutes=5 * 2 ** (n - 1)))
	return (qs | bledne.filter(warunek)).order_by("utworzono")


def wyslij_kolejke(limit=None):
	"""Wysyła maile z kolejki (cron). Zwraca (wysłane, nieudane)."""
	u = konfiguracja.ustawienia()
	limit = limit or u.limit_maili_na_przebieg
	wyslane = nieudane = 0
	maile = list(do_ponowienia()[:limit])
	if not maile:
		return 0, 0
	try:
		polaczenie = konfiguracja.polaczenie_smtp(u)
		polaczenie.open()
	except Exception:
		logger.exception("Nie udało się połączyć z serwerem poczty")
		polaczenie = None
	try:
		for mail in maile:
			if wyslij_mail(mail, polaczenie):
				wyslane += 1
			else:
				nieudane += 1
	finally:
		if polaczenie is not None:
			try:
				polaczenie.close()
			except Exception:
				pass
	return wyslane, nieudane


def podglad_szablonu(temat, tresc):
	"""Podgląd z przykładowymi danymi (panel). Zwraca (temat, tekst) albo rzuca TemplateSyntaxError."""
	przyklad = {
		"imie": "Anna", "nazwisko": "Przykładowa", "email": "anna@example.com", "id_zgloszenia": "123",
		"link": konfiguracja.site_url() + "/zgloszenie/…/", "status": "Zakwalifikowany", "stanowisko": "załogant",
		"rejs": "Rejs przykładowy", "rejs_od": "1 lipca 2027", "rejs_do": "14 lipca 2027",
		"port_start": "Gdynia", "port_koniec": "Sztokholm", "cena": "1 500,00", "zaliczka": "500,00",
		"reszta_do_zaplaty": "1 000,00", "suma_wplat": "500,00", "do_zaplaty": "1 000,00",
		"brakujaca_zaliczka": "0,00", "brakujace_dane": "PESEL, numer dokumentu", "kwota": "500,00",
		"wachta": "Wachta 1", "tytul_ogloszenia": "Zbiórka", "tresc_ogloszenia": "Spotykamy się o 10:00 w porcie.",
	}
	return przygotuj(zmienne=przyklad, temat=temat, tresc=tresc)


__all__ = [
	"TemplateSyntaxError", "OPIS_ZMIENNYCH", "przygotuj", "utworz", "wyslij_mail", "wyslij_do_zgloszenia",
	"wyslij_kolejke", "zmienne_zgloszenia", "link_zgloszenia", "tekst_na_html", "podglad_szablonu",
]
