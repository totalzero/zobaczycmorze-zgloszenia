import logging
import uuid

from django import forms
from django.contrib import admin, messages
from django.contrib.admin import helpers, widgets
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User
from django.db.models import Case, Count, DecimalField, F, Q, Sum, Value, When
from django.db.models.functions import Coalesce
from django.shortcuts import render
from django.template import TemplateSyntaxError
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join

from rejs.reports import generate_rejs_report

from . import dziennik, poczta, uprawnienia
from .admin_system import MailInline, ZdarzenieInline
from .models import (
	Dane_Dodatkowe, Ogloszenie, PlatnoscPayU, Rejs, RejsArchiwalny, Stanowisko, SzablonMaila, Wachta, Wplata,
	Zgloszenie, opis_stanu_platnosci,
)

logger = logging.getLogger(__name__)

admin.site.site_header = "Zobaczyć Morze: zgłoszenia na rejsy"
admin.site.site_title = "Zobaczyć Morze"
admin.site.index_title = "Panel fundacji"


# ==============================================================================
# Zakres widocznych rejsów (role) i archiwum
# ==============================================================================

class ZakresRejsowMixin:
	"""Lista i obiekty tylko z rejsów widocznych dla konta (kapitan: swoje
	rejsy, podgląd archiwum: zakończone). Rejs w archiwum tylko do podglądu,
	chyba że konto ma rolę Administrator."""

	sciezka_rejsu = "rejs"
	archiwum_tylko_podglad = True

	def _rejs_obiektu(self, obj):
		for czesc in self.sciezka_rejsu.split("__"):
			obj = getattr(obj, czesc, None) if obj is not None else None
		return obj

	def get_queryset(self, request):
		qs = super().get_queryset(request)
		if uprawnienia.widzi_wszystkie_rejsy(request.user):
			return qs
		return qs.filter(**{f"{self.sciezka_rejsu}__in": uprawnienia.widoczne_rejsy(request.user)})

	def _zablokowany(self, request, obj):
		if obj is None or not self.archiwum_tylko_podglad:
			return False
		rejs = self._rejs_obiektu(obj)
		return rejs is not None and rejs.archiwalny and not uprawnienia.moze_edytowac_archiwum(request.user, rejs)

	def formfield_for_foreignkey(self, db_field, request, **kwargs):
		# kapitan przypina wachty, ogłoszenia i wpłaty tylko do swoich rejsów
		if not uprawnienia.widzi_wszystkie_rejsy(request.user):
			if db_field.name == "rejs" and "queryset" not in kwargs:
				kwargs["queryset"] = uprawnienia.widoczne_rejsy(request.user)
			elif db_field.name == "zgloszenie" and db_field.related_model is Zgloszenie and "queryset" not in kwargs:
				kwargs["queryset"] = Zgloszenie.objects.filter(rejs__in=uprawnienia.widoczne_rejsy(request.user))
		return super().formfield_for_foreignkey(db_field, request, **kwargs)

	def has_change_permission(self, request, obj=None):
		if self._zablokowany(request, obj):
			return False
		return super().has_change_permission(request, obj)

	def has_delete_permission(self, request, obj=None):
		if self._zablokowany(request, obj):
			return False
		return super().has_delete_permission(request, obj)


class OkresFilter(admin.SimpleListFilter):
	"""Bieżące rejsy domyślnie; archiwum osobno."""

	title = "okres"
	parameter_name = "okres"
	sciezka = "rejs__do"

	def lookups(self, request, model_admin):
		return (("biezace", "bieżące rejsy"), ("archiwum", "archiwum (rejsy zakończone)"), ("wszystkie", "wszystkie"))

	def value(self):
		return super().value() or "biezace"

	def choices(self, changelist):
		for kod, nazwa in self.lookup_choices:
			yield {
				"selected": self.value() == kod,
				"query_string": changelist.get_query_string({self.parameter_name: kod}),
				"display": nazwa,
			}

	def queryset(self, request, queryset):
		dzis = timezone.localdate()
		if self.value() == "biezace":
			return queryset.filter(**{f"{self.sciezka}__gte": dzis})
		if self.value() == "archiwum":
			return queryset.filter(**{f"{self.sciezka}__lt": dzis})
		return queryset


class OkresWplatFilter(OkresFilter):
	sciezka = "zgloszenie__rejs__do"


# ==============================================================================
# Akcje
# ==============================================================================

