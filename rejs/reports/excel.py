from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side


def bezpieczna_wartosc(val):
	"""Na razie bez zmian; zabezpieczenie przed formułami w poprawce W10."""
	return val


class ExcelExporter:
	def __init__(self, filename):
		self.wb = Workbook()
		self.filename = filename

	def save(self):
		self.wb.save(self.filename)

	# ---------- ZAŁOGA ----------
	def add_zaloga(self, rows):
		ws = self.wb.active
		ws.title = "Załoga"

		if not rows:
			return

		headers = list(rows[0].keys())
		ws.append(headers)

		for cell in ws[1]:
			cell.font = Font(bold=True)

		for row_idx, r in enumerate(rows, start=2):
			values = list(r.values())

			dob_index = headers.index("data urodzenia") + 1
			wiek_index = headers.index("wiek") + 1

			for col_idx, val in enumerate(values, start=1):
				cell = ws.cell(row=row_idx, column=col_idx)

				# --- FORMUŁA WIEKU ---
				if col_idx == wiek_index:
					col_letter = ws.cell(row=1, column=dob_index).column_letter
					cell.value = f'=DATEDIF({col_letter}{row_idx},TODAY(),"Y")'
				else:
					cell.value = val

	# ---------- WACHTY ----------
	def add_wachty(self, wachty):
		ws = self.wb.create_sheet("Wachty")

		for w in wachty:
			ws.append([f"Wachta: {w['nazwa']}"])
			ws.append(["Imię", "Nazwisko", "Rola"])

			for c in w["czlonkowie"]:
				ws.append([c["imie"], c["nazwisko"], c["rola"]])

			ws.append([])

	# ---------- WPŁATY ----------
	def add_wplaty(self, rows):
		ws = self.wb.create_sheet("Wpłaty")

		if not rows:
			return

		headers = rows[0].keys()
		ws.append(list(headers))

		for cell in ws[1]:
			cell.font = Font(bold=True)

		for r in rows:
			ws.append(list(r.values()))

	# ---------- DANE WRAŻLIWE ----------
	def add_dane_wrazliwe(self, rows):
		if not rows:
			return

		ws = self.wb.create_sheet("Dane wrażliwe")

		headers = rows[0].keys()
		ws.append(list(headers))

		for cell in ws[1]:
			cell.font = Font(bold=True)

		for r in rows:
			ws.append(list(r.values()))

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
				cell.value = bezpieczna_wartosc(val)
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