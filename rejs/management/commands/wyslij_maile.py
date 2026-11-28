"""Wysyła maile z kolejki i ponawia nieudane (uruchamiać z crona co kilka minut).

    manage.py wyslij_maile            # do limitu z Ustawień
    manage.py wyslij_maile --limit 20
"""
from django.core.management.base import BaseCommand

from rejs.dziennik import jako
from rejs.poczta import wyslij_kolejke


class Command(BaseCommand):
	help = "Wysyła maile z kolejki (ogłoszenia, ponaglenia) i ponawia nieudane."

	def add_arguments(self, parser):
		parser.add_argument("--limit", type=int, default=None)

	def handle(self, *args, limit=None, **options):
		with jako("system: kolejka maili"):
			wyslane, nieudane = wyslij_kolejke(limit)
		if wyslane or nieudane:
			self.stdout.write(f"Wysłane: {wyslane}, nieudane: {nieudane}")