@admin.action(description="Generuj raport Excel dla rejsu", permissions=["view"])
def generate_report(modeladmin, request, queryset):
	if queryset.count() != 1:
		modeladmin.message_user(request, "Wybierz dokładnie jeden rejs.", level="error")
		return
	rejs = queryset.first()
	wrazliwe = uprawnienia.moze_dane_wrazliwe(request.user, rejs)
	logger.info("Raport rejsu %s (id %s) pobrał %s, dane wrażliwe: %s", rejs.nazwa, rejs.pk, request.user.get_username(), wrazliwe)
	dziennik.zapisz(
		"eksport",
		f"Pobrano raport Excel rejsu „{rejs.nazwa}”" + (" z danymi wrażliwymi" if wrazliwe else " bez danych wrażliwych"),
		obiekt=rejs, request=request,
	)
	from . import klucze

	klucz = klucze.klucz_rejsu(request, rejs)
	if wrazliwe and klucz is None and hasattr(rejs, "klucz"):
		modeladmin.message_user(request, "Dane wrażliwe są zaszyfrowane, a twoje konto nie ma do nich klucza (zaloguj się ponownie albo poproś głównego administratora). Raport bez danych wrażliwych.", level="warning")
	return generate_rejs_report(rejs, request.user, klucz)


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
	logger.info("Ponowna wysyłka potwierdzeń przez %s: wysłane %s, nieudane %s", request.user.get_username(), wyslane, nieudane)
	if wyslane:
		modeladmin.message_user(request, f"Wysłano maile z potwierdzeniem: {wyslane}.")
	if nieudane:
		modeladmin.message_user(
			request,
			f"Nie udało się wysłać maili: {nieudane}. Szczegóły błędu w „Maile wychodzące”; system ponowi wysyłkę sam.",
			level="error",
		)
	if not wyslane and not nieudane:
		modeladmin.message_user(request, "Brak zgłoszeń do wysłania (zanonimizowane są pomijane).", level="warning")


def _kolejkuj(modeladmin, request, zgloszenia, kod, opis, **kw):
	n = 0
	for zgl in zgloszenia:
		poczta.wyslij_do_zgloszenia(kod, zgl, natychmiast=False, **kw)
		n += 1
	dziennik.zapisz("mail", f"{opis}: {n} maili w kolejce", request=request)
	if n:
		modeladmin.message_user(request, f"{opis}: {n} maili w kolejce. Wyjdą w ciągu kilku minut; stan w „Maile wychodzące”.")
	else:
		modeladmin.message_user(request, f"{opis}: żadne z zaznaczonych zgłoszeń się nie kwalifikuje.", level="warning")


def _aktywne(queryset):
	return queryset.filter(zanonimizowano__isnull=True).exclude(status__in=Zgloszenie.STATUSY_NIEAKTYWNE).select_related("rejs", "stanowisko")


@admin.action(description="Ponaglenie mailem: brakująca zaliczka", permissions=["change"])
def ponaglenie_zaliczka(modeladmin, request, queryset):
	zgl = [z for z in _aktywne(queryset).exclude(status=Zgloszenie.STATUS_REZERWOWA) if z.brakujaca_zaliczka > 0]
	_kolejkuj(modeladmin, request, zgl, SzablonMaila.PONAGLENIE_ZALICZKA, "Ponaglenie o zaliczkę")


@admin.action(description="Ponaglenie mailem: dopłata (zakwalifikowani)", permissions=["change"])
def ponaglenie_doplata(modeladmin, request, queryset):
	zgl = [z for z in _aktywne(queryset).filter(status=Zgloszenie.STATUS_ZAKWALIFIKOWANY) if z.do_zaplaty > 0]
	_kolejkuj(modeladmin, request, zgl, SzablonMaila.PONAGLENIE_DOPLATA, "Ponaglenie o dopłatę")


@admin.action(description="Ponaglenie mailem: brakujące dane do Crew List", permissions=["change"])
def ponaglenie_dane(modeladmin, request, queryset):
	zgl = [z for z in _aktywne(queryset).filter(status=Zgloszenie.STATUS_ZAKWALIFIKOWANY) if z.brakujace_dane_crew_list()]
	_kolejkuj(modeladmin, request, zgl, SzablonMaila.PONAGLENIE_DANE, "Ponaglenie o dane")


class WiadomoscForm(forms.Form):
	temat = forms.CharField(max_length=200, label="Temat")
	tresc = forms.CharField(
		widget=forms.Textarea(attrs={"rows": 14, "cols": 90}), label="Treść",
		help_text="Można używać zmiennych, np. {{ imie }}, {{ rejs }}, {{ link }}, {{ do_zaplaty }}. Stopka dopisze się sama.",
	)

	def clean(self):
		cleaned = super().clean()
		for pole in ("temat", "tresc"):
			try:
				poczta.sprawdz_szablon(cleaned.get(pole) or "")
			except TemplateSyntaxError as e:
				self.add_error(pole, f"Błąd w zmiennych: {e}")
		return cleaned


