"""Maile wysyłane po zmianach w zgłoszeniach, wpłatach i ogłoszeniach.

Mail jest zapisywany w tabeli Mail w tej samej transakcji co zmiana, a
wysyłany po jej zatwierdzeniu (rejs.poczta), więc błąd poczty nie cofa zapisu
w panelu, a mail nie wychodzi, jeśli zapis się cofnął (W2).
"""
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from . import poczta
from .models import Ogloszenie, Rejs, SzablonMaila, Wplata, Zgloszenie
from .poczta import link_zgloszenia, po_zapisie  # noqa: F401  (używane w testach i widokach)

SZABLON_POTWIERDZENIA = SzablonMaila.ZGLOSZENIE_UTWORZONE


def kontekst_potwierdzenia(zgl):
	"""Treść maila z potwierdzeniem do pokazania na stronie zgłoszenia, gdy
	mail nie wyszedł (ta sama co w mailu, żeby się nie rozjechała)."""
	kod = SzablonMaila.LISTA_REZERWOWA if zgl.status == Zgloszenie.STATUS_REZERWOWA else SZABLON_POTWIERDZENIA
	temat, tekst = poczta.przygotuj(kod, poczta.zmienne_zgloszenia(zgl))
	return {"zgl": zgl, "rejs": zgl.rejs, "link": link_zgloszenia(zgl), "temat": temat, "tresc_html": poczta.tekst_na_html(tekst)}


def wyslij_potwierdzenie_zgloszenia(zgl):
	"""Zapisuje i od razu wysyła mail z potwierdzeniem; wynik trafia do
	zgłoszenia (rejs.poczta.wyslij_mail). Zwraca True przy sukcesie."""
	kod = SzablonMaila.LISTA_REZERWOWA if zgl.status == Zgloszenie.STATUS_REZERWOWA else SZABLON_POTWIERDZENIA
	mail = poczta.wyslij_do_zgloszenia(kod, zgl, natychmiast=False)
	ok = poczta.wyslij_mail(mail)
	zgl.refresh_from_db(fields=["mail_potwierdzenia_wyslany", "mail_potwierdzenia_proba"])
	return ok


@receiver(pre_save, sender=Zgloszenie)
def zgloszenie_pre_save(sender, instance, **kwargs):
	instance._old_status = None
	instance._old_wachta_id = None
	if instance.pk:
		old = Zgloszenie.objects.filter(pk=instance.pk).values("status", "wachta_id").first()
		if old:
			instance._old_status = old["status"]
			instance._old_wachta_id = old["wachta_id"]


MAILE_STATUSU = {
	Zgloszenie.STATUS_ZAKWALIFIKOWANY: SzablonMaila.ZAKWALIFIKOWANY,
	Zgloszenie.STATUS_ODRZUCONE: SzablonMaila.ODRZUCONY,
	Zgloszenie.STATUS_REZERWOWA: SzablonMaila.LISTA_REZERWOWA,
	Zgloszenie.STATUS_REZYGNACJA: SzablonMaila.REZYGNACJA,
}


@receiver(post_save, sender=Zgloszenie)
def zgloszenie_post_save(sender, instance, created, raw=False, **kwargs):
	if raw:
		return
	if created:
		# zgłoszenie ponad limit miejsc: zamiast prośby o zaliczkę informacja o liście rezerwowej
		kod = SzablonMaila.LISTA_REZERWOWA if instance.status == Zgloszenie.STATUS_REZERWOWA else SZABLON_POTWIERDZENIA
		mail = poczta.wyslij_do_zgloszenia(kod, instance, natychmiast=False)
		po_zapisie(lambda: poczta.wyslij_mail(mail))
		return

	old_status = getattr(instance, "_old_status", None)
	if old_status is not None and old_status != instance.status:
		kod = MAILE_STATUSU.get(instance.status)
		if kod:
			poczta.wyslij_do_zgloszenia(kod, instance)

	old_wachta_id = getattr(instance, "_old_wachta_id", None)
	if instance.wachta_id is not None and old_wachta_id != instance.wachta_id:
		# dopisanie do wachty albo przeniesienie do innej (D18)
		poczta.wyslij_do_zgloszenia(SzablonMaila.WACHTA, instance, {"wachta": instance.wachta.nazwa})


@receiver(post_save, sender=Wplata)
def wplata_post_save(sender, instance, created, raw=False, **kwargs):
	if not created or raw:
		return
	zgl = instance.zgloszenie
	dodatkowe = {"kwota": poczta.kwota(instance.kwota)}
	if instance.rodzaj in ["wplata", "payu"]:
		poczta.wyslij_do_zgloszenia(SzablonMaila.WPLATA, zgl, dodatkowe)
	elif instance.rodzaj == "zwrot":
		poczta.wyslij_do_zgloszenia(SzablonMaila.ZWROT, zgl, dodatkowe)


@receiver(post_save, sender=Ogloszenie)
def ogloszenie_post_save(sender, instance, created, raw=False, **kwargs):
	if not created or raw:
		return
	rejs = instance.rejs
	# bez odrzuconych i zanonimizowanych (W9); maile idą przez kolejkę (cron)
	zgloszenia = rejs.zgloszenia.exclude(status=Zgloszenie.STATUS_ODRZUCONE).filter(
		zanonimizowano__isnull=True
	)
	dodatkowe = {"tytul_ogloszenia": instance.tytul, "tresc_ogloszenia": instance.text}
	for z in zgloszenia:
		poczta.wyslij_do_zgloszenia(SzablonMaila.OGLOSZENIE, z, dodatkowe, natychmiast=False)


@receiver(post_save, sender=Rejs)
def rejs_klucz(sender, instance, created, raw=False, **kwargs):
	"""Nowy rejs po włączeniu szyfrowania dostaje własną parę kluczy."""
	if raw:
		return
	from .dziennik import biezace_zadanie
	from .klucze import zaloz_klucz_rejsu

	prywatny = zaloz_klucz_rejsu(instance)
	request = biezace_zadanie()
	if prywatny is not None and request is not None:
		# kapitanowie dopisani w tym samym formularzu dostaną klucz w save_related
		request.__dict__.setdefault("_zm_klucze_rejsow", {})[instance.pk] = prywatny
