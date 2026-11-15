import datetime

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side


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
			for col, val in enumerate(["Imię", "Nazwisko", "Rola"], start=1):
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

	# ---------- CREW LIST ----------
	def add_crew_list(self, rows):
		ws = self.wb.create_sheet("Crew List")

		thin = Side(style="thin")
		border = Border(left=thin, right=thin, top=thin, bottom=thin)

		def style_cell(cell, bold=False, center=False, wrap=False):
			cell.border = border
			cell.font = Font(bold=bold)
			cell.alignment = Alignment(
				horizontal="center" if center else "left",
				vertical="center",
				wrap_text=wrap
			)

		widths = {
			"A": 4,
			"B": 18,
			"C": 18,
			"D": 6,
			"E": 14,
			"F": 20,
			"G": 16,
			"H": 20,
			"I": 18,
			"J": 20,
			"K": 14,
			"L": 6,
		}
		for col, w in widths.items():
			ws.column_dimensions[col].width = w

		ws.merge_cells("E1:G1")
		ws["E1"] = "CREW LIST"
		ws["E1"].font = Font(bold=True)
		ws["E1"].alignment = Alignment(horizontal="center")

		ws["L2"] = "Page No."
		ws["L3"] = 1

		kolumny = [
			("No.", None),
			("Family name", "family_name"),
			("Given names", "given_names"),
			("Age", "age"),
			("Date of birth", "date_of_birth"),
			("Place of birth", "place_of_birth"),
			("Nationality", "nationality"),
			("Capacity or rank", "rank"),
			("Type of identity document", "document_type"),
			("Number of identity document", "document_number"),
			("Expiry date of identity document", "document_expiry"),
			("Sex", "sex"),
		]
		# kolumny wrażliwe są tylko wtedy, gdy builder je dostarczył
		klucze = set(rows[0].keys()) if rows else set()
		kolumny = [(n, k) for n, k in kolumny if k is None or k in klucze or k in (
			"family_name", "given_names", "age", "date_of_birth", "rank", "sex")]

		start_row = 8
		for col, (header, _) in enumerate(kolumny, start=1):
			cell = ws.cell(row=start_row, column=col)
			cell.value = header
			style_cell(cell, bold=True, center=True, wrap=True)

		data_row = start_row + 1
		centrowane = {"No.", "Age", "Sex"}

		for idx, r in enumerate(rows, start=1):
			for col, (header, klucz) in enumerate(kolumny, start=1):
				if klucz is None:
					val = idx
				else:
					val = r.get(klucz, "")
					if hasattr(val, "strftime"):
						val = val.strftime("%d.%m.%Y")
				cell = ws.cell(row=data_row, column=col)
				wpisz(cell, val)
				style_cell(cell, center=header in centrowane)

			data_row += 1

		max_col = len(kolumny)
		for row in ws.iter_rows(
			min_row=start_row,
			max_row=data_row - 1,
			min_col=1,
			max_col=max_col
		):
			for cell in row:
				cell.border = border