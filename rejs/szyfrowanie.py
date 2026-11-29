"""Szyfrowanie danych wrażliwych kluczem publicznym rejsu (etap 7 planu).

Każdy rejs ma parę kluczy X25519. Serwer zna tylko klucz publiczny i nim
szyfruje dane wrażliwe przy zapisie; sam odszyfrować ich nie umie.
Klucz prywatny rejsu jest zaszyfrowany osobno dla każdej osoby z dostępem
(główny administrator, kapitanowie rejsu) i dla klucza awaryjnego.

Każde konto z dostępem ma własną parę kluczy; prywatna część jest
zaszyfrowana kluczem wyprowadzonym z hasła logowania (scrypt). Po zalogowaniu
odszyfrowany klucz konta leży w sesji zaszyfrowany losowym kluczem, który jest
tylko w osobnym ciasteczku przeglądarki (sama baza sesji nie wystarcza).

Format szyfrogramu pola: "zm1:" + base64(klucz efemeryczny 32 B | nonce 12 B |
AES-256-GCM), z danymi powiązanymi (AAD) wskazującymi rekord i pole.
"""
import base64
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

PREFIKS = "zm1:"
COOKIE = "zm_klucz"
SESJA = "zm_klucz_konta"
SCRYPT_N = 2 ** 14


class BladSzyfrowania(Exception):
	pass


def _b64(b):
	return base64.b64encode(b).decode()


def _z_b64(s):
	return base64.b64decode(s.encode() if isinstance(s, str) else s)


# ---------- klucze ----------

def nowa_para():
	"""(prywatny, publiczny) jako surowe 32 bajty."""
	k = X25519PrivateKey.generate()
	return _surowy_prywatny(k), _surowy_publiczny(k.public_key())


def _surowy_prywatny(k):
	return k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())


def _surowy_publiczny(k):
	return k.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def publiczny_z_prywatnego(prywatny):
	return _surowy_publiczny(X25519PrivateKey.from_private_bytes(prywatny).public_key())


def klucz_na_tekst(prywatny):
	"""Klucz awaryjny do zapisania na papierze: grupy po 4 znaki."""
	t = base64.b32encode(prywatny).decode().rstrip("=")
	return " ".join(t[i:i + 4] for i in range(0, len(t), 4))


def tekst_na_klucz(tekst):
	t = "".join(tekst.split()).upper()
	t += "=" * (-len(t) % 8)
	try:
		k = base64.b32decode(t)
	except Exception as e:
		raise BladSzyfrowania("To nie jest poprawny klucz awaryjny.") from e
	if len(k) != 32:
		raise BladSzyfrowania("To nie jest poprawny klucz awaryjny.")
	return k


# ---------- szyfrowanie kluczem publicznym ----------

def _klucz_wspolny(wspolny, efemeryczny_pub, publiczny_odbiorcy):
	return HKDF(algorithm=hashes.SHA256(), length=32, salt=efemeryczny_pub + publiczny_odbiorcy, info=b"zm-zgloszenia").derive(wspolny)


def zaszyfruj_dla(publiczny, dane: bytes, aad: str) -> str:
	ef = X25519PrivateKey.generate()
	ef_pub = _surowy_publiczny(ef.public_key())
	klucz = _klucz_wspolny(ef.exchange(X25519PublicKey.from_public_bytes(publiczny)), ef_pub, publiczny)
	nonce = os.urandom(12)
	return PREFIKS + _b64(ef_pub + nonce + AESGCM(klucz).encrypt(nonce, dane, aad.encode()))


def odszyfruj(prywatny, szyfrogram: str, aad: str) -> bytes:
	if not szyfrogram.startswith(PREFIKS):
		raise BladSzyfrowania("Nieznany format szyfrogramu.")
	surowe = _z_b64(szyfrogram[len(PREFIKS):])
	ef_pub, nonce, ct = surowe[:32], surowe[32:44], surowe[44:]
	k = X25519PrivateKey.from_private_bytes(prywatny)
	klucz = _klucz_wspolny(k.exchange(X25519PublicKey.from_public_bytes(ef_pub)), ef_pub, _surowy_publiczny(k.public_key()))
	try:
		return AESGCM(klucz).decrypt(nonce, ct, aad.encode())
	except InvalidTag as e:
		raise BladSzyfrowania("Zły klucz albo uszkodzone dane.") from e


# ---------- klucz konta chroniony hasłem ----------

