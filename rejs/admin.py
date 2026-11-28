import logging

from django import forms
from django.contrib import admin
from django.contrib.admin import widgets
from django.http import HttpResponse
from rejs.reports import generate_rejs_report
from django.db.models import Q

from . import dziennik
from .admin_system import MailInline, ZdarzenieInline  # noqa: F401  (rejestruje modele systemowe)
from .models import Dane_Dodatkowe, Ogloszenie, PlatnoscPayU, Rejs, Wachta, Wplata, Zgloszenie


logger = logging.getLogger(__name__)


@admin.action(description="Generuj raport Excel dla rejsu", permissions=["change"])
def generate_report(modeladmin, request, queryset):
	if queryset.count() != 1:
		modeladmin.message_user(
			request,
			"Wybierz dokładnie jeden rejs.",
			level="error"
		)
		return

	rejs = queryset.first()
	logger.info(
		"Raport rejsu %s (id %s) pobrał %s, dane wrażliwe: %s",
		rejs.nazwa, rejs.pk, request.user.get_username(),
		request.user.has_perm("rejs.export_sensitive_data"),
	)
	dziennik.zapisz(
		"eksport",
		f"Pobrano raport Excel rejsu „{rejs.nazwa}”"
		+ (" z danymi wrażliwymi" if request.user.has_perm("rejs.export_sensitive_data") else " bez danych wrażliwych"),
		obiekt=rejs, request=request,
	)
	return generate_rejs_report(rejs, request.user)


@admin.action(description="Anonimizuj wybrane zgłoszenia (RODO)", permissions=["delete"])
def anonimizuj(modeladmin, request, queryset):
	from rejs.management.commands.anonimizuj_dane import anonimizuj_zgloszenie

	n = 0
	for zgl in queryset.filter(zanonimizowano__isnull=True):
		anonimizuj_zgloszenie(zgl)
		n += 1
	logger.info("Anonimizacja %s zgłoszeń przez %s", n, request.user.get_username())
	dziennik.zapisz("akcja", f"Ręczna anonimizacja zgłoszeń: {n}", request=request)
	modeladmin.message_user(request, f"Zanonimizowano zgłoszeń: {n}.")


@admin.action(description="Wygeneruj nowy link do zgłoszenia (stary przestanie działać)", permissions=["change"])
def nowy_link(modeladmin, request, queryset):
	import uuid

	n = 0
	for zgl in queryset:
		# update(): bez sygnałów, więc bez maili; nowy link trzeba przekazać osobie
		Zgloszenie.objects.filter(pk=zgl.pk).update(token=uuid.uuid4())
		dziennik.zapisz("akcja", f"Nowy link do zgłoszenia „{zgl}” (stary przestał działać)", obiekt=zgl, request=request)
		n += 1
	logger.info("Nowe linki do %s zgłoszeń wygenerował %s", n, request.user.get_username())
	modeladmin.message_user(
		request,
		f"Wygenerowano nowe linki: {n}. Stare linki nie działają; nowy link widać przy zgłoszeniu (przycisk „Zobacz na stronie”).",
	)


@admin.action(description="Wyślij ponownie mail z potwierdzeniem zgłoszenia", permissions=["change"])
def wyslij_ponownie_potwierdzenie(modeladmin, request, queryset):
	from .signals import wyslij_potwierdzenie_zgloszenia

	wyslane = nieudane = 0
	for zgl in queryset.filter(zanonimizowano__isnull=True).select_related("rejs"):
		if wyslij_potwierdzenie_zgloszenia(zgl):
			wyslane += 1
		else:
			nieudane += 1
	logger.info(
		"Ponowna wysyłka potwierdzeń przez %s: wysłane %s, nieudane %s",
		request.user.get_username(), wyslane, nieudane,
	)
	if wyslane:
		modeladmin.message_user(request, f"Wysłano maile z potwierdzeniem: {wyslane}.")
	if nieudane:
		modeladmin.message_user(
			request,
			f"Nie udało się wysłać maili: {nieudane}. Sprawdź serwer poczty (szczegóły w logu) i spróbuj ponownie.",
			level="error",
		)
	if not wyslane and not nieudane:
		modeladmin.message_user(request, "Brak zgłoszeń do wysłania (zanonimizowane są pomijane).", level="warning")


class MailPotwierdzeniaFilter(admin.SimpleListFilter):
	title = "mail z potwierdzeniem"
	parameter_name = "mail_potwierdzenia"

	def lookups(self, request, model_admin):
		return (("nie", "nie wysłany"), ("tak", "wysłany"))

	def queryset(self, request, queryset):
		if self.value() == "nie":
			return queryset.filter(mail_potwierdzenia_wyslany=False)
		if self.value() == "tak":
			return queryset.filter(mail_potwierdzenia_wyslany=True)
		return queryset


class OgloszenieInline(admin.StackedInline):
	model = Ogloszenie
	extra = 0
	fields = ("tytul", "text")


