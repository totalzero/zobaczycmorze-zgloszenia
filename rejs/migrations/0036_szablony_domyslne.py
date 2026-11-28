from django.db import migrations


def wgraj(apps, schema_editor):
	from rejs.szablony_domyslne import DOMYSLNE

	SzablonMaila = apps.get_model("rejs", "SzablonMaila")
	for kod, (temat, tresc) in DOMYSLNE.items():
		SzablonMaila.objects.get_or_create(kod=kod, defaults={"temat": temat, "tresc": tresc})
	Ustawienia = apps.get_model("rejs", "Ustawienia")
	Ustawienia.objects.get_or_create(pk=1)


class Migration(migrations.Migration):
	dependencies = [("rejs", "0035_dziennik_maile_ustawienia")]
	operations = [migrations.RunPython(wgraj, migrations.RunPython.noop)]
