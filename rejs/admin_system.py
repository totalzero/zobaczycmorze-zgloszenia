"""Panel: ustawienia, szablony maili, maile wychodzące i dziennik zdarzeń."""
import json

from django import forms
from django.contrib import admin, messages
from django.shortcuts import redirect
from django.template import TemplateSyntaxError
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join

from . import dziennik, konfiguracja, poczta
from .models import Mail, SzablonMaila, Ustawienia, Zdarzenie


def tylko_administrator(request):
	from .uprawnienia import jest_administratorem

	return jest_administratorem(request.user)


# ---------- ustawienia ----------

class UstawieniaForm(forms.ModelForm):
	"""Sekrety tylko do wpisania: puste pole zostawia obecną wartość."""

	usun_sekrety = forms.MultipleChoiceField(
		required=False,
		label="usuń zapisane sekrety",
		choices=[("smtp_haslo", "hasło SMTP"), ("payu_client_secret", "PayU client_secret"), ("payu_drugi_klucz", "PayU drugi klucz")],
		widget=forms.CheckboxSelectMultiple,
		help_text="Zaznacz, żeby skasować zapisaną wartość (wtedy zadziała wartość z .env).",
	)

	class Meta:
		model = Ustawienia
		fields = "__all__"
		widgets = {
			"smtp_haslo": forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
			"payu_client_secret": forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
			"payu_drugi_klucz": forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
			"adres_fundacji": forms.Textarea(attrs={"rows": 3}),
			"stopka_maila": forms.Textarea(attrs={"rows": 4}),
		}

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		# puste pola pokazują wartość z .env; po zapisie trafia ona do panelu
		for pole, wartosc in konfiguracja.wartosci_z_env().items():
			if pole not in self.fields or getattr(self.instance, pole, None) not in ("", None) or wartosc in ("", None):
				continue
			f = self.fields[pole]
			if getattr(f, "choices", None) and wartosc not in dict(f.choices):
				continue
			self.initial[pole] = wartosc
			f.help_text = (f.help_text + " " if f.help_text else "") + "Wpisano wartość z .env."
		z_env = konfiguracja.sekrety_z_env()
		for pole in Ustawienia.SEKRETY:
			f = self.fields[pole]
			f.required = False
			zapisany = bool(getattr(self.instance, pole, ""))
			kiedy = getattr(self.instance, self._pole_daty(pole), None)
			if zapisany:
				f.help_text = "Ustawiony" + (f", zmieniony {timezone.localtime(kiedy):%d.%m.%Y %H:%M}" if kiedy else "") + ". Wpisz nową wartość, żeby zmienić; puste pole zostawia obecną."
			else:
				f.help_text = "Nie ustawiony w panelu. " + ("Działa wartość z .env." if z_env[pole] else "W .env też go nie ma.")
		self.initial.update({p: "" for p in Ustawienia.SEKRETY})

	@staticmethod
	def _pole_daty(pole):
		return {"smtp_haslo": "smtp_haslo_zmienione", "payu_client_secret": "payu_client_secret_zmieniony", "payu_drugi_klucz": "payu_drugi_klucz_zmieniony"}[pole]

	def clean_stopka_maila(self):
		tekst = self.cleaned_data.get("stopka_maila") or ""
		try:
			poczta.sprawdz_szablon(tekst)
		except TemplateSyntaxError as e:
			raise forms.ValidationError(f"Błąd w zmiennych: {e}")
		return tekst

	def save(self, commit=True):
		obj = super().save(commit=False)
		stary = Ustawienia.objects.filter(pk=1).first()
		usun = set(self.cleaned_data.get("usun_sekrety") or [])
		for pole in Ustawienia.SEKRETY:
			nowa = self.cleaned_data.get(pole)
			if pole in usun:
				setattr(obj, pole, "")
				setattr(obj, self._pole_daty(pole), timezone.now())
			elif nowa:
				setattr(obj, pole, nowa)
				setattr(obj, self._pole_daty(pole), timezone.now())
			else:
				setattr(obj, pole, getattr(stary, pole, "") if stary else "")
		if commit:
			obj.save()
		return obj