def _klucz_z_hasla(haslo, sol):
	return Scrypt(salt=sol, length=32, n=SCRYPT_N, r=8, p=1).derive(haslo.encode())


def zamknij_haslem(prywatny, haslo):
	"""-> (sol_b64, szyfrogram_b64)"""
	sol = os.urandom(16)
	nonce = os.urandom(12)
	ct = AESGCM(_klucz_z_hasla(haslo, sol)).encrypt(nonce, prywatny, b"zm-klucz-konta")
	return _b64(sol), _b64(nonce + ct)


def otworz_haslem(sol_b64, szyfrogram_b64, haslo):
	surowe = _z_b64(szyfrogram_b64)
	try:
		return AESGCM(_klucz_z_hasla(haslo, _z_b64(sol_b64))).decrypt(surowe[:12], surowe[12:], b"zm-klucz-konta")
	except InvalidTag as e:
		raise BladSzyfrowania("Hasło nie pasuje do klucza konta.") from e


# ---------- klucz konta w sesji ----------

def do_sesji(request, prywatny):
	"""Zapisuje klucz konta w sesji, zaszyfrowany losowym kluczem z ciasteczka."""
	k = AESGCM.generate_key(bit_length=256)
	nonce = os.urandom(12)
	request.session[SESJA] = _b64(nonce + AESGCM(k).encrypt(nonce, prywatny, str(request.user.pk).encode()))
	request._zm_ciasteczko = _b64(k)


def z_sesji(request):
	"""Klucz prywatny zalogowanego konta albo None (brak, wylogowanie, inne ciasteczko)."""
	if hasattr(request, "_zm_klucz_konta"):
		return request._zm_klucz_konta
	wynik = None
	zapis = getattr(request, "session", {}).get(SESJA)
	k = getattr(request, "_zm_ciasteczko", None) or request.COOKIES.get(COOKIE)
	user = getattr(request, "user", None)
	if zapis and k and user is not None and user.is_authenticated:
		try:
			surowe = _z_b64(zapis)
			wynik = AESGCM(_z_b64(k)).decrypt(surowe[:12], surowe[12:], str(user.pk).encode())
		except Exception:
			wynik = None
	request._zm_klucz_konta = wynik
	return wynik


def potrzebuje_klucza(user):
	"""Konto, które czyta dane wrażliwe: główny administrator albo kapitan."""
	from .uprawnienia import KAPITAN, role

	return user.is_superuser or KAPITAN in role(user)


class KluczMiddleware:
	"""Ustawia albo kasuje ciasteczko z kluczem do sesji. Gdy po włączeniu
	szyfrowania konto z dostępem do danych wrażliwych jest zalogowane, ale
	klucza w sesji nie ma (np. po zamknięciu przeglądarki), wylogowuje je i
	prosi o hasło, żeby klucz odblokować."""

	def __init__(self, get_response):
		self.get_response = get_response

	def _wymus_logowanie(self, request):
		from django.contrib import messages
		from django.contrib.auth import logout
		from django.shortcuts import redirect
		from django.urls import reverse
		from django.utils.http import urlencode

		user = getattr(request, "user", None)
		if user is None or not user.is_authenticated or not user.is_staff:
			return None
		panel = reverse("admin:index")
		wolne = (reverse("admin:login"), reverse("admin:logout"), reverse("admin:jsi18n"))
		if not request.path.startswith(panel) or request.path.startswith(wolne):
			return None
		if not potrzebuje_klucza(user) or z_sesji(request) is not None:
			return None
		from .klucze import wlaczone

		if not wlaczone():
			return None
		logout(request)
		messages.info(request, "Zaloguj się ponownie, żeby odblokować dostęp do zaszyfrowanych danych.")
		return redirect(reverse("admin:login") + "?" + urlencode({"next": request.get_full_path()}))

	def __call__(self, request):
		response = self._wymus_logowanie(request) or self.get_response(request)
		from django.conf import settings

		k = getattr(request, "_zm_ciasteczko", None)
		if k:
			response.set_cookie(
				COOKIE, k, path=settings.SESSION_COOKIE_PATH, secure=settings.SESSION_COOKIE_SECURE,
				httponly=True, samesite="Strict",
			)
		elif getattr(request, "_zm_usun_ciasteczko", False):
			response.delete_cookie(COOKIE, path=settings.SESSION_COOKIE_PATH)
		return response
