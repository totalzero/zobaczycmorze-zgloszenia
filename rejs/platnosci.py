"""Zapis stanu płatności PayU i wpłat, wspólny dla webhooka i powrotu uczestnika."""

import logging
from decimal import Decimal

from django.db import IntegrityError, transaction

from .models import PlatnoscPayU, Wplata

logger = logging.getLogger(__name__)


def kwota_w_groszach(kwota) -> int:
	return int((Decimal(kwota) * 100).quantize(Decimal("1")))


class NiezgodnaKwota(Exception):
	pass


def zastosuj_status(platnosc_id, status, total_amount=None, currency=None):
	"""Ustawia status płatności i przy COMPLETED tworzy dokładnie jedną wpłatę.

	Kwota wpłaty pochodzi zawsze z bazy (PlatnoscPayU.kwota), nigdy z żądania.
	Jeśli PayU podaje kwotę lub walutę, muszą się zgadzać z zapisaną płatnością,
	inaczej rzucamy NiezgodnaKwota i nic nie zapisujemy.
	Zwraca (platnosc, utworzono_wplate).
	"""
	with transaction.atomic():
		platnosc = (
			PlatnoscPayU.objects.select_for_update()
			.select_related("zgloszenie")
			.get(pk=platnosc_id)
		)

		if total_amount not in (None, ""):
			try:
				grosze = int(total_amount)
			except (TypeError, ValueError):
				raise NiezgodnaKwota(f"nieczytelna kwota {total_amount!r}")
			if grosze != kwota_w_groszach(platnosc.kwota):
				raise NiezgodnaKwota(
					f"kwota PayU {grosze} gr, oczekiwano {kwota_w_groszach(platnosc.kwota)} gr"
				)
		if currency not in (None, "") and currency != "PLN":
			raise NiezgodnaKwota(f"waluta {currency!r}")

		znane = {s for s, _ in PlatnoscPayU.STATUS_CHOICES}
		if status not in znane:
			logger.warning("PayU: nieznany status %r dla płatności %s", status, platnosc.pk)
			return platnosc, False

		# Zakończonej płatności nic już nie cofa (np. spóźnione CANCELED).
		if platnosc.status == PlatnoscPayU.STATUS_COMPLETED and status != PlatnoscPayU.STATUS_COMPLETED:
			logger.warning(
				"PayU: status %s po COMPLETED dla płatności %s zignorowany", status, platnosc.pk
			)
			return platnosc, False

		if platnosc.status != status:
			platnosc.status = status
			platnosc.save(update_fields=["status"])

		if status != PlatnoscPayU.STATUS_COMPLETED:
			return platnosc, False

		if Wplata.objects.filter(zrodlo_id=platnosc.payu_order_id).exists():
			return platnosc, False
		try:
			with transaction.atomic():
				Wplata.objects.create(
					zgloszenie=platnosc.zgloszenie,
					zrodlo_id=platnosc.payu_order_id,
					kwota=platnosc.kwota,
					rodzaj=Wplata.RODZAJ_PAYU,
					opis=f"PayU – {platnosc.typ}",
				)
		except IntegrityError:
			# równoległe żądanie zdążyło zapisać wpłatę
			return platnosc, False
		logger.info("PayU: zapisano wpłatę %s zł dla płatności %s", platnosc.kwota, platnosc.pk)
		return platnosc, True
