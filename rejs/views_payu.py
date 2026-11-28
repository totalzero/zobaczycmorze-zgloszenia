import json
import logging
from datetime import timedelta

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from django.http import Http404, HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from rejs.payu import PayUClient
from .models import PlatnoscPayU, Zgloszenie
from .payu_verify import BrakKluczaPayU, verify_payu_signature
from .platnosci import NiezgodnaKwota, zastosuj_status
from .konfiguracja import site_url
from .utils import adres_ip_klienta

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def payu_webhook(request):
	"""Powiadomienie PayU o zmianie statusu zamówienia.

	PayU ponawia powiadomienie, dopóki nie dostanie 200, więc 200 zwracamy
	także wtedy, gdy powiadomienie jest poprawne, ale nic nie zmienia.
	"""
	try:
		podpis_ok = verify_payu_signature(request)
	except BrakKluczaPayU:
		logger.error("PayU: odrzucono powiadomienie, bo WEBHOOK_SECRET nie jest ustawiony")
		return HttpResponse("PayU nie jest skonfigurowane", status=503)
	if not podpis_ok:
		logger.warning("PayU: odrzucono powiadomienie z błędnym podpisem")
		return HttpResponseForbidden("Invalid signature")

	try:
		data = json.loads(request.body)
		order = data["order"]
		order_id = str(order["orderId"])
		status = str(order["status"])
	except (ValueError, TypeError, KeyError):
		return HttpResponseBadRequest("Invalid notification")

	platnosc = PlatnoscPayU.objects.filter(payu_order_id=order_id).first()
	if platnosc is None:
		# 404: PayU ponowi, na wypadek gdyby zamówienie nie było jeszcze zapisane
		logger.warning("PayU: powiadomienie dla nieznanego zamówienia %s", order_id)
		return HttpResponse("UNKNOWN ORDER", status=404)

	try:
		zastosuj_status(
			platnosc.pk,
			status,
			total_amount=order.get("totalAmount"),
			currency=order.get("currencyCode"),
		)
	except NiezgodnaKwota as e:
		logger.error("PayU: niezgodna kwota w zamówieniu %s: %s", order_id, e)
		return HttpResponse("AMOUNT MISMATCH", status=200)

	return HttpResponse("OK")


@require_POST
def zaplac(request, token, typ):
	"""Tworzy zamówienie PayU. Tylko POST z CSRF (W3): linki GET w mailach
	i skanery poczty nie mogą zakładać zamówień."""
	zgl = get_object_or_404(Zgloszenie, token=token)
	if zgl.zanonimizowano:
		raise Http404()

	def odmowa(komunikat):
		return render(request, "payu/error.html", {"message": komunikat, "zgloszenie": zgl}, status=400)

	if zgl.status == Zgloszenie.STATUS_ODRZUCONE:
		return odmowa("Zgłoszenie zostało odrzucone, płatność nie jest możliwa.")

	suma = zgl.suma_wplat
	if typ == "zaliczka":
		if suma >= zgl.rejs.zaliczka:
			return odmowa("Zaliczka jest już opłacona.")
		kwota = zgl.rejs.zaliczka - suma
	elif typ == "reszta":
		if zgl.status != Zgloszenie.STATUS_ZAKWALIFIKOWANY:
			raise Http404()
		kwota = zgl.do_zaplaty
		if kwota <= 0:
			return odmowa("Rejs jest już w pełni opłacony.")
	else:
		raise Http404()

	# Ponowne kliknięcie w ciągu 15 minut: to samo zamówienie zamiast nowego.
	niedawno = timezone.now() - timedelta(minutes=15)
	istniejaca = (
		PlatnoscPayU.objects.filter(
			zgloszenie=zgl, typ=typ, kwota=kwota,
			status=PlatnoscPayU.STATUS_PENDING, utworzona__gte=niedawno,
		)
		.exclude(redirect_uri="")
		.order_by("-utworzona")
		.first()
	)
	if istniejaca:
		return redirect(istniejaca.redirect_uri)

	platnosc = PlatnoscPayU.objects.create(zgloszenie=zgl, kwota=kwota, typ=typ)
	baza = site_url()
	try:
		result = PayUClient().create_order(
			kwota=kwota,
			opis=f"{zgl.rejs.nazwa} – {typ}",
			email=zgl.email,
			notify_url=baza + reverse("payu_webhook"),
			continue_url=baza + reverse(
				"payu_continue", kwargs={"token": zgl.token, "platnosc_id": platnosc.id}
			),
			customer_ip=adres_ip_klienta(request),
		)
		order_id = result["orderId"]
		redirect_uri = result["redirectUri"]
	except Exception:
		logger.exception("PayU: nie udało się utworzyć zamówienia dla płatności %s", platnosc.pk)
		platnosc.status = PlatnoscPayU.STATUS_CANCELED
		platnosc.save(update_fields=["status"])
		return render(request, "payu/error.html", {
			"message": "Nie udało się połączyć z systemem płatności PayU. Spróbuj ponownie za kilka minut.",
			"zgloszenie": zgl,
		}, status=502)

	platnosc.payu_order_id = order_id
	platnosc.redirect_uri = redirect_uri
	platnosc.status = PlatnoscPayU.STATUS_PENDING
	platnosc.save(update_fields=["payu_order_id", "redirect_uri", "status"])

	return redirect(redirect_uri)


def payu_continue(request, token, platnosc_id):
	zgloszenie = get_object_or_404(Zgloszenie, token=token)

	platnosc = get_object_or_404(
		PlatnoscPayU.objects.select_related("zgloszenie"),
		id=platnosc_id,
		zgloszenie=zgloszenie
	)

	if not platnosc.payu_order_id:
		return render(request, "payu/error.html", {
			"message": "Brak powiązania z PayU.",
			"zgloszenie": zgloszenie,
		})

	try:
		data = PayUClient().get_order(platnosc.payu_order_id)
		status = str(data["orders"][0]["status"])
	except Exception:
		logger.exception("PayU: nie udało się pobrać statusu zamówienia %s", platnosc.payu_order_id)
		return render(request, "payu/error.html", {
			"message": "Nie udało się pobrać statusu płatności z PayU.",
			"zgloszenie": zgloszenie,
		})

	try:
		platnosc, _ = zastosuj_status(platnosc.pk, status)
	except NiezgodnaKwota:
		logger.exception("PayU: niezgodna kwota przy powrocie uczestnika")

	return render(request, "payu/summary.html", {
		"status": platnosc.status,
		"w_toku": platnosc.status in PlatnoscPayU.STATUSY_W_TOKU,
		"kwota": platnosc.kwota,
		"order_id": platnosc.payu_order_id,
		"zgloszenie": zgloszenie,
	})