@admin.action(description="Napisz mail do wybranych osób", permissions=["change"])
def mail_do_wybranych(modeladmin, request, queryset):
	adresaci = list(queryset.filter(zanonimizowano__isnull=True).select_related("rejs", "stanowisko"))
	if "wyslij" in request.POST:
		form = WiadomoscForm(request.POST)
		if form.is_valid():
			_kolejkuj(
				modeladmin, request, adresaci, None, f"Wiadomość „{form.cleaned_data['temat']}”",
				temat=form.cleaned_data["temat"], tresc=form.cleaned_data["tresc"],
			)
			return None
	else:
		form = WiadomoscForm()
	podglad = None
	if form.is_bound and form.is_valid() and adresaci:
		podglad = poczta.przygotuj(zmienne=poczta.zmienne_zgloszenia(adresaci[0]), temat=form.cleaned_data["temat"], tresc=form.cleaned_data["tresc"])
	return render(request, "admin/rejs/zgloszenie/mail_do_wybranych.html", {
		**modeladmin.admin_site.each_context(request),
		"title": "Mail do wybranych osób",
		"form": form,
		"adresaci": adresaci,
		"podglad": podglad,
		"zaznaczone": request.POST.getlist(helpers.ACTION_CHECKBOX_NAME),
		"opts": modeladmin.model._meta,
	})


# ==============================================================================
# Filtry zgłoszeń
# ==============================================================================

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


def z_suma_wplat(queryset):
	return queryset.annotate(
		_suma=Coalesce(
			Sum(Case(
				When(wplaty__rodzaj__in=["wplata", "payu"], then=F("wplaty__kwota")),
				When(wplaty__rodzaj="zwrot", then=-F("wplaty__kwota")),
				default=Value(0),
				output_field=DecimalField(max_digits=12, decimal_places=2),
			)),
			Value(0), output_field=DecimalField(max_digits=12, decimal_places=2),
		)
	)


class StanPlatnosciFilter(admin.SimpleListFilter):
	title = "stan płatności"
	parameter_name = "platnosci"

	def lookups(self, request, model_admin):
		return (
			("brak", "brak wpłat"), ("niepelna", "zaliczka niepełna"), ("zaliczka", "zaliczka wpłacona, bez całości"),
			("calosc", "opłacone w całości"), ("nadplata", "nadpłata"), ("niedoplata", "nieopłacone w całości"),
		)

	def queryset(self, request, queryset):
		v = self.value()
		if not v:
			return queryset
		qs = z_suma_wplat(queryset)
		warunki = {
			"brak": Q(_suma__lte=0),
			"niepelna": Q(_suma__gt=0, _suma__lt=F("rejs__zaliczka")),
			"zaliczka": Q(_suma__gte=F("rejs__zaliczka"), _suma__lt=F("rejs__cena")),
			"calosc": Q(_suma=F("rejs__cena")),
			"nadplata": Q(_suma__gt=F("rejs__cena")),
			"niedoplata": Q(_suma__lt=F("rejs__cena")),
		}
		return qs.filter(warunki[v])


class CrewListFilter(admin.SimpleListFilter):
	title = "dane do Crew List"
	parameter_name = "crew_list"

	def lookups(self, request, model_admin):
		return (("brak", "brak danych"), ("niepelne", "niepełne"), ("dokument", "dokument traci ważność przed końcem rejsu"), ("komplet", "komplet"))

	def queryset(self, request, queryset):
		v = self.value()
		if v == "brak":
			return queryset.filter(dane_dodatkowe__isnull=True)
		if v == "niepelne":
			return queryset.filter(dane_dodatkowe__kompletne=False)
		if v == "dokument":
			return queryset.filter(dane_dodatkowe__pos6__lt=F("rejs__do"))
		if v == "komplet":
			return queryset.filter(dane_dodatkowe__kompletne=True, dane_dodatkowe__pos6__gte=F("rejs__do"))
		return queryset


# ==============================================================================
# Wachty
# ==============================================================================

class WachtaForm(forms.ModelForm):
	czlonkowie = forms.ModelMultipleChoiceField(
		Zgloszenie.objects.none(),
		required=False,
		label="Członkowie",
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
				).exclude(status__in=Zgloszenie.STATUSY_NIEAKTYWNE)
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
class WachtaAdmin(ZakresRejsowMixin, admin.ModelAdmin):
	form = WachtaForm
	list_display = ("nazwa", "rejs")
	list_filter = (OkresFilter, "rejs")


class WachtaInline(admin.TabularInline):
	# Na stronie rejsu tylko nazwa wachty; członków przydziela się na stronie
	# wachty (link „zmień”) albo polem „wachta” w zgłoszeniu.
	model = Wachta
	fields = ("nazwa",)
	extra = 0
	show_change_link = True


class OgloszenieInline(admin.StackedInline):
	model = Ogloszenie
	extra = 0
	fields = ("tytul", "text")


@admin.register(Ogloszenie)
class OgloszenieAdmin(ZakresRejsowMixin, admin.ModelAdmin):
	list_display = ("tytul", "rejs", "data")
	list_filter = (OkresFilter, "rejs")
	fields = ("rejs", "tytul", "text")


# ==============================================================================
# Wpłaty
# ==============================================================================

class WplataInlineForm(forms.ModelForm):
	class Meta:
		model = Wplata
		fields = ("kwota", "rodzaj", "data", "opis")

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
	fields = ("kwota", "rodzaj", "data", "opis", "wprowadzono")
	readonly_fields = ["wprowadzono"]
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