class WachtaForm(forms.ModelForm):
	czlonkowie = forms.ModelMultipleChoiceField(
		Zgloszenie.objects.none(),
		required=False,
		widget=widgets.FilteredSelectMultiple("Członkowie", is_stacked=False),
	)

	class Meta:
		model = Wachta
		fields = "__all__"

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)

		if self.instance and self.instance.pk:
			rejs_id = self.instance.rejs_id
			self.fields["czlonkowie"].initial = list(self.instance.czlonkowie.all())
		else:
			rejs_id = self.initial.get("rejs") or (self.data.get("rejs") if self.data else None)
			if isinstance(rejs_id, Rejs):
				rejs_id = rejs_id.pk
		if rejs_id:
			# Na liście muszą być też obecni członkowie, inaczej przeglądarka ich
			# nie odeśle i zapis odpina wszystkich (K3).
			kto = Q(wachta__isnull=True)
			if self.instance and self.instance.pk:
				kto |= Q(wachta=self.instance)
			try:
				self.fields["czlonkowie"].queryset = Zgloszenie.objects.filter(
					Q(rejs_id=rejs_id) & kto
				)
			except (ValueError, TypeError):
				self.fields["czlonkowie"].queryset = Zgloszenie.objects.none()

	def clean(self):
		cleaned = super().clean()
		rejs = cleaned.get("rejs") or getattr(self.instance, "rejs", None)
		for zg in cleaned.get("czlonkowie") or []:
			if rejs is not None and zg.rejs_id != rejs.pk:
				raise forms.ValidationError(f"Zgłoszenie {zg} nie należy do rejsu {rejs}.")
		return cleaned

	def _save_m2m(self):
		super()._save_m2m()
		if "czlonkowie" not in self.cleaned_data:
			return
		selected = set(self.cleaned_data.get("czlonkowie") or [])
		current = set(Zgloszenie.objects.filter(wachta=self.instance))
		# zmieniamy tylko różnicę, żeby nie wysyłać ponownie maili o wachcie
		for zg in current - selected:
			zg.wachta = None
			zg.save(update_fields=["wachta"])
		for zg in selected - current:
			zg.wachta = self.instance
			zg.save(update_fields=["wachta"])


@admin.register(Wachta)
class WachtaAdmin(admin.ModelAdmin):
	form = WachtaForm
	list_display = ("nazwa", "rejs")
	list_filter = ("rejs",)


class WachtaInline(admin.TabularInline):
	# Na stronie rejsu tylko nazwa wachty; członków przydziela się na stronie
	# wachty (link „zmień”) albo polem „wachta” w zgłoszeniu.
	model = Wachta
	fields = ("nazwa",)
	extra = 0
	show_change_link = True


class WplataInlineForm(forms.ModelForm):
	class Meta:
		model = Wplata
		fields = ("kwota", "rodzaj", "opis")

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		if self.instance.pk and self.instance.rodzaj == Wplata.RODZAJ_PAYU:
			# wpłat z PayU nie poprawia się ręcznie (W7)
			for f in self.fields.values():
				f.disabled = True
		else:
			self.fields["rodzaj"].choices = [
				c for c in self.fields["rodzaj"].choices if c[0] != Wplata.RODZAJ_PAYU
			]


class WplataInline(admin.TabularInline):
	model = Wplata
	form = WplataInlineForm
	extra = 0
	fields = ("kwota", "rodzaj", "opis", "data")
	readonly_fields = ["data"]
	ordering = ["data"]
	# dowodów wpłat się nie usuwa (W13); pomyłkę koryguje się zwrotem
	can_delete = False


class PlatnoscPayUInline(admin.TabularInline):
	model = PlatnoscPayU
	extra = 0
	fields = ("utworzona", "typ", "kwota", "status", "payu_order_id")
	readonly_fields = fields
	can_delete = False

	def has_add_permission(self, request, obj=None):
		return False


class ZgloszenieInline(admin.TabularInline):
	model = Zgloszenie
	extra = 0
	fields = ("imie", "nazwisko", "email", "telefon", "status", "rola", "wachta")
	show_change_link = True


@admin.register(Rejs)
class RejsyAdmin(admin.ModelAdmin):
	list_display = ["nazwa", "od", "do", "start", "koniec"]
	actions = [generate_report]
	inlines = [ZgloszenieInline, WachtaInline, OgloszenieInline]