@admin.register(Ustawienia)
class UstawieniaAdmin(admin.ModelAdmin):
	form = UstawieniaForm
	change_form_template = "admin/rejs/ustawienia/change_form.html"
	readonly_fields = ("zmieniono",)
	fieldsets = (
		("Dane fundacji (w mailach i na stronie)", {"fields": (
			"nazwa_fundacji", "adres_fundacji", "email_fundacji", "kontakt_telefoniczny", "numer_konta", "nazwa_banku",
			"strona_www", "termin_zaliczki_dni", "termin_doplaty_dni", "stopka_maila",
		)}),
		("Poczta", {"fields": (
			"email_backend", "smtp_host", "smtp_port", "smtp_szyfrowanie", "smtp_uzytkownik", "smtp_haslo",
			"nadawca", "odpowiedz_do", "adresy_bledow", "limit_maili_na_przebieg",
		)}),
		("PayU", {"fields": ("payu_env", "payu_pos_id", "payu_client_id", "payu_client_secret", "payu_drugi_klucz")}),
		("Strona i RODO", {"fields": (
			"site_url", "polityka_prywatnosci_url", "retencja_danych_dodatkowych_dni", "retencja_zgloszen_dni", "retencja_dziennika_dni",
		)}),
		("Sekrety", {"fields": ("usun_sekrety", "zmieniono")}),
	)

	def has_module_permission(self, request):
		return tylko_administrator(request)

	def has_view_permission(self, request, obj=None):
		return tylko_administrator(request)

	def has_change_permission(self, request, obj=None):
		return tylko_administrator(request)

	def has_add_permission(self, request):
		return False

	def has_delete_permission(self, request, obj=None):
		return False

	def changelist_view(self, request, extra_context=None):
		Ustawienia.biezace()
		return redirect(reverse("admin:rejs_ustawienia_change", args=[1]))

	def get_urls(self):
		return [
			path("test-mail/", self.admin_site.admin_view(self.test_mail), name="rejs_ustawienia_test_mail"),
			path("test-payu/", self.admin_site.admin_view(self.test_payu), name="rejs_ustawienia_test_payu"),
			path("wlacz-szyfrowanie/", self.admin_site.admin_view(self.wlacz_szyfrowanie), name="rejs_ustawienia_wlacz_szyfrowanie"),
		] + super().get_urls()

	def change_view(self, request, object_id, form_url="", extra_context=None):
		from . import szyfrowanie

		u = Ustawienia.biezace()
		extra_context = {
			**(extra_context or {}),
			"szyfrowanie_wlaczono": u.szyfrowanie_wlaczono,
			"klucz_odblokowany": szyfrowanie.z_sesji(request) is not None,
			"payu_wlaczone": konfiguracja.payu_wlaczone(u),
			"payu_komplet": konfiguracja.payu_komplet(u),
			"payu_sprawdzono": u.payu_sprawdzono,
		}
		return super().change_view(request, object_id, form_url, extra_context)

	def wlacz_szyfrowanie(self, request):
		from django.template.response import TemplateResponse

		from . import klucze, szyfrowanie

		powrot = redirect(reverse("admin:rejs_ustawienia_change", args=[1]))
		if request.method != "POST" or not request.user.is_superuser:
			return powrot
		if request.POST.get("potwierdzam") != "tak":
			messages.error(request, "Zaznacz potwierdzenie, że zapiszesz klucz awaryjny.")
			return powrot
		try:
			tekst, n = klucze.wlacz(request)
		except szyfrowanie.BladSzyfrowania as e:
			messages.error(request, str(e))
			return powrot
		dziennik.zapisz("akcja", f"Włączono szyfrowanie kluczem publicznym; zaszyfrowano dane {n} osób", request=request)
		odp = TemplateResponse(request, "admin/rejs/ustawienia/klucz_awaryjny.html", {
			**self.admin_site.each_context(request), "title": "Klucz awaryjny", "klucz": tekst, "liczba": n,
		})
		odp["Cache-Control"] = "no-store"
		return odp

	def test_mail(self, request):
		if request.method != "POST" or not tylko_administrator(request):
			return redirect(reverse("admin:rejs_ustawienia_change", args=[1]))
		adres = (request.POST.get("adres") or request.user.email or "").strip()
		if not adres:
			messages.error(request, "Podaj adres, na który wysłać mail testowy.")
		else:
			m = poczta.utworz(adres, temat="Mail testowy z platformy zgłoszeń", tresc="To jest mail testowy. Jeśli go czytasz, wysyłka działa.", zlecil=request.user.get_username())
			m.rodzaj = "test"
			m.save(update_fields=["rodzaj"])
			if poczta.wyslij_mail(m):
				messages.success(request, f"Wysłano mail testowy na adres {adres}.")
			else:
				m.refresh_from_db()
				messages.error(request, f"Nie udało się wysłać maila: {m.ostatni_blad}")
		return redirect(reverse("admin:rejs_ustawienia_change", args=[1]))

	def test_payu(self, request):
		if request.method != "POST" or not tylko_administrator(request):
			return redirect(reverse("admin:rejs_ustawienia_change", args=[1]))
		ok, komunikat = konfiguracja.sprawdz_payu()
		(messages.success if ok else messages.error)(request, komunikat)
		dziennik.zapisz("akcja", f"Sprawdzono połączenie z PayU: {'działa' if ok else 'błąd'}", request=request)
		return redirect(reverse("admin:rejs_ustawienia_change", args=[1]))

	def save_model(self, request, obj, form, change):
		super().save_model(request, obj, form, change)
		# po zmianie kluczy albo środowiska PayU sprawdzamy połączenie od razu:
		# płatności włączają się tylko na sprawdzonych kluczach
		if konfiguracja.payu_komplet(obj) and not konfiguracja.payu_zweryfikowane(obj):
			ok, komunikat = konfiguracja.sprawdz_payu(obj)
			(messages.success if ok else messages.warning)(request, komunikat)
			dziennik.zapisz("akcja", f"Sprawdzono połączenie z PayU po zapisie ustawień: {'działa' if ok else 'błąd'}", request=request)