@admin.register(Wplata)
class WplataAdmin(ZakresRejsowMixin, admin.ModelAdmin):
	sciezka_rejsu = "zgloszenie__rejs"
	# wpłaty i zwroty po rejsie muszą dać się zapisać także w archiwum
	archiwum_tylko_podglad = False
	list_display = ("data", "zgloszenie", "rejs", "rodzaj", "kwota", "opis", "wprowadzono")
	list_filter = (OkresWplatFilter, "rodzaj", "zgloszenie__rejs", ("data", admin.DateFieldListFilter))
	search_fields = ("zgloszenie__nazwisko", "zgloszenie__imie", "zgloszenie__email", "zrodlo_id", "opis")
	list_select_related = ("zgloszenie__rejs",)
	readonly_fields = ("wprowadzono", "zrodlo_id")
	autocomplete_fields = ("zgloszenie",)

	@admin.display(description="rejs", ordering="zgloszenie__rejs")
	def rejs(self, obj):
		return obj.zgloszenie.rejs

	def get_readonly_fields(self, request, obj=None):
		if obj is not None and obj.rodzaj == Wplata.RODZAJ_PAYU:
			return ("data", "zrodlo_id", "kwota", "rodzaj", "zgloszenie", "wprowadzono")
		return self.readonly_fields

	def formfield_for_choice_field(self, db_field, request, **kwargs):
		if db_field.name == "rodzaj":
			kwargs["choices"] = [c for c in db_field.choices if c[0] != Wplata.RODZAJ_PAYU]
		return super().formfield_for_choice_field(db_field, request, **kwargs)

	def has_delete_permission(self, request, obj=None):
		# dowody wpłat zostają (W13); pomyłkę koryguje się zwrotem
		return False


@admin.register(PlatnoscPayU)
class PlatnoscPayUAdmin(ZakresRejsowMixin, admin.ModelAdmin):
	"""Podgląd płatności PayU do uzgadniania z wyciągiem (tylko do odczytu)."""
	sciezka_rejsu = "zgloszenie__rejs"
	list_display = ("utworzona", "zgloszenie", "typ", "kwota", "status", "payu_order_id")
	list_filter = ("status", "typ", "zgloszenie__rejs", ("utworzona", admin.DateFieldListFilter))
	search_fields = ("payu_order_id", "zgloszenie__nazwisko")
	list_select_related = ("zgloszenie",)

	def get_readonly_fields(self, request, obj=None):
		return [f.name for f in PlatnoscPayU._meta.fields]

	def has_add_permission(self, request):
		return False

	def has_delete_permission(self, request, obj=None):
		return False


# ==============================================================================
# Rejsy
# ==============================================================================

class ZgloszenieInline(admin.TabularInline):
	model = Zgloszenie
	extra = 0
	fields = ("imie", "nazwisko", "email", "telefon", "status", "stanowisko", "wachta")
	show_change_link = True

	def has_add_permission(self, request, obj=None):
		return False


class ZgloszenieInlineArchiwum(admin.TabularInline):
	model = Zgloszenie
	extra = 0
	fields = ("imie", "nazwisko", "status", "stanowisko", "wachta")
	readonly_fields = fields
	show_change_link = True
	can_delete = False

	def has_add_permission(self, request, obj=None):
		return False

	def has_change_permission(self, request, obj=None):
		return False


class RejsForm(forms.ModelForm):
	class Meta:
		model = Rejs
		fields = "__all__"

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		if "kapitanowie" in self.fields:
			self.fields["kapitanowie"].queryset = User.objects.filter(
				Q(groups__name=uprawnienia.KAPITAN) | Q(is_superuser=True), is_active=True
			).distinct().order_by("username")


POLA_CREW_LIST = (
	"statek_nazwa", "statek_imo", "statek_sygnal", "statek_bandera", "numer_podrozy",
	"crew_list_kierunek", "crew_list_port", "crew_list_data", "crew_list_ostatni_port",
)


class RejsAdminBazowy(ZakresRejsowMixin, admin.ModelAdmin):
	sciezka_rejsu = ""
	form = RejsForm
	list_display = ["nazwa", "od", "do", "start", "koniec", "miejsca", "kapitan"]
	actions = [generate_report]
	filter_horizontal = ("kapitanowie",)
	fieldsets = (
		("Rejs", {"fields": ("nazwa", "od", "do", "start", "koniec", "cena", "zaliczka", "opis")}),
		("Zapisy", {"fields": ("aktywna_rekrutacja", "termin_zapisow", "limit_miejsc")}),
		("Kapitan", {"fields": ("kapitanowie",)}),
		("Crew List: dane statku i podróży (IMO FAL Form 5)", {"fields": POLA_CREW_LIST}),
		("Podsumowanie", {"fields": ("podsumowanie",)}),
	)

	def save_related(self, request, form, formsets, change):
		super().save_related(request, form, formsets, change)
		from . import klucze

		if not change and uprawnienia.KAPITAN in uprawnienia.role(request.user):
			# kapitan, który zakłada rejs, zostaje jego kapitanem
			form.instance.kapitanowie.add(request.user)

		if not klucze.wlaczone():
			return
		rejs = form.instance
		if not hasattr(rejs, "klucz"):
			rejs.refresh_from_db()
		for _, user in klucze.uzupelnij_dostepy(request, [rejs]):
			messages.warning(
				request,
				f"Konto {user.get_username()} nie ma jeszcze dostępu do zaszyfrowanych danych tego rejsu. "
				"Dostanie go automatycznie, gdy zaloguje się główny administrator.",
			)
		bez_klucza = rejs.kapitanowie.filter(klucz_zm__isnull=True)
		for user in bez_klucza:
			messages.warning(request, f"Konto {user.get_username()} nie logowało się jeszcze; dostęp do zaszyfrowanych danych dostanie po pierwszym zalogowaniu i zalogowaniu głównego administratora.")

	def _rejs_obiektu(self, obj):
		return obj

	def get_queryset(self, request):
		qs = admin.ModelAdmin.get_queryset(self, request).prefetch_related("kapitanowie")
		if not uprawnienia.widzi_wszystkie_rejsy(request.user):
			qs = qs.filter(pk__in=uprawnienia.widoczne_rejsy(request.user).values("pk"))
		return qs

	@admin.display(description="miejsca")
	def miejsca(self, obj):
		zajete = obj.zajete_miejsca()
		return f"{zajete} z {obj.limit_miejsc}" if obj.limit_miejsc else f"{zajete} (bez limitu)"

	@admin.display(description="kapitan")
	def kapitan(self, obj):
		return ", ".join(u.get_full_name() or u.get_username() for u in obj.kapitanowie.all()) or "brak"

	@admin.display(description="podsumowanie rejsu")
	def podsumowanie(self, obj):
		if not obj or not obj.pk:
			return "Pojawi się po zapisaniu rejsu."
		zgl = obj.zgloszenia.filter(zanonimizowano__isnull=True)
		statusy = dict(zgl.values_list("status").annotate(n=Count("id")))
		nazwy = dict(Zgloszenie.statusy)
		wiersze = [(nazwy.get(s, s), n) for s, n in statusy.items()]
		wiersze.append(("razem zgłoszeń", sum(statusy.values())))
		if obj.limit_miejsc:
			wiersze.append(("limit miejsc / wolne", f"{obj.limit_miejsc} / {obj.wolne_miejsca}"))
		zakw = list(z_suma_wplat(zgl.filter(status=Zgloszenie.STATUS_ZAKWALIFIKOWANY)).select_related("dane_dodatkowe"))
		suma = sum((z._suma for z in z_suma_wplat(zgl)), 0)
		oczekiwane = obj.cena * len(zakw)
		wplacone_zakw = sum((z._suma for z in zakw), 0)
		wiersze += [
			("wpłaty razem (wszystkie zgłoszenia, po zwrotach)", f"{poczta.kwota(suma)} zł"),
			("zakwalifikowani: należność", f"{poczta.kwota(oczekiwane)} zł"),
			("zakwalifikowani: wpłacono", f"{poczta.kwota(wplacone_zakw)} zł"),
			("zakwalifikowani: brakuje", f"{poczta.kwota(max(oczekiwane - wplacone_zakw, 0))} zł"),
			("zakwalifikowani bez pełnej wpłaty", sum(1 for z in zakw if z._suma < obj.cena)),
			("zakwalifikowani z kompletem danych do Crew List", sum(1 for z in zakw if not z.brakujace_dane_crew_list())),
		]
		koszulki = dict(zgl.filter(status=Zgloszenie.STATUS_ZAKWALIFIKOWANY).values_list("rozmiar_koszulki").annotate(n=Count("id")))
		if koszulki:
			wiersze.append(("koszulki (zakwalifikowani)", ", ".join(f"{k}: {n}" for k, n in sorted(koszulki.items()))))
		stan = dict(zgl.filter(status=Zgloszenie.STATUS_ZAKWALIFIKOWANY).values_list("stanowisko__nazwa").annotate(n=Count("id")))
		if stan:
			wiersze.append(("stanowiska (zakwalifikowani)", ", ".join(f"{k or 'brak'}: {n}" for k, n in stan.items())))
		return format_html("<dl>{}</dl>", format_html_join("", "<dt><strong>{}</strong></dt><dd>{}</dd>", wiersze))

	def get_readonly_fields(self, request, obj=None):
		ro = ["podsumowanie"]
		if not uprawnienia.ma_role(request.user, uprawnienia.ADMINISTRATOR, uprawnienia.KOORDYNATOR) and not uprawnienia.widzi_wszystkie_rejsy(request.user):
			if uprawnienia.KAPITAN in uprawnienia.role(request.user) and (obj is None or obj.kapitanowie.filter(pk=request.user.pk).exists()):
				# kapitan zakłada i zmienia swoje rejsy, ale nie listę kapitanów
				return ro + ["kapitanowie"]
			ro += [f.name for f in Rejs._meta.fields if f.name not in POLA_CREW_LIST and f.name != "id"] + ["kapitanowie"]
		elif not uprawnienia.jest_administratorem(request.user) and not request.user.has_perm("rejs.change_rejs"):
			ro += ["kapitanowie"]
		return ro

	def get_inlines(self, request, obj):
		if uprawnienia.tylko_ksiegowy(request.user):
			return []
		if obj is not None and obj.archiwalny:
			return [ZgloszenieInlineArchiwum, WachtaInline, OgloszenieInline]
		return [ZgloszenieInline, WachtaInline, OgloszenieInline]


