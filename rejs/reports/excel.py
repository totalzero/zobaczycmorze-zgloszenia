import datetime

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter


NIEBEZPIECZNE_POCZATKI = ("=", "+", "-", "@", "\t", "\r", "\n", "|", "%")


def bezpieczna_wartosc(val):
	"""Tekst od użytkownika zaczynający się od znaku formuły dostaje apostrof
	na początku, więc Excel/LibreOffice traktują go jako tekst (W10)."""
	if isinstance(val, str) and val.startswith(NIEBEZPIECZNE_POCZATKI):
		return "'" + val
	return val


def wpisz(cell, val):
	cell.value = bezpieczna_wartosc(val)
	if isinstance(val, str):
		cell.data_type = "s"
	elif isinstance(val, datetime.datetime):
		cell.number_format = "DD.MM.YYYY HH:MM"
	elif isinstance(val, datetime.date):
		cell.number_format = "DD.MM.YYYY"


class ExcelExporter:
	def __init__(self):
		self.wb = Workbook()

	def _tabela(self, ws, rows):
		headers = list(rows[0].keys())
		ws.append(headers)
		for cell in ws[1]:
			cell.font = Font(bold=True)
		for row_idx, r in enumerate(rows, start=2):
			for col_idx, val in enumerate(r.values(), start=1):
				wpisz(ws.cell(row=row_idx, column=col_idx), val)
		ws.freeze_panes = "A2"

	# ---------- ZAŁOGA ----------
	def add_zaloga(self, rows):
		ws = self.wb.active
		ws.title = "Załoga"
		if rows:
			self._tabela(ws, rows)

	# ---------- WACHTY ----------
	def add_wachty(self, wachty):
		ws = self.wb.create_sheet("Wachty")
		row = 1
		for w in wachty:
			wpisz(ws.cell(row=row, column=1), f"Wachta: {w['nazwa']}")
			ws.cell(row=row, column=1).font = Font(bold=True)
			row += 1
			for col, val in enumerate(["Imię", "Nazwisko", "Stanowisko"], start=1):
				ws.cell(row=row, column=col, value=val).font = Font(bold=True)
			row += 1
			for c in w["czlonkowie"]:
				for col, val in enumerate([c["imie"], c["nazwisko"], c["rola"]], start=1):
					wpisz(ws.cell(row=row, column=col), val)
				row += 1
			row += 1

	# ---------- WPŁATY ----------
	def add_wplaty(self, rows):
		ws = self.wb.create_sheet("Wpłaty")
		if rows:
			self._tabela(ws, rows)

	# ---------- DANE WRAŻLIWE ----------
	def add_dane_wrazliwe(self, rows):
		if not rows:
			return
		ws = self.wb.create_sheet("Dane wrażliwe")
		self._tabela(ws, rows)

	# ---------- CREW LIST (IMO FAL Form 5) ----------
	def add_crew_list(self, rows, naglowek=None):
		ws = self.wb.create_sheet("Crew List")
		naglowek = naglowek or {}

		thin = Side(style="thin")
		border = Border(left=thin, right=thin, top=thin, bottom=thin)

		def styl(cell, bold=False, center=False, wrap=True):
			cell.border = border
			cell.font = Font(bold=bold)
			cell.alignment = Alignment(horizontal="center" if center else "left", vertical="center", wrap_text=wrap)

		kolumny = [
			("No.", None),
			("Family name", "family_name"),
			("Given names", "given_names"),
			("Rank or rating", "rank"),
			("Nationality", "nationality"),
			("Date of birth", "date_of_birth"),
			("Place of birth", "place_of_birth"),
			("Gender", "sex"),
			("Nature of identity document", "document_type"),
			("Number of identity document", "document_number"),
			("Issuing State of identity document", "issuing_state"),
			("Expiry date of identity document", "document_expiry"),
		]
		zawsze = {"family_name", "given_names", "rank", "date_of_birth", "sex"}
		# kolumny wrażliwe są tylko wtedy, gdy builder je dostarczył
		klucze = set(rows[0].keys()) if rows else set()
		kolumny = [(n, k) for n, k in kolumny if k is None or k in zawsze or k in klucze]
		ostatnia = get_column_letter(len(kolumny))

		szerokosci = {"No.": 5, "Gender": 8}
		for col, (nazwa, _) in enumerate(kolumny, start=1):
			ws.column_dimensions[get_column_letter(col)].width = szerokosci.get(nazwa, 18)

		ws.merge_cells(f"A1:{ostatnia}1")
		ws["A1"] = "CREW LIST"
		ws["A1"].font = Font(bold=True, size=14)
		ws["A1"].alignment = Alignment(horizontal="center")

		def data(d):
			return d.strftime("%d.%m.%Y") if hasattr(d, "strftime") else (d or "")

		przyjazd = naglowek.get("arrival")
		pola = [
			(2, "1.1 Name of ship", naglowek.get("ship_name", ""), "1.2 IMO number", naglowek.get("imo", "")),
			(3, "1.3 Call sign", naglowek.get("call_sign", ""), "1.4 Voyage number", naglowek.get("voyage", "")),
			(4, "Arrival / Departure", "Arrival" if przyjazd else "Departure", "", ""),
			(5, "2. Port of arrival/departure", naglowek.get("port", ""), "3. Date of arrival/departure", data(naglowek.get("date"))),
			(6, "4. Flag State of ship", naglowek.get("flag", ""), "5. Last port of call", naglowek.get("last_port", "")),
		]
		for wiersz, et1, w1, et2, w2 in pola:
			ws.cell(row=wiersz, column=1, value=et1).font = Font(bold=True)
			ws.merge_cells(start_row=wiersz, start_column=1, end_row=wiersz, end_column=2)
			wpisz(ws.cell(row=wiersz, column=3), w1)
			ws.merge_cells(start_row=wiersz, start_column=3, end_row=wiersz, end_column=5)
			if et2:
				ws.cell(row=wiersz, column=6, value=et2).font = Font(bold=True)
				ws.merge_cells(start_row=wiersz, start_column=6, end_row=wiersz, end_column=7)
				wpisz(ws.cell(row=wiersz, column=8), w2)

		start_row = 8
		for col, (header, _) in enumerate(kolumny, start=1):
			cell = ws.cell(row=start_row, column=col, value=header)
			styl(cell, bold=True, center=True)
		ws.row_dimensions[start_row].height = 45

		data_row = start_row + 1
		for idx, r in enumerate(rows, start=1):
			for col, (header, klucz) in enumerate(kolumny, start=1):
				val = idx if klucz is None else r.get(klucz, "")
				if hasattr(val, "strftime"):
					val = val.strftime("%d.%m.%Y")
				cell = ws.cell(row=data_row, column=col)
				wpisz(cell, val)
				styl(cell, center=header in ("No.", "Gender"))
			data_row += 1

		podpis = data_row + 2
		ws.cell(row=podpis, column=1, value="14. Date and signature by master, authorized agent or officer").font = Font(bold=True)
		ws.merge_cells(start_row=podpis, start_column=1, end_row=podpis, end_column=5)
		ws.cell(row=podpis + 2, column=1, value="Date: ....................")
		ws.cell(row=podpis + 2, column=6, value="Signature: ..............................")

		# wydruk: poziomo, na szerokość strony, nagłówek tabeli na każdej
		# stronie, numer strony w stopce
		ws.page_setup.orientation = "landscape"
		ws.page_setup.fitToWidth = 1
		ws.page_setup.fitToHeight = 0
		ws.sheet_properties.pageSetUpPr.fitToPage = True
		ws.print_title_rows = f"{start_row}:{start_row}"
		ws.oddFooter.right.text = "Page &P of &N"
		ws.oddHeader.center.text = "IMO FAL Form 5 – Crew List"
