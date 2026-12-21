"""Uzgadnia płatności PayU, które utknęły „w toku” (uruchamiać z crona co kilkanaście minut).

Gdy powiadomienie PayU nie dotrze, a uczestnik nie wróci na stronę, wpłata
nie zapisałaby się nigdy. Polecenie pyta PayU o stan zamówień w toku
starszych niż --po minut (domyślnie 30) i młodszych niż --do dni (domyślnie 14).

    manage.py uzgodnij_payu
    manage.py uzgodnij_payu --po 10 --do 30
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from rejs import konfiguracja
from rejs.dziennik import jako
from rejs.models import PlatnoscPayU
from rejs.payu import PayUClient
from rejs.platnosci import NiezgodnaKwota, odswiez_z_payu


class Command(BaseCommand):
	help = "Sprawdza w PayU płatności w toku i zapisuje ich stan (gdy powiadomienie nie dotarło)."

	def add_arguments(self, parser):
		parser.add_argument("--po", type=int, default=30, help="minimalny wiek płatności w minutach")
		parser.add_argument("--do", type=int, default=14, help="maksymalny wiek płatności w dniach")

	def handle(self, *args, po=30, do=14, **options):
		if not konfiguracja.payu_wlaczone():
			return
		teraz = timezone.now()
		platnosci = list(
			PlatnoscPayU.objects.filter(
				status__in=PlatnoscPayU.STATUSY_W_TOKU,
				utworzona__lte=teraz - timedelta(minutes=po),
				utworzona__gte=teraz - timedelta(days=do),
			)
			.exclude(payu_order_id__isnull=True)
			.exclude(payu_order_id="")
		)
		if not platnosci:
			return
		klient = PayUClient()
		zmienione = bledy = 0
		with jako("system: uzgadnianie PayU"):
			for p in platnosci:
				przed = p.status
				try:
					p = odswiez_z_payu(p, klient)
				except NiezgodnaKwota as e:
					bledy += 1
					self.stderr.write(f"Płatność {p.pk}: niezgodna kwota ({e})")
					continue
				except Exception as e:
					bledy += 1
					self.stderr.write(f"Płatność {p.pk}: {type(e).__name__}: {e}")
					continue
				if p.status != przed:
					zmienione += 1
		if zmienione or bledy:
			self.stdout.write(f"Sprawdzone: {len(platnosci)}, zmienione: {zmienione}, błędy: {bledy}")
