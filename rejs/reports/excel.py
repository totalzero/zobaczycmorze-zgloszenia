from openpyxl import Workbook
from openpyxl.styles import Font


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

			# indeks kolumny "data urodzenia"
			dob_index = headers.index("data urodzenia") + 1
			wiek_index = headers.index("wiek") + 1

			for col_idx, val in enumerate(values, start=1):
				cell = ws.cell(row=row_idx, column=col_idx)

				# FORMUŁA WIEKU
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