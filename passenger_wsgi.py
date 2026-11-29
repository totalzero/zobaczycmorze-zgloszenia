"""Punkt startowy dla Passengera (cyber_Folks, „Aplikacje Python”).

Ustawienia (baza, klucze, FORCE_SCRIPT_NAME, STATIC_ROOT) są w pliku .env
obok tego pliku; settings.py czyta go sam.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "zm_zgloszenia.settings")

from zm_zgloszenia.wsgi import application  # noqa: E402,F401