@admin.register(Zgloszenie)
class ZgloszenieAdmin(admin.ModelAdmin):
	# Bez tokenu (klucz do strony uczestnika), statusu wzroku (dane o zdrowiu),
	# adresu i daty urodzenia (K4).
	list_display = (
		"imie", "nazwisko", "email", "telefon", "rejs", "status", "rola", "wachta",
		"data_zgloszenia", "mail_potwierdzenia",
	)
	list_filter = ("rejs", "status", MailPotwierdzeniaFilter)
	search_fields = ("imie", "nazwisko", "email", "telefon")
	actions = [wyslij_ponownie_potwierdzenie, nowy_link, anonimizuj]
	readonly_fields = (
		"rejs_cena", "do_zaplaty", "suma_wplat", "data_zgloszenia",
		"mail_potwierdzenia_wyslany", "mail_potwierdzenia_proba",
		"rodo", "zgoda_dane_zdrowotne", "data_zgod", "zanonimizowano",
	)
	inlines = [WplataInline, PlatnoscPayUInline, MailInline, ZdarzenieInline]
	fieldsets = (
		(
			"Dane zgłoszenia",
			{
				"fields": (
					"rejs",
					"status",
					"rola",
					"wachta",
					"imie",
					"nazwisko",
					"email",
					"telefon",
					"data_urodzenia",
					"plec",
					"adres",
					"kod_pocztowy",
					"miejscowosc",
					"wzrok",
					"obecnosc",
					"rozmiar_koszulki",
					"uwagi",
					"data_zgloszenia",
				)
			},
		),
		(
			"Mail z potwierdzeniem",
			{"fields": ("mail_potwierdzenia_wyslany", "mail_potwierdzenia_proba")},
		),
		(
			"Zgody (RODO)",
			{"fields": ("rodo", "zgoda_dane_zdrowotne", "data_zgod", "zanonimizowano")},
		),
		(
			"Rozliczenie",
			{"fields": ("rejs_cena", "suma_wplat", "do_zaplaty")},
		),
	)

	@admin.display(description="mail z potwierdzeniem", ordering="mail_potwierdzenia_wyslany")
	def mail_potwierdzenia(self, obj):
		# tekst zamiast samej ikony, żeby nie polegać na kolorze i obrazku
		return "wysłany" if obj.mail_potwierdzenia_wyslany else "NIE WYSŁANY"

@admin.register(Dane_Dodatkowe)
class Dane_DodatkoweAdmin(admin.ModelAdmin):
	"""Pełne PESEL i dane dokumentu tylko z uprawnieniem export_sensitive_data."""

	PELNE = ("zgloszenie", "poz1", "poz2", "poz3", "pos6", "pos4", "pos5")
	MASKOWANE = ("zgloszenie", "pesel_maskowany", "poz2", "dokument_maskowany", "pos6")

	list_display = ("zgloszenie", "pesel_maskowany", "poz2", "dokument_maskowany")
	list_select_related = ("zgloszenie",)

	@admin.display(description="PESEL")
	def pesel_maskowany(self, obj):
		return obj.masked_pesel

	@admin.display(description="numer dokumentu")
	def dokument_maskowany(self, obj):
		return obj.masked_dokument

	def _pelny_dostep(self, request):
		return request.user.has_perm("rejs.export_sensitive_data")

	def get_fields(self, request, obj=None):
		return self.PELNE if self._pelny_dostep(request) else self.MASKOWANE

	def get_readonly_fields(self, request, obj=None):
		if self._pelny_dostep(request):
			return ()
		return self.MASKOWANE

	def change_view(self, request, object_id, form_url="", extra_context=None):
		if request.method == "GET" and self._pelny_dostep(request):
			obj = self.get_object(request, object_id)
			if obj is not None:
				dziennik.zapisz("dane_wrazliwe", f"Podgląd pełnych danych wrażliwych: {obj.zgloszenie}", obiekt=obj, request=request)
		return super().change_view(request, object_id, form_url, extra_context)


@admin.register(Wplata)
class WplataAdmin(admin.ModelAdmin):
	list_display = ("data", "zgloszenie", "rejs", "rodzaj", "kwota", "opis")
	list_filter = ("rodzaj", "zgloszenie__rejs")
	search_fields = ("zgloszenie__nazwisko", "zgloszenie__imie", "zrodlo_id", "opis")
	list_select_related = ("zgloszenie__rejs",)
	readonly_fields = ("data", "zrodlo_id")
	date_hierarchy = "data"

	@admin.display(description="rejs", ordering="zgloszenie__rejs")
	def rejs(self, obj):
		return obj.zgloszenie.rejs

	def get_readonly_fields(self, request, obj=None):
		if obj is not None and obj.rodzaj == Wplata.RODZAJ_PAYU:
			return ("data", "zrodlo_id", "kwota", "rodzaj", "zgloszenie")
		return self.readonly_fields

	def has_delete_permission(self, request, obj=None):
		# dowody wpłat zostają (W13); pomyłkę koryguje się zwrotem
		return False


@admin.register(PlatnoscPayU)
class PlatnoscPayUAdmin(admin.ModelAdmin):
	"""Podgląd płatności PayU do uzgadniania z wyciągiem (tylko do odczytu)."""
	list_display = ("utworzona", "zgloszenie", "typ", "kwota", "status", "payu_order_id")
	list_filter = ("status", "typ", "zgloszenie__rejs")
	search_fields = ("payu_order_id", "zgloszenie__nazwisko")
	date_hierarchy = "utworzona"
	list_select_related = ("zgloszenie",)

	def get_readonly_fields(self, request, obj=None):
		return [f.name for f in PlatnoscPayU._meta.fields]

	def has_add_permission(self, request):
		return False

	def has_delete_permission(self, request, obj=None):
		return False