# ---------- szablony maili ----------

class SzablonMailaForm(forms.ModelForm):
	class Meta:
		model = SzablonMaila
		fields = ("temat", "tresc")
		widgets = {"tresc": forms.Textarea(attrs={"rows": 24, "cols": 100})}

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		# puste pola pokazują treść domyślną z pliku; po zapisie trafia ona do panelu
		from .szablony_domyslne import DOMYSLNE

		domyslne = DOMYSLNE.get(self.instance.kod)
		if not domyslne:
			return
		for pole, wartosc in zip(("temat", "tresc"), domyslne):
			if not (getattr(self.instance, pole, "") or "").strip():
				self.initial[pole] = wartosc
				f = self.fields[pole]
				f.help_text = (f.help_text + " " if f.help_text else "") + "Wpisano treść domyślną z pliku."

	def clean(self):
		cleaned = super().clean()
		for pole in ("temat", "tresc"):
			try:
				poczta.sprawdz_szablon(cleaned.get(pole) or "")
			except TemplateSyntaxError as e:
				self.add_error(pole, f"Błąd w zmiennych lub znacznikach: {e}")
		return cleaned


@admin.action(description="Przywróć treść domyślną z pliku (zastępuje zmiany z panelu)", permissions=["change"])
def przywroc_domyslne(modeladmin, request, queryset):
	from .szablony_domyslne import DOMYSLNE

	n = 0
	for s in queryset:
		if s.kod in DOMYSLNE:
			s.temat, s.tresc = DOMYSLNE[s.kod]
			s.save()
			n += 1
	dziennik.zapisz("akcja", f"Przywrócono treść domyślną szablonów maili: {n}", request=request)
	modeladmin.message_user(request, f"Przywrócono treść domyślną: {n}.")


@admin.register(SzablonMaila)
class SzablonMailaAdmin(admin.ModelAdmin):
	form = SzablonMailaForm
	actions = [przywroc_domyslne]
	list_display = ("__str__", "temat", "zmieniono")
	readonly_fields = ("rodzaj", "zmienne", "podglad", "zmieniono")
	fields = ("rodzaj", "temat", "tresc", "zmienne", "podglad", "zmieniono")

	@admin.display(description="rodzaj maila")
	def rodzaj(self, obj):
		return obj.get_kod_display()

	@admin.display(description="dostępne zmienne")
	def zmienne(self, obj):
		return format_html(
			"<p>Wpisz zmienną w podwójnych klamrach, np. {}. Stopka z Ustawień dopisuje się sama.</p><ul>{}</ul>",
			"{{ imie }}",
			format_html_join("", "<li><code>{{{{ {} }}}}</code>: {}</li>", poczta.OPIS_ZMIENNYCH),
		)

	@admin.display(description="podgląd z przykładowymi danymi")
	def podglad(self, obj):
		try:
			temat, tekst = poczta.podglad_szablonu(obj.temat, obj.tresc)
		except TemplateSyntaxError as e:
			return f"Błąd szablonu: {e}"
		return format_html('<p><strong>Temat:</strong> {}</p><pre style="white-space: pre-wrap">{}</pre>', temat, tekst)

	def has_add_permission(self, request):
		return False

	def has_delete_permission(self, request, obj=None):
		return False


# ---------- maile wychodzące ----------

@admin.action(description="Wyślij teraz (wybrane z kolejki i z błędem)")
def wyslij_teraz(modeladmin, request, queryset):
	wyslane = nieudane = 0
	for m in queryset.filter(status__in=[Mail.OCZEKUJE, Mail.BLAD]):
		if poczta.wyslij_mail(m):
			wyslane += 1
		else:
			nieudane += 1
	dziennik.zapisz("akcja", f"Ręczna wysyłka maili z kolejki: wysłane {wyslane}, nieudane {nieudane}", request=request)
	modeladmin.message_user(request, f"Wysłane: {wyslane}, nieudane: {nieudane}.", level=messages.ERROR if nieudane else messages.SUCCESS)


@admin.action(description="Wyślij ponownie (nowa kopia, także do już wysłanych)")
def wyslij_ponownie(modeladmin, request, queryset):
	n = 0
	for m in queryset:
		kopia = Mail.objects.create(
			adresat=m.adresat, temat=m.temat, tresc_txt=m.tresc_txt, tresc_html=m.tresc_html, rodzaj=m.rodzaj,
			zgloszenie=m.zgloszenie, rejs=m.rejs, zlecil=request.user.get_username(),
		)
		poczta.wyslij_mail(kopia)
		n += 1
	dziennik.zapisz("akcja", f"Ponowna wysyłka {n} maili", request=request)
	modeladmin.message_user(request, f"Wysłano ponownie: {n} (wynik w kolumnie stan).")


@admin.action(description="Anuluj (nie wysyłaj)")
def anuluj(modeladmin, request, queryset):
	n = queryset.filter(status__in=[Mail.OCZEKUJE, Mail.BLAD]).update(status=Mail.ANULOWANY)
	dziennik.zapisz("akcja", f"Anulowano {n} maili z kolejki", request=request)
	modeladmin.message_user(request, f"Anulowano: {n}.")


@admin.register(Mail)
class MailAdmin(admin.ModelAdmin):
	list_display = ("utworzono", "adresat", "temat", "rodzaj_maila", "stan", "proby", "wyslano", "zlecil")
	list_filter = ("status", "rodzaj", "rejs", ("utworzono", admin.DateFieldListFilter))
	search_fields = ("adresat", "temat", "zgloszenie__nazwisko", "zlecil")
	list_select_related = ("zgloszenie", "rejs")
	actions = [wyslij_teraz, wyslij_ponownie, anuluj]
	fields = ("utworzono", "adresat", "temat", "rodzaj_maila", "stan", "proby", "ostatnia_proba", "wyslano", "ostatni_blad", "zlecil", "zgloszenie", "rejs", "tresc_txt", "podglad_html")
	readonly_fields = fields
	list_per_page = 50

	@admin.display(description="stan", ordering="status")
	def stan(self, obj):
		return obj.get_status_display().upper() if obj.status in (Mail.BLAD, Mail.OCZEKUJE) else obj.get_status_display()

	@admin.display(description="rodzaj", ordering="rodzaj")
	def rodzaj_maila(self, obj):
		return dict(SzablonMaila.KODY).get(obj.rodzaj, obj.rodzaj)

	@admin.display(description="wygląd maila (HTML)")
	def podglad_html(self, obj):
		if not obj.tresc_html:
			return "brak wersji HTML"
		# sandbox: bez skryptów i formularzy, treść tylko do obejrzenia
		return format_html('<iframe sandbox="" title="Podgląd maila" srcdoc="{}" style="width:100%;min-height:500px;border:1px solid #ccc;background:#fff"></iframe>', obj.tresc_html)

	def has_add_permission(self, request):
		return False

	def has_change_permission(self, request, obj=None):
		return False

	def has_delete_permission(self, request, obj=None):
		return False

	def has_module_permission(self, request):
		return tylko_administrator(request)

	def has_view_permission(self, request, obj=None):
		return tylko_administrator(request)

	def get_actions(self, request):
		# akcje wymagają prawa zmiany, którego model nie daje; pozwalamy administratorowi
		akcje = super().get_actions(request) if False else {}
		if tylko_administrator(request):
			for f in (wyslij_teraz, wyslij_ponownie, anuluj):
				akcje[f.__name__] = (f, f.__name__, f.short_description)
		return akcje


