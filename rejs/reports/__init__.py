from django.http import HttpResponse
from django.utils.text import slugify
from django.utils.timezone import localdate
from .builder import RaportRejsuBuilder
from .excel import ExcelExporter


def generate_rejs_report(rejs, user, klucz=None):
	builder = RaportRejsuBuilder(rejs, user, klucz)

	# ---------- NAZWA PLIKU ----------
	# nazwa pliku bez polskich znaków i cudzysłowów (W19)
	nazwa = slugify(rejs.nazwa.replace("ł", "l").replace("Ł", "L")) or f"rejs-{rejs.pk}"
	filename = f"raport_rejsu_{nazwa}_{localdate():%Y-%m-%d}.xlsx"

	# ---------- BUILDER ----------
	from rejs.uprawnienia import tylko_ksiegowy

	# księgowy: tylko wpłaty (bez danych o zdrowiu, adresów i Crew List)
	tylko_finanse = tylko_ksiegowy(user)
	zaloga = builder.build_zaloga() if not tylko_finanse else builder.build_finanse()
	wachty = builder.build_wachty() if not tylko_finanse else None
	wplaty = builder.build_wplaty()
	dane_wrazliwe = builder.build_dane_wrazliwe()
	crew_list = builder.build_crew_list()

	# ---------- EXCEL ----------
	exporter = ExcelExporter()

	if zaloga:
		exporter.add_zaloga(zaloga)

	if wachty:
		exporter.add_wachty(wachty)

	if wplaty:
		exporter.add_wplaty(wplaty)

	if dane_wrazliwe:
		exporter.add_dane_wrazliwe(dane_wrazliwe)

	if crew_list is not None and not tylko_finanse:
		exporter.add_crew_list(crew_list, builder.build_crew_list_naglowek())

	# ---------- RESPONSE ----------
	response = HttpResponse(
		content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
	)
	response["Content-Disposition"] = f'attachment; filename="{filename}"'

	exporter.wb.save(response)
	return response
