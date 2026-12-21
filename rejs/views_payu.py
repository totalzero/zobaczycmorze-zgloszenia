import json
import logging
import uuid
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from django.http import Http404, HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from rejs.payu import PayUClient
from . import dziennik
from .models import PlatnoscPayU, Zdarzenie, Zgloszenie
from .payu_verify import BrakKluczaPayU, verify_payu_signature
from .platnosci import NiezgodnaKwota, odbierz_jesli_czeka, odswiez_z_payu, zastosuj_status
from .konfiguracja import payu_wlaczone, site_url
from .utils import adres_ip_klienta

logger = logging.getLogger(__name__)

# Statusy zgłoszenia, przy których płatność nie jest możliwa (jak w szablonie
# strony zgłoszenia: przycisk jest wtedy ukryty, a serwer też odmawia).
STATUSY_BEZ_PLATNOSCI = (
	Zgloszenie.STATUS_ODRZUCONE,
	Zgloszenie.STATUS_REZYGNACJA,
	Zgloszenie.STATUS_REZERWOWA,
)


def _powiadomienie_o_zwrocie(data):
	"""Powiadomienie PayU o zwrocie: {"orderId": …, "refund": {…}}.

	Zapisujemy je w dzienniku; wpis „Zwrot” w zgłoszeniu robi księgowy ręcznie.
	Zawsze 200, żeby PayU nie ponawiał.
	"""
	refund = data.get("refund") or {}
	order_id = str(data.get("orderId") or "")
	platnosc = PlatnoscPayU.objects.filter(payu_order_id=order_id).select_related("zgloszenie").first() if order_id else None
	try:
		kwota = f"{int(refund.get('amount')) / 100:.2f} {refund.get('currencyCode') or 'PLN'}"
	except (TypeError, ValueError):
		kwota = "nieznana kwota"
	opis = (
		f"PayU: zwrot {refund.get('status') or '?'}, {kwota}, zamówienie {order_id or '?'}"
		f" (zwrot {refund.get('refundId') or '?'}). Wpisz „Zwrot” w zgłoszeniu, jeśli jeszcze go nie ma."
	)
	dziennik.zapisz(Zdarzenie.PLATNOSC, opis, obiekt=platnosc, kto="PayU")
	logger.warning(opis)
	return HttpResponse("OK")


@csrf_exempt
@require_POST
def payu_webhook(request):
	"""Powiadomienie PayU o zmianie statusu zamówienia albo o zwrocie.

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
	except (ValueError, TypeError):
		return HttpResponseBadRequest("Invalid notification")
	if not isinstance(data, dict):
		return HttpResponseBadRequest("Invalid notification")

	if "refund" in data and "order" not in data:
		return _powiadomienie_o_zwrocie(data)

	try:
		order = data["order"]
		order_id = str(order["orderId"])
		status = str(order["status"])
	except (TypeError, KeyError):
		return HttpResponseBadRequest("Invalid notification")

	platnosc = PlatnoscPayU.objects.filter(payu_order_id=order_id).first()
	if platnosc is None:
		# 404: PayU ponowi, na wypadek gdyby zamówienie nie było jeszcze zapisane
		logger.warning("PayU: powiadomienie dla nieznanego zamówienia %s", order_id)
		return HttpResponse("UNKNOWN ORDER", status=404)

	try:
		platnosc, _ = zastosuj_status(
			platnosc.pk,
			status,
			total_amount=order.get("totalAmount"),
			currency=order.get("currencyCode"),
		)
	except NiezgodnaKwota as e:
		logger.error("PayU: niezgodna kwota w zamówieniu %s: %s", order_id, e)
		return HttpResponse("AMOUNT MISMATCH", status=200)

	if platnosc.status == PlatnoscPayU.STATUS_WAITING:
		try:
			odbierz_jesli_czeka(platnosc, PayUClient())
		except Exception:
			logger.exception("PayU: błąd przy odbiorze płatności %s", platnosc.pk)

	return HttpResponse("OK")


def _kwota_do_zaplaty(zgl, typ):
	"""(kwota, komunikat_odmowy). Http404 dla nieznanego typu albo reszty przed kwalifikacją."""
	suma = zgl.suma_wplat
	if typ == "zaliczka":
		if suma >= zgl.rejs.zaliczka:
			return None, "Zaliczka jest już opłacona."
		return zgl.rejs.zaliczka - suma, None
	if typ == "reszta":
		if zgl.status != Zgloszenie.STATUS_ZAKWALIFIKOWANY:
			raise Http404()
		kwota = zgl.do_zaplaty
		if kwota <= 0:
			return None, "Rejs jest już w pełni opłacony."
		return kwota, None
	raise Http404()


def _anuluj_poprzednie(zgl, klient):
	"""Starsze nieopłacone zamówienia tego zgłoszenia anulujemy w PayU, żeby
	nie dało się zapłacić dwa razy. Najpierw pytamy PayU o stan: jeśli
	uczestnik zdążył zapłacić, wpłata się zapisze i nowa kwota będzie mniejsza."""
	stare = (
		PlatnoscPayU.objects.filter(zgloszenie=zgl, status__in=(PlatnoscPayU.STATUS_NEW, PlatnoscPayU.STATUS_PENDING))
		.exclude(payu_order_id__isnull=True)
		.exclude(payu_order_id="")
	)
	for p in stare:
		try:
			p = odswiez_z_payu(p, klient)
			if p.status in (PlatnoscPayU.STATUS_NEW, PlatnoscPayU.STATUS_PENDING):
				klient.cancel_order(p.payu_order_id)
				zastosuj_status(p.pk, PlatnoscPayU.STATUS_CANCELED)
				logger.info("PayU: anulowano starsze zamówienie %s płatności %s", p.payu_order_id, p.pk)
		except Exception:
			logger.exception("PayU: nie udało się sprawdzić ani anulować zamówienia %s", p.payu_order_id)


@require_POST
def zaplac(request, token, typ):
	"""Tworzy zamówienie PayU. Tylko POST z CSRF (W3): linki GET w mailach
	i skanery poczty nie mogą zakładać zamówień."""
	zgl = get_object_or_404(Zgloszenie.objects.select_related("rejs"), token=token)
	if zgl.zanonimizowano:
		raise Http404()

	def odmowa(komunikat):
		return render(request, "payu/error.html", {"message": komunikat, "zgloszenie": zgl}, status=400)

	if not payu_wlaczone():
		return odmowa("Płatności PayU są teraz niedostępne. Zapłać przelewem na rachunek podany na stronie zgłoszenia.")
	if zgl.status in STATUSY_BEZ_PLATNOSCI:
		return odmowa("Przy obecnym statusie zgłoszenia płatność nie jest możliwa.")
	if zgl.rejs.archiwalny:
		return odmowa("Rejs już się odbył, płatność przez PayU nie jest możliwa.")

	kwota, komunikat = _kwota_do_zaplaty(zgl, typ)
	if komunikat:
		return odmowa(komunikat)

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

	blad_polaczenia = "Nie udało się połączyć z systemem płatności PayU. Spróbuj ponownie za kilka minut."
	try:
		klient = PayUClient()
	except Exception:
		logger.exception("PayU: błędna konfiguracja")
		return render(request, "payu/error.html", {"message": blad_polaczenia, "zgloszenie": zgl}, status=502)

	_anuluj_poprzednie(zgl, klient)
	kwota, komunikat = _kwota_do_zaplaty(zgl, typ)
	if komunikat:
		return odmowa(komunikat)

	platnosc = PlatnoscPayU.objects.create(zgloszenie=zgl, kwota=kwota, typ=typ)
	baza = site_url()
	try:
		result = klient.create_order(
			kwota=kwota,
			opis=f"{zgl.rejs.nazwa} – {typ} – {zgl.imie} {zgl.nazwisko}",
			email=zgl.email,
			imie=zgl.imie,
			nazwisko=zgl.nazwisko,
			telefon=zgl.telefon,
			ext_order_id=f"ZM-{zgl.pk}-{platnosc.pk}-{uuid.uuid4().hex[:6]}",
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
		return render(request, "payu/error.html", {"message": blad_polaczenia, "zgloszenie": zgl}, status=502)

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
		platnosc = odswiez_z_payu(platnosc, PayUClient())
	except NiezgodnaKwota:
		logger.exception("PayU: niezgodna kwota przy powrocie uczestnika")
		platnosc.refresh_from_db()
	except Exception:
		logger.exception("PayU: nie udało się pobrać statusu zamówienia %s", platnosc.payu_order_id)
		return render(request, "payu/error.html", {
			"message": "Nie udało się pobrać statusu płatności z PayU.",
			"zgloszenie": zgloszenie,
		})

	return render(request, "payu/summary.html", {
		"status": platnosc.status,
		"w_toku": platnosc.status in PlatnoscPayU.STATUSY_W_TOKU,
		"kwota": platnosc.kwota,
		"order_id": platnosc.payu_order_id,
		"zgloszenie": zgloszenie,
	})
