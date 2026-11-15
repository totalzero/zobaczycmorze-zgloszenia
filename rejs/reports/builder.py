from django.utils.timezone import localtime
from rejs.models import Zgloszenie, Wachta, Wplata, Dane_Dodatkowe

PLEC_CREW_LIST = {"kobieta": "F", "mezczyzna": "M", "inna": "X"}
TYP_DOKUMENTU_CREW_LIST = {"paszport": "Passport", "dowod-osobisty": "ID card"}


class RaportRejsuBuilder:
	def __init__(self, rejs, user):
		self.rejs = rejs
		self.user = user

	# ---------- UPRAWNIENIA ----------
	def can_export_sensitive(self):
		return self.user.has_perm("rejs.export_sensitive_data")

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
				"rola": z.get_rola_display(),
				"wachta": z.wachta.nazwa if z.wachta else "",
				"rozmiar koszulki": z.get_rozmiar_koszulki_display(),
				"suma wpłat": z.suma_wplat,
				"do zapłaty": z.do_zaplaty,
				"uwagi": z.uwagi or "",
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
					"rola": z.get_rola_display(),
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

			rows.append({
				"imie": z.imie,
				"nazwisko": z.nazwisko,
				"pesel": d.poz1,
				"typ_dokumentu": d.poz2,
				"dokument": d.poz3,
			})

		return rows

	# ---------- CREW LIST ----------
	def build_crew_list(self):
		"""Crew List. Miejsce urodzenia, obywatelstwo i dane dokumentu tylko
		z uprawnieniem export_sensitive_data (K4)."""
		rows = []
		pelne = self.can_export_sensitive()

		qs = (
			Zgloszenie.objects
			.filter(
				rejs=self.rejs,
				status=Zgloszenie.STATUS_ZAKWALIFIKOWANY
			)
			.select_related("dane_dodatkowe", "wachta")
			.order_by("nazwisko", "imie")
		)

		for z in qs:
			row = {
				"family_name": z.nazwisko,
				"given_names": z.imie,
				"age": z.wiek_w_dniu(self.rejs.od),
				"date_of_birth": z.data_urodzenia,
				"rank": z.get_rola_display(),
				"sex": PLEC_CREW_LIST.get(z.plec, ""),
			}
			if pelne:
				d = getattr(z, "dane_dodatkowe", None)
				row.update({
					"place_of_birth": d.pos4 if d else "",
					"nationality": d.pos5 if d else "",
					"document_type": TYP_DOKUMENTU_CREW_LIST.get(d.poz2, d.poz2) if d else "",
					"document_number": d.poz3 if d else "",
					"document_expiry": d.pos6 if d else "",
				})
			rows.append(row)

		return rows