@admin.register(Rejs)
class RejsyAdmin(RejsAdminBazowy):
	"""Rejsy bieżące (do daty zakończenia)."""

	def get_queryset(self, request):
		return super().get_queryset(request).filter(do__gte=timezone.localdate())


@admin.register(RejsArchiwalny)
class RejsArchiwalnyAdmin(RejsAdminBazowy):
	"""Rejsy zakończone: tylko podgląd (zmiany: Administrator, kapitan swoich)."""

	list_display = ["nazwa", "od", "do", "start", "koniec", "kapitan"]

	def get_queryset(self, request):
		return super().get_queryset(request).filter(do__lt=timezone.localdate())

	def has_add_permission(self, request):
		return False

	def has_change_permission(self, request, obj=None):
		if obj is None:
			return uprawnienia.jest_administratorem(request.user) or uprawnienia.KAPITAN in uprawnienia.role(request.user)
		return uprawnienia.moze_edytowac_archiwum(request.user, obj)

	def has_delete_permission(self, request, obj=None):
		return False

	def get_inlines(self, request, obj):
		if uprawnienia.tylko_ksiegowy(request.user):
			return []
		return [ZgloszenieInlineArchiwum]


# ==============================================================================
# Zgłoszenia
# ==============================================================================

@admin.register(Zgloszenie)
class ZgloszenieAdmin(ZakresRejsowMixin, admin.ModelAdmin):
	# Bez tokenu (klucz do strony uczestnika), statusu wzroku (dane o zdrowiu),
	# adresu i daty urodzenia (K4).
	list_display = (
		"imie", "nazwisko", "email", "telefon", "rejs", "status", "stanowisko", "wachta",
		"platnosci", "crew_list", "data_zgloszenia", "mail_potwierdzenia",
	)
	list_filter = (OkresFilter, "rejs", "status", StanPlatnosciFilter, CrewListFilter, "stanowisko", MailPotwierdzeniaFilter)
	search_fields = ("imie", "nazwisko", "email", "telefon")
	list_select_related = ("rejs", "stanowisko", "wachta", "dane_dodatkowe")
	actions = [
		mail_do_wybranych, ponaglenie_zaliczka, ponaglenie_doplata, ponaglenie_dane,
		wyslij_ponownie_potwierdzenie, nowy_link, anonimizuj,
	]
	readonly_fields = (
		"rejs_cena", "do_zaplaty", "suma_wplat", "stan_platnosci", "data_zgloszenia",
		"mail_potwierdzenia_wyslany", "mail_potwierdzenia_proba",
		"rodo", "zgoda_dane_zdrowotne", "data_zgod", "zanonimizowano", "data_rezygnacji",
		"dane_crew_list", "historia_uczestnika", "link_uczestnika",
	)
	fieldsets = (
		(
			"Dane zgłoszenia",
			{
				"fields": (
					"rejs", "status", "stanowisko", "wachta", "imie", "nazwisko", "email", "telefon",
					"data_urodzenia", "plec", "adres", "kod_pocztowy", "miejscowosc", "wzrok", "obecnosc",
					"rozmiar_koszulki", "uwagi", "data_zgloszenia", "data_rezygnacji", "link_uczestnika",
				)
			},
		),
		("Crew List i ubezpieczenie", {"fields": ("dane_crew_list",)}),
		("Inne zgłoszenia tej osoby", {"fields": ("historia_uczestnika",)}),
		("Mail z potwierdzeniem", {"fields": ("mail_potwierdzenia_wyslany", "mail_potwierdzenia_proba")}),
		("Zgody (RODO)", {"fields": ("rodo", "zgoda_dane_zdrowotne", "data_zgod", "zanonimizowano")}),
		("Rozliczenie", {"fields": ("rejs_cena", "suma_wplat", "do_zaplaty", "stan_platnosci")}),
	)
	FIELDSETS_KSIEGOWY = (
		("Dane zgłoszenia", {"fields": ("rejs", "status", "imie", "nazwisko", "email", "telefon", "data_zgloszenia")}),
		("Rozliczenie", {"fields": ("rejs_cena", "suma_wplat", "do_zaplaty", "stan_platnosci")}),
	)

	def get_queryset(self, request):
		return z_suma_wplat(super().get_queryset(request))

	def get_fieldsets(self, request, obj=None):
		if uprawnienia.tylko_ksiegowy(request.user):
			return self.FIELDSETS_KSIEGOWY
		return super().get_fieldsets(request, obj)

	def get_inlines(self, request, obj):
		if uprawnienia.tylko_ksiegowy(request.user):
			return [WplataInline, PlatnoscPayUInline]
		return [WplataInline, PlatnoscPayUInline, MailInline, ZdarzenieInline]

	def get_actions(self, request):
		akcje = super().get_actions(request)
		if not uprawnienia.jest_administratorem(request.user):
			akcje.pop("anonimizuj", None)
		return akcje

	def formfield_for_foreignkey(self, db_field, request, **kwargs):
		if db_field.name == "rejs":
			kwargs["queryset"] = uprawnienia.widoczne_rejsy(request.user)
		if db_field.name == "wachta":
			obj_id = request.resolver_match.kwargs.get("object_id") if request.resolver_match else None
			rejs_id = Zgloszenie.objects.filter(pk=obj_id).values_list("rejs_id", flat=True).first() if obj_id else None
			if rejs_id:
				kwargs["queryset"] = Wachta.objects.filter(rejs_id=rejs_id)
		return super().formfield_for_foreignkey(db_field, request, **kwargs)

	@admin.display(description="mail z potwierdzeniem", ordering="mail_potwierdzenia_wyslany")
	def mail_potwierdzenia(self, obj):
		# tekst zamiast samej ikony, żeby nie polegać na kolorze i obrazku
		return "wysłany" if obj.mail_potwierdzenia_wyslany else "NIE WYSŁANY"

	@admin.display(description="płatności", ordering="_suma")
	def platnosci(self, obj):
		suma = getattr(obj, "_suma", None)
		if suma is None:
			suma = obj.suma_wplat
		return f"{opis_stanu_platnosci(suma, obj.rejs.zaliczka, obj.rejs.cena)} ({poczta.kwota(suma)} zł)"

	@admin.display(description="Crew List")
	def crew_list(self, obj):
		if obj.status != Zgloszenie.STATUS_ZAKWALIFIKOWANY:
			return "nie dotyczy"
		braki = obj.brakujace_dane_crew_list()
		return "komplet" if not braki else "BRAKI: " + "; ".join(braki)

	@admin.display(description="dane do Crew List")
	def dane_crew_list(self, obj):
		if not obj.pk:
			return ""
		braki = obj.brakujace_dane_crew_list()
		tekst = "Komplet danych." if not braki else "Brakuje: " + "; ".join(braki) + "."
		d = getattr(obj, "dane_dodatkowe", None)
		if d is None:
			return tekst
		return format_html('{} <a href="{}">Dane dodatkowe tego zgłoszenia</a>', tekst, reverse("admin:rejs_dane_dodatkowe_change", args=[d.pk]))

	@admin.display(description="stan płatności")
	def stan_platnosci(self, obj):
		return obj.stan_platnosci if obj.pk else ""

	@admin.display(description="strona uczestnika")
	def link_uczestnika(self, obj):
		if not obj.pk or obj.zanonimizowano:
			return ""
		return format_html('<a href="{}" target="_blank" rel="noopener">otwórz stronę zgłoszenia (link z maila)</a>', obj.get_absolute_url())

	@admin.display(description="inne zgłoszenia tej osoby")
	def historia_uczestnika(self, obj):
		if not obj.pk or obj.zanonimizowano:
			return ""
		inne = (
			self.get_queryset(self._request).filter(
				Q(email__iexact=obj.email) | Q(imie__iexact=obj.imie, nazwisko__iexact=obj.nazwisko, data_urodzenia=obj.data_urodzenia)
			).exclude(pk=obj.pk).select_related("rejs").order_by("-rejs__od")
			if hasattr(self, "_request") else Zgloszenie.objects.none()
		)
		if not inne:
			return "Brak innych zgłoszeń (szukane po adresie e-mail oraz po imieniu, nazwisku i dacie urodzenia)."
		return format_html("<ul>{}</ul>", format_html_join(
			"", '<li><a href="{}">{}, {} – {}</a> (status: {})</li>',
			((reverse("admin:rejs_zgloszenie_change", args=[z.pk]), z.rejs.nazwa, f"{z.rejs.od:%d.%m.%Y}", f"{z.rejs.do:%d.%m.%Y}", z.get_status_display()) for z in inne),
		))

	def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
		self._request = request
		return super().changeform_view(request, object_id, form_url, extra_context)


