"""Weryfikacja podpisu powiadomień PayU (webhook).

Według dokumentacji PayU (https://developers.payu.com, „Notifications”):
nagłówek ``OpenPayu-Signature`` ma postać

    sender=checkout;signature=<hex>;algorithm=MD5;content=DOCUMENT

a oczekiwany podpis to ``skrót(treść_powiadomienia + drugi_klucz)``, gdzie
skrót wskazuje pole ``algorithm`` (MD5, SHA-256 …), a drugi klucz to „Drugi
klucz (MD5)” z panelu punktu płatności. To zwykły skrót z doklejonym kluczem,
nie HMAC.
"""

import hashlib
import hmac
import logging


logger = logging.getLogger(__name__)

NAGLOWEK = "OpenPayu-Signature"
# PayU w części powiadomień używa wariantu z przedrostkiem X-
NAGLOWEK_ZAPASOWY = "X-OpenPayU-Signature"

# nazwa w nagłówku PayU (bez myślników, wielkie litery) -> nazwa w hashlib
ALGORYTMY = {
	"MD5": "md5",
	"SHA": "sha1",
	"SHA1": "sha1",
	"SHA256": "sha256",
	"SHA384": "sha384",
	"SHA512": "sha512",
}


class BrakKluczaPayU(Exception):
	"""Brak lub pusty WEBHOOK_SECRET: powiadomień nie da się zweryfikować."""


def drugi_klucz():
	from .konfiguracja import payu

	klucz = (payu().get("WEBHOOK_SECRET") or "").strip()
	if not klucz:
		raise BrakKluczaPayU("WEBHOOK_SECRET (drugi klucz MD5 PayU) nie jest ustawiony")
	return klucz


def rozbierz_naglowek(naglowek):
	"""Zamienia 'a=1;b=2; c=3' na słownik {'a': '1', 'b': '2', 'c': '3'}."""
	czesci = {}
	for czesc in (naglowek or "").split(";"):
		klucz, sep, wartosc = czesc.strip().partition("=")
		if sep:
			czesci[klucz.strip().lower()] = wartosc.strip()
	return czesci


def oblicz_podpis(tresc: bytes, klucz: str, algorytm: str = "MD5") -> str:
	nazwa = ALGORYTMY.get(algorytm.upper().replace("-", ""))
	if nazwa is None:
		raise ValueError(f"Nieobsługiwany algorytm podpisu PayU: {algorytm}")
	return hashlib.new(nazwa, tresc + klucz.encode("utf-8")).hexdigest()


def verify_payu_signature(request) -> bool:
	"""True, jeśli podpis powiadomienia jest poprawny.

	Rzuca BrakKluczaPayU, gdy klucz nie jest skonfigurowany (wtedy żadnego
	powiadomienia nie wolno przyjąć).
	"""
	klucz = drugi_klucz()
	czesci = rozbierz_naglowek(request.headers.get(NAGLOWEK) or request.headers.get(NAGLOWEK_ZAPASOWY))
	otrzymany = czesci.get("signature", "").lower()
	algorytm = czesci.get("algorithm", "MD5") or "MD5"
	if not otrzymany:
		return False
	try:
		oczekiwany = oblicz_podpis(request.body, klucz, algorytm)
	except ValueError:
		logger.warning("PayU: nieobsługiwany algorytm podpisu %r", algorytm)
		return False
	return hmac.compare_digest(otrzymany, oczekiwany)
