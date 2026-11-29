from django.utils.timezone import localtime
from rejs.models import Zgloszenie, Wachta, Wplata, Dane_Dodatkowe

PLEC_CREW_LIST = {"kobieta": "F", "mezczyzna": "M", "inna": "X"}
TYP_DOKUMENTU_CREW_LIST = {"paszport": "Passport", "dowod-osobisty": "ID card"}


class RaportRejsuBuilder:
	def __init__(self, rejs, user, klucz=None):
		self.rejs = rejs
		self.user = user
		# klucz prywatny rejsu (rejs.klucze.klucz_rejsu) do odszyfrowania danych
		self.klucz = klucz

	# ---------- UPRAWNIENIA ----------
	def can_export_sensitive(self):
		from rejs.models import KluczRejsu
		from rejs.uprawnienia import moze_dane_wrazliwe

		if not moze_dane_wrazliwe(self.user, self.rejs):
			return False
		return self.klucz is not None or not KluczRejsu.objects.filter(rejs=self.rejs).exists()

	def _jawne(self, d):
		if d is not None and self.klucz is not None and d.zaszyfrowane:
			d.odszyfruj(self.klucz)
		return d

	# ---------- ZAŁOGA ----------
	def build_zaloga(self):
		rows = []

		for z in (
			Zgloszenie.objects
			.filter(rejs=self.rejs)
			.select_related("wachta", "rejs")
			.order_by("nazwisko", "imie")
		):
			rows.append({
				"imie": z.imie,
				"nazwisko": z.nazwisko,
				"wzrok": z.get_wzrok_display(),
				"udział w poprzednich rejsach": z.get_obecnosc_display(),
				"email": z.email,
				"telefon": z.telefon,
				"data urodzenia": z.data_urodzenia,
				# wiek w dniu rozpoczęcia rejsu, nie w dniu otwarcia pliku (W19)
				"wiek w dniu rejsu": z.wiek_na_rejsie,
				"płeć": z.get_plec_display(),
				"adres": z.adres,
				"kod pocztowy": z.kod_pocztowy,
				"miejscowość": z.miejscowosc,
				"status": z.get_status_display(),
				"stanowisko": z.nazwa_stanowiska,
				"wachta": z.wachta.nazwa if z.wachta else "",
				"rozmiar koszulki": z.get_rozmiar_koszulki_display(),
				"suma wpłat": z.suma_wplat,
				"do zapłaty": z.do_zaplaty,
				"uwagi": z.uwagi or "",
			})

		return rows

	# ---------- FINANSE (księgowy) ----------
	def build_finanse(self):
		from rejs.models import opis_stanu_platnosci

		rows = []
		for z in Zgloszenie.objects.filter(rejs=self.rejs).select_related("rejs").order_by("nazwisko", "imie"):
			suma = z.suma_wplat
			rows.append({
				"numer zgłoszenia": z.pk,
				"imie": z.imie,
				"nazwisko": z.nazwisko,
				"email": z.email,
				"status": z.get_status_display(),
				"cena": z.rejs.cena,
				"suma wpłat": suma,
				"do zapłaty": z.rejs.cena - suma,
				"stan płatności": opis_stanu_platnosci(suma, z.rejs.zaliczka, z.rejs.cena),
			})
		return rows

	# ---------- WACHTY ----------
	def build_wachty(self):
		data = []

		for w in (
			Wachta.objects
			.filter(rejs=self.rejs)
			.prefetch_related("czlonkowie")
		):
			members = []

			for z in w.czlonkowie.all():
				members.append({
					"imie": z.imie,
					"nazwisko": z.nazwisko,
					"rola": z.nazwa_stanowiska,
				})

			data.append({
				"nazwa": w.nazwa,
				"czlonkowie": members,
			})

		return data

	# ---------- WPŁATY ----------
	def build_wplaty(self):
		rows = []

		for w in (
			Wplata.objects
			.filter(zgloszenie__rejs=self.rejs)
			.select_related("zgloszenie")
			.order_by("data")
		):
			z = w.zgloszenie

			rows.append({
				"imie": z.imie,
				"nazwisko": z.nazwisko,
				"rodzaj": w.rodzaj,
				"kwota": w.kwota,
				"data": localtime(w.data).replace(tzinfo=None),
			})

		return rows

	# ---------- DANE WRAŻLIWE ----------
	def build_dane_wrazliwe(self):
		if not self.can_export_sensitive():
			return None

		rows = []

		for d in (
			Dane_Dodatkowe.objects
			.filter(zgloszenie__rejs=self.rejs)
			.select_related("zgloszenie")
		):
			z = d.zgloszenie
			self._jawne(d)

			rows.append({
				"imie": z.imie,
				"nazwisko": z.nazwisko,
				"pesel": d.poz1,
				"typ_dokumentu": d.poz2,
				"dokument": d.poz3,
				"państwo wydania": d.pos7,
				"ważny do": d.pos6,
				"kontakt alarmowy": d.kontakt_alarmowy,
				"telefon kontaktu alarmowego": d.kontakt_alarmowy_telefon,
			})

		return rows

	# ---------- CREW LIST ----------
	def build_crew_list_naglowek(self):
		r = self.rejs
		return {
			"ship_name": r.statek_nazwa,
			"imo": r.statek_imo,
			"call_sign": r.statek_sygnal,
			"voyage": r.numer_podrozy,
			"arrival": r.crew_list_kierunek == r.PRZYJAZD,
			"port": r.crew_list_port or (r.koniec if r.crew_list_kierunek == r.PRZYJAZD else r.start),
			"date": r.crew_list_data or (r.do if r.crew_list_kierunek == r.PRZYJAZD else r.od),
			"flag": r.statek_bandera,
			"last_port": r.crew_list_ostatni_port,
		}

	def build_crew_list(self):
		"""Crew List (IMO FAL Form 5). Obywatelstwo, miejsce urodzenia i dane
		dokumentu tylko dla kapitana rejsu i głównego administratora (K4)."""
		rows = []
		pelne = self.can_export_sensitive()

		qs = (
			Zgloszenie.objects
			.filter(rejs=self.rejs, status=Zgloszenie.STATUS_ZAKWALIFIKOWANY, zanonimizowano__isnull=True)
			.select_related("dane_dodatkowe", "stanowisko")
			.order_by("stanowisko__kolejnosc", "nazwisko", "imie")
		)

		for z in qs:
			row = {
				"family_name": z.nazwisko,
				"given_names": z.imie,
				"rank": z.stanowisko.nazwa_en if z.stanowisko_id else "",
				"date_of_birth": z.data_urodzenia,
				"sex": PLEC_CREW_LIST.get(z.plec, ""),
			}
			if pelne:
				d = self._jawne(getattr(z, "dane_dodatkowe", None))
				row.update({
					"nationality": d.pos5 if d else "",
					"place_of_birth": d.pos4 if d else "",
					"document_type": TYP_DOKUMENTU_CREW_LIST.get(d.poz2, d.poz2) if d else "",
					"document_number": d.poz3 if d else "",
					"issuing_state": d.pos7 if d else "",
					"document_expiry": d.pos6 if d else "",
				})
			rows.append(row)

		return rows