# ---------- dziennik zdarzeń ----------

@admin.register(Zdarzenie)
class ZdarzenieAdmin(admin.ModelAdmin):
	list_display = ("czas", "kto", "kategoria", "opis_krotki", "ip")
	list_filter = ("kategoria", "rejs", ("czas", admin.DateFieldListFilter), "kto")
	search_fields = ("opis", "kto", "obiekt_nazwa", "obiekt_id")
	fields = ("czas", "kto", "uzytkownik", "ip", "kategoria", "opis", "obiekt_typ", "obiekt_id", "obiekt_nazwa", "rejs", "zgloszenie", "zmiany_czytelnie")
	readonly_fields = fields
	list_per_page = 100

	@admin.display(description="opis")
	def opis_krotki(self, obj):
		return obj.opis if len(obj.opis) < 160 else obj.opis[:157] + "…"

	@admin.display(description="zmiany")
	def zmiany_czytelnie(self, obj):
		if not obj.zmiany:
			return "brak"
		wiersze = []
		for pole, w in obj.zmiany.items():
			if isinstance(w, list) and len(w) == 2:
				wiersze.append((pole, f"było: {w[0] or '(puste)'}; jest: {w[1] or '(puste)'}"))
			else:
				wiersze.append((pole, w if isinstance(w, str) else json.dumps(w, ensure_ascii=False)))
		return format_html("<ul>{}</ul>", format_html_join("", "<li><strong>{}</strong>: {}</li>", wiersze))

	def has_add_permission(self, request):
		return False

	def has_change_permission(self, request, obj=None):
		return False

	def has_delete_permission(self, request, obj=None):
		return False

	def has_module_permission(self, request):
		return tylko_administrator(request)

	def has_view_permission(self, request, obj=None):
		return tylko_administrator(request)


# ---------- wpięcie w stronę zgłoszenia ----------

class MailInline(admin.TabularInline):
	"""Historia korespondencji przy zgłoszeniu."""

	model = Mail
	extra = 0
	fields = ("utworzono", "temat", "stan_maila", "wyslano", "link")
	readonly_fields = fields
	can_delete = False
	verbose_name = "mail"
	verbose_name_plural = "Historia korespondencji"
	ordering = ("-utworzono",)

	@admin.display(description="stan")
	def stan_maila(self, obj):
		return obj.get_status_display()

	@admin.display(description="treść")
	def link(self, obj):
		if not obj.pk:
			return ""
		return format_html('<a href="{}">zobacz mail</a>', reverse("admin:rejs_mail_change", args=[obj.pk]))

	def has_add_permission(self, request, obj=None):
		return False


class ZdarzenieInline(admin.TabularInline):
	"""Historia zgłoszenia: kto i co zmieniał."""

	model = Zdarzenie
	extra = 0
	fields = ("czas", "kto", "opis")
	readonly_fields = fields
	can_delete = False
	verbose_name = "zdarzenie"
	verbose_name_plural = "Historia zgłoszenia (dziennik)"
	ordering = ("-czas",)

	def has_add_permission(self, request, obj=None):
		return False

	def has_view_permission(self, request, obj=None):
		return tylko_administrator(request)
