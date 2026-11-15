"""Maile wysyłane po zmianach w zgłoszeniach, wpłatach i ogłoszeniach.

Maile idą po zatwierdzeniu transakcji (transaction.on_commit), więc błąd
poczty nie cofa zapisu w panelu, a mail nie wychodzi, jeśli zapis się cofnął
(W2). Błędy wysyłki są tylko logowane (rejs.mailers).
"""
from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.urls import reverse

from .mailers import send_simple_mail
from .models import Ogloszenie, Wplata, Zgloszenie


def link_zgloszenia(zgl):
	return settings.SITE_URL.rstrip("/") + reverse(
		"zgloszenie_details", kwargs={"token": zgl.token}
	)


def wyslij_po_zapisie(instance, subject, to, template, context):
	"""Wysyła mail po commit; wynik zapisuje w instance._mail_wyslany."""

	def wyslij():
		ok = send_simple_mail(subject, to, template, context)
		if instance is not None:
			instance._mail_wyslany = ok and getattr(instance, "_mail_wyslany", True)

	if getattr(settings, "MAILE_BEZ_ON_COMMIT", False):
		# tylko w testach opartych na TestCase (cały test w jednej transakcji)
		wyslij()
	else:
		transaction.on_commit(wyslij)


@receiver(pre_save, sender=Zgloszenie)
def zgloszenie_pre_save(sender, instance, **kwargs):
	instance._old_status = None
	instance._old_wachta_id = None
	if instance.pk:
		old = Zgloszenie.objects.filter(pk=instance.pk).values("status", "wachta_id").first()
		if old:
			instance._old_status = old["status"]
			instance._old_wachta_id = old["wachta_id"]


@receiver(post_save, sender=Zgloszenie)
def zgloszenie_post_save(sender, instance, created, **kwargs):
	link = link_zgloszenia(instance)
	if created:
		subject = f"Potwierdzenie zgłoszenia na rejs: {instance.rejs.nazwa}"
		context = {"zgl": instance, "rejs": instance.rejs, "link": link}
		wyslij_po_zapisie(instance, subject, instance.email, "emails/zgloszenie_utworzone", context)
		return

	old_status = getattr(instance, "_old_status", None)
	if old_status is not None and old_status != instance.status:
		context = {
			"zgl": instance,
			"old_status": old_status,
			"new_status": instance.status,
			"link": link,
		}
		if instance.status == Zgloszenie.STATUS_ZAKWALIFIKOWANY:
			subject = f"Potwierdzamy zakwalifikowanie na rejs {instance.rejs.nazwa}"
			wyslij_po_zapisie(instance, subject, instance.email, "emails/zgloszenie_potwierdzone", context)
		elif instance.status == Zgloszenie.STATUS_ODRZUCONE:
			subject = f"Odrzucone zgłoszenie na rejs {instance.rejs.nazwa}"
			wyslij_po_zapisie(instance, subject, instance.email, "emails/zgloszenie_o", context)

	old_wachta_id = getattr(instance, "_old_wachta_id", None)
	if instance.wachta_id is not None and old_wachta_id != instance.wachta_id:
		# dopisanie do wachty albo przeniesienie do innej (D18)
		subject = f"Dodano do wachty {instance.wachta.nazwa}"
		context = {"zgl": instance, "wachta": instance.wachta, "link": link}
		wyslij_po_zapisie(instance, subject, instance.email, "emails/wachta_added", context)


@receiver(post_save, sender=Wplata)
def wplata_post_save(sender, instance, created, **kwargs):
	if not created:
		return
	zgl = instance.zgloszenie
	context = {"zgl": zgl, "wplata": instance, "link": link_zgloszenia(zgl)}
	if instance.rodzaj in ["wplata", "payu"]:
		subject = f"Zarejestrowaliśmy nową wpłatę {zgl.imie} {zgl.nazwisko}"
		wyslij_po_zapisie(instance, subject, zgl.email, "emails/wplata", context)
	elif instance.rodzaj == "zwrot":
		subject = f"Zwrot wpłaconych środków {zgl.imie} {zgl.nazwisko}"
		wyslij_po_zapisie(instance, subject, zgl.email, "emails/wplata_zwrot", context)


@receiver(post_save, sender=Ogloszenie)
def ogloszenie_post_save(sender, instance, created, **kwargs):
	if not created:
		return
	rejs = instance.rejs
	# bez odrzuconych i zanonimizowanych (W9)
	zgloszenia = rejs.zgloszenia.exclude(status=Zgloszenie.STATUS_ODRZUCONE).filter(
		zanonimizowano__isnull=True
	)
	for z in zgloszenia:
		subject = f"Nowe ogłoszenie dla rejsu: {rejs.nazwa}"
		context = {"ogloszenie": instance, "zgl": z, "rejs": rejs, "link": link_zgloszenia(z)}
		wyslij_po_zapisie(None, subject, z.email, "emails/ogloszenie", context)