# ==============================================================================
# Dane dodatkowe (PESEL, dokumenty)
# ==============================================================================

@admin.register(Dane_Dodatkowe)
class Dane_DodatkoweAdmin(ZakresRejsowMixin, admin.ModelAdmin):
	"""Pełne PESEL i dane dokumentu tylko dla kapitana tego rejsu i głównego
	administratora (superużytkownika)."""

	sciezka_rejsu = "zgloszenie__rejs"
	PELNE = ("zgloszenie", "poz1", "poz2", "poz3", "pos6", "pos7", "pos4", "pos5", "kontakt_alarmowy", "kontakt_alarmowy_telefon", "braki_opis")
	MASKOWANE = ("zgloszenie", "pesel_maskowany", "poz2", "dokument_maskowany", "pos6", "braki_opis")

	list_display = ("zgloszenie", "rejs", "pesel_maskowany", "poz2", "dokument_maskowany", "pos6", "braki_opis")
	list_select_related = ("zgloszenie__rejs",)
	list_filter = ("zgloszenie__rejs", "kompletne")
	search_fields = ("zgloszenie__nazwisko", "zgloszenie__imie")

	@admin.display(description="rejs", ordering="zgloszenie__rejs")
	def rejs(self, obj):
		return obj.zgloszenie.rejs

	@admin.display(description="PESEL")
	def pesel_maskowany(self, obj):
		return obj.masked_pesel

	@admin.display(description="numer dokumentu")
	def dokument_maskowany(self, obj):
		return obj.masked_dokument

	@admin.display(description="braki")
	def braki_opis(self, obj):
		return "komplet" if not obj.braki else ", ".join(obj.braki)

	def _pelny_dostep(self, request, obj=None):
		if obj is None:
			return False
		return uprawnienia.moze_dane_wrazliwe(request.user, obj.zgloszenie.rejs)

	def get_fields(self, request, obj=None):
		return self.PELNE if self._pelny_dostep(request, obj) else self.MASKOWANE

	def get_readonly_fields(self, request, obj=None):
		# zaszyfrowane dane poprawia się tylko po odszyfrowaniu (konto ma klucz rejsu);
		# zapis szyfruje je z powrotem kluczem publicznym rejsu
		if self._pelny_dostep(request, obj) and not obj.zaszyfrowane:
			return ("zgloszenie", "braki_opis")
		return self.get_fields(request, obj)

	def has_add_permission(self, request):
		return False

	def get_object(self, request, object_id, from_field=None):
		obj = super().get_object(request, object_id, from_field)
		if obj is not None and obj.zaszyfrowane and self._pelny_dostep(request, obj):
			from . import klucze

			klucz = klucze.klucz_rejsu(request, obj.zgloszenie.rejs)
			if klucz is not None:
				obj.odszyfruj(klucz)
			elif request.method == "GET":
				messages.warning(request, "Dane są zaszyfrowane, a twoje konto nie ma do nich klucza. Zaloguj się ponownie; jeśli to nie pomoże, poproś głównego administratora o dostęp.")
		return obj

	def change_view(self, request, object_id, form_url="", extra_context=None):
		if request.method == "GET":
			obj = self.get_object(request, object_id)
			if obj is not None and self._pelny_dostep(request, obj):
				dziennik.zapisz("dane_wrazliwe", f"Podgląd pełnych danych wrażliwych: {obj.zgloszenie}", obiekt=obj, request=request)
		return super().change_view(request, object_id, form_url, extra_context)


# ==============================================================================
# Stanowiska, konta
# ==============================================================================

@admin.register(Stanowisko)
class StanowiskoAdmin(admin.ModelAdmin):
	list_display = ("nazwa", "nazwa_en", "kolejnosc", "domyslne")
	list_editable = ("kolejnosc",)

	def save_model(self, request, obj, form, change):
		super().save_model(request, obj, form, change)
		if obj.domyslne:
			Stanowisko.objects.exclude(pk=obj.pk).update(domyslne=False)


class KontoAdmin(UserAdmin):
	"""Konta panelu: role zamiast pojedynczych uprawnień; superużytkownika
	nadaje tylko superużytkownik."""

	list_display = ("username", "first_name", "last_name", "email", "role_konta", "is_active", "is_superuser", "last_login")
	list_filter = ("groups", "is_active", "is_superuser")

	@admin.display(description="role")
	def role_konta(self, obj):
		return ", ".join(obj.groups.values_list("name", flat=True)) or "brak"

	def get_readonly_fields(self, request, obj=None):
		ro = list(super().get_readonly_fields(request, obj))
		if not request.user.is_superuser:
			ro += ["is_superuser", "user_permissions"]
			if obj is not None and obj.is_superuser:
				# zwykły administrator nie zmienia konta głównego administratora
				ro += ["username", "groups", "is_staff", "is_active", "email", "first_name", "last_name"]
		return ro

	def has_change_permission(self, request, obj=None):
		if obj is not None and obj.is_superuser and not request.user.is_superuser:
			return False
		return super().has_change_permission(request, obj)

	def get_fieldsets(self, request, obj=None):
		fs = super().get_fieldsets(request, obj)
		if obj is None:
			return fs
		return tuple(
			(nazwa, {**opcje, "description": "Rola Kapitan: przypisz też konto przy rejsie (pole „kapitan”). Konto musi mieć „w zespole” (dostęp do panelu)."})
			if opcje.get("fields") and "groups" in opcje["fields"] else (nazwa, opcje)
			for nazwa, opcje in fs
		)


admin.site.unregister(User)
admin.site.register(User, KontoAdmin)
