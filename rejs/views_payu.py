import json
import logging

from django.http import Http404, HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from rejs.payu import PayUClient
from .models import PlatnoscPayU, Zgloszenie
from .payu_verify import BrakKluczaPayU, verify_payu_signature
from .platnosci import NiezgodnaKwota, zastosuj_status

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


def zaplac(request, token, typ):
	zgl = get_object_or_404(Zgloszenie, token=token)

	if typ == "zaliczka":
		kwota = zgl.rejs.zaliczka

	elif typ == "reszta":
		if zgl.status != Zgloszenie.STATUS_ZAKWALIFIKOWANY:
			raise Http404()
		kwota = zgl.do_zaplaty

	else:
		raise Http404()

	platnosc = PlatnoscPayU.objects.create(
		zgloszenie=zgl,
		kwota=kwota,
		typ=typ,
	)

	client = PayUClient()
	result = client.create_order(
		kwota=kwota,
		opis=f"{zgl.rejs.nazwa} – {typ}",
		email=zgl.email,
		notify_url=request.build_absolute_uri("/payu/webhook/"),
		continue_url=request.build_absolute_uri(
		f"/payu/continue/{zgl.token}/{platnosc.id}/"
)

	)

	platnosc.payu_order_id = result["orderId"]
	platnosc.status = PlatnoscPayU.STATUS_PENDING
	platnosc.save()

	return redirect(result["redirectUri"])


def payu_continue(request, token, platnosc_id):
	zgloszenie = get_object_or_404(Zgloszenie, token=token)

	platnosc = get_object_or_404(
		PlatnoscPayU.objects.select_related("zgloszenie"),
		id=platnosc_id,
		zgloszenie=zgloszenie
	)

	if not platnosc.payu_order_id:
		return render(request, "payu/error.html", {
			"message": "Brak powiązania z PayU."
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
