# Audyt aplikacji „Zobaczyć Morze – zgłoszenia”

Stan kodu: gałąź `main`, commit `7af1248` (scalenie z `github.com/totalzero/zobaczycmorze-zgloszenia`), 15.11.2026.
Zakres: kod w `rejs/` i `zm_zgloszenia/`, historia gita (wszystkie gałęzie), uruchomienie testów, `makemigrations --check`, `check --deploy`. Infrastruktury (nginx, gunicorn, `/home/django`) audyt nie obejmuje, opis instancji testowej jest w `docs/WDROZENIE.md`.

Każde znalezisko, przy którym jest dopisek „sprawdzone”, odtworzyłem testem na kopii kodu w katalogu tymczasowym (kodu w repozytorium nic nie zmieniało).

## Podsumowanie

- Krytyczne (blokują produkcję): 6
- Ważne: 21
- Drobne: 18

Najpoważniejsze: płatności PayU w obecnej postaci nie zadziałają (każde prawdziwe powiadomienie PayU dostaje 403), klucz szyfrowania PESEL-i jest w publicznej historii gita, zapisanie strony rejsu w panelu kasuje przydział do wacht, a raport Excel daje numery dokumentów każdemu, kto ma choćby podgląd rejsów.

Wyniki narzędzi:

- `python manage.py test`: **Found 0 test(s)**, żaden test się nie uruchamia, bo w `rejs/tests/` nie ma `__init__.py`. Po wskazaniu modułów wprost (`manage.py test rejs.tests.test_payu_webhook rejs.tests.tests`) 3 testy webhooka przechodzą, a `tests.py` nie daje się zaimportować (`from .admin import …` w `rejs/tests/tests.py:10-12`). Na kopii z poprawionymi importami: 55 testów, 18 przechodzi, 5 nie przechodzi, 32 kończą się błędem (testy są nieaktualne: daty rejsów z 2025, brak wymaganych dziś pól, np. `data_urodzenia`). Testy webhooka przechodzą tylko dlatego, że podpisują wiadomość tym samym błędnym algorytmem co kod (zob. K1).
- `makemigrations --check --dry-run`: czysto („No changes detected”).
- `check --deploy` przy `DEBUG=False`, z ustawionym `ALLOWED_HOSTS` i mocnym `SECRET_KEY`: 4 ostrzeżenia, W004 (HSTS), W008 (SSL redirect), W012 (SESSION_COOKIE_SECURE), W016 (CSRF_COOKIE_SECURE). Z wartością `SECRET_KEY` z `.env.example` doszłoby W009.

Co jest zrobione dobrze (żeby nie zepsuć tego przy poprawkach): token zgłoszenia to UUID4 (122 bity losowości, nie do zgadnięcia), `payu_continue` sprawdza, czy płatność należy do zgłoszenia z tokenu (nie ma IDOR), kwota zamówienia PayU liczy się na serwerze z danych rejsu, a nie z parametru od klienta, formularze mają `{% csrf_token %}`, szablony autoescapują dane, jest `XFrameOptionsMiddleware`, PESEL i dane dokumentu są szyfrowane (Fernet), strona ma `lang="pl"`, link „Przejdź do treści głównej”, widoczny fokus, etykiety `<label for>`, wskazówki podpięte przez `aria-describedby` i podsumowanie błędów z odnośnikami do pól. `db.sqlite3` i `.env` nigdy nie trafiły do historii gita (`git log --all -- db.sqlite3 .env` jest puste), a w aplikacji nie ma uploadu plików.

---

## Stan po poprawkach (15.11.2026)

Poprawki w gałęzi `main` (lokalnie, bez push), commity: `22c36bf` testy, `321397d` K1/K3/K4/K5 (z W5, W6, D13), `a829f5f` K6, `211ed5a` ważne i większość drobnych, `216cb21` pozostałe drobne. Przy każdym znalezisku poniżej jest linia „Stan”.

- Naprawione: K1, K3, K4, K5 (w kodzie), K6 (część techniczna), W1, W3-W7, W10, W11, W13, W14, W17-W21, D1-D11, D13-D18.
- Częściowo: W2 i W9 (bez kolejki z ponawianiem), W8 (bez limitu w nginx i 2FA), W12 i W16 (zob. stan), D12.
- Pozostaje: K2 (historia gita, poza zakresem), W15 (decyzja autora), HTTPS i domena, klucze PayU i test w sandboxie, SMTP fundacji, treść prawna RODO i okresy retencji.
- `python manage.py test`: 167 testów, wszystkie przechodzą. `makemigrations --check`: czysto. `check --deploy` przy DEBUG=False i HTTPS=True: tylko W005 i W021 (HSTS dla subdomen i preload, celowo wyłączone).

---

## Krytyczne (blokują produkcję)

### K1. Weryfikacja podpisu PayU niezgodna z PayU: prawdziwe powiadomienia są odrzucane (sprawdzone)

**Stan (15.11.2026):** naprawione w kodzie (321397d). Podpis wg dokumentacji PayU (MD5/SHA-256 z treści + drugiego klucza), pusty klucz daje 503 bez zapisu, zły JSON i brak pól 400, kontrola kwoty i waluty, test na stałym przykładzie. Pozostaje: test w sandboxie PayU po otrzymaniu kluczy (poza zakresem).

Gdzie: `rejs/payu_verify.py:16-30`, `rejs/views_payu.py:14-15`, `rejs/tests/test_payu_webhook.py:50-53`.

Opis: kod oczekuje nagłówka `signature=sha256=<HMAC-SHA256(klucz, treść)>`. PayU wysyła `OpenPayU-Signature: sender=checkout;signature=<hex>;algorithm=MD5;content=DOCUMENT`, a podpis to `MD5(treść + drugi_klucz)` (albo SHA-256, jeśli tak wskaże `algorithm`). To zwykły skrót z doklejonym kluczem, nie HMAC, i nie ma przedrostka `sha256=`. Test na kopii: powiadomienie podpisane tak jak robi to PayU dostaje **403**. Testy w repo przechodzą, bo podpisują wiadomość tym samym błędnym sposobem.

Dodatkowo:

- `WEBHOOK_SECRET` nieustawiony daje `None.encode()` i 500 (`payu_verify.py:21`).
- `WEBHOOK_SECRET=` (pusty) przechodzi, a wtedy każdy może podrobić powiadomienie, licząc skrót z pustym kluczem.
- Niepoprawny JSON z poprawnym podpisem daje 500 (`views_payu.py:17`), brak `orderId` lub `status` daje KeyError i 500 (`views_payu.py:23-24`).
- Nie jest sprawdzane, czy `totalAmount` i `currencyCode` z powiadomienia zgadzają się z `PlatnoscPayU.kwota`.

Scenariusz awarii: uczestnik płaci, PayU wysyła powiadomienie, dostaje 403 i ponawia je aż do rezygnacji. Wpłata nie powstaje i mail nie wychodzi. Jedyną drogą zapisania wpłaty zostaje powrót uczestnika na `continueUrl`, a jeśli zamknie kartę albo bank zaksięguje płatność później, wpłata nigdy nie trafia do systemu. Fundacja ma pieniądze, ale w panelu ich nie widać, a uczestnik dostaje ponaglenia.

Poprawka: rozbierać nagłówek na `signature` i `algorithm`, liczyć `hashlib.new(alg)(body + second_key)` dla MD5, SHA-256, SHA-384 i SHA-512, porównywać przez `hmac.compare_digest`. Brak klucza lub pusty klucz traktować jako błąd konfiguracji (aplikacja nie startuje). `json.loads` i odczyt kluczy owinąć w obsługę błędów z odpowiedzią 400. Sprawdzać kwotę i walutę. Przepisać testy na prawdziwy format (przykład powiadomienia z dokumentacji PayU) i dodać test odrzucenia przy pustym kluczu.

### K2. Sekrety w publicznej historii gita: klucz szyfrowania pól i stary SECRET_KEY

**Stan (15.11.2026):** pozostaje (poza zakresem). Przepisanie historii i weryfikacja starych baz i kopii to decyzja właściciela repozytorium; kod nie ma już publicznego fallbacku klucza (K5), a rotację klucza pól umożliwia W12.

Gdzie: `key.txt` dodany w `7e22821` (20.12.2025), usunięty w `87bda14`, ale obecny w historii `origin/main`. Zawiera klucz Fernet (format `DJANGO_FIELD_ENCRYPTION_KEY`). Do tego `SECRET_KEY = 'django-insecure-8#t&…'` w historii `zm_zgloszenia/settings.py`.

Opis: kod repozytorium jest publiczny. Opublikowany klucz Fernet odszyfruje PESEL-e, typy i numery dokumentów, miejsca urodzenia i obywatelstwa z każdej bazy, która była nim szyfrowana. Sam `SECRET_KEY` pozwala fałszować sesje i ciasteczka podpisane przez Django (w tym sesję administratora) na każdej instancji, która go używa.

Według `docs/WDROZENIE.md` instancja testowa ma nowe klucze, a starej bazy nie przeniesiono, bo była szyfrowana „starym kluczem pól”. Nie mogłem sprawdzić, czy chodziło właśnie o klucz z `key.txt`, bo odczyt starego `.env` w `/root/kopie/zobaczycmorze-2026-11-15/` został zablokowany przez uprawnienia. To trzeba potwierdzić ręcznie.

Scenariusz awarii: wycieka kopia bazy, np. z hostingu albo z `/root/kopie`, i ktoś odszyfrowuje dokumenty tożsamości uczestników kluczem z GitHuba. To naruszenie ochrony danych, które trzeba zgłosić do UODO w 72 godziny.

Poprawka:
1. Na żadnej instancji nie używać tych dwóch wartości.
2. Sprawdzić (`grep -c` na starych `.env`, bez wypisywania), czy któraś baza, w tym kopie i stary hosting `riqskkdgbd`, była szyfrowana kluczem z `key.txt`. Jeśli tak, odszyfrować i zaszyfrować na nowo nowym kluczem albo bezpiecznie usunąć te kopie, a inspektorowi ochrony danych fundacji przekazać ocenę ryzyka.
3. Dodać skaner sekretów (gitleaks albo `detect-secrets` jako pre-commit lub GitHub Action).
4. Przepisanie historii (`git filter-repo`) jest opcjonalne. Klucz trzeba i tak uznać za ujawniony, ale usunięcie go utrudni przypadkowe znalezienie.

### K3. Zapisanie strony rejsu w panelu kasuje przydział do wacht (sprawdzone)

**Stan (15.11.2026):** naprawione (321397d). Lista członków obejmuje obecnych, zapis zmienia tylko różnicę, inline wacht na stronie rejsu bez pola członków, WachtaAdmin zarejestrowany.

Gdzie: `rejs/admin.py:43-48` (`WachtaForm.__init__`), `rejs/admin.py:63-70` (`save`), `rejs/admin.py:88-93`, `113` (`WachtaInline` na stronie rejsu).

Opis: dla istniejącej wachty lista wyboru członków to `Zgloszenie.objects.filter(rejs=…, wachta=None)`, czyli bez obecnych członków. Obecni członkowie są w `initial`, ale nie ma ich wśród opcji, więc przeglądarka ich nie wysyła. Formularz uznaje, że lista się zmieniła, a `save()` odpina wszystkich. Test na kopii: GET strony rejsu, potem POST z niezmienionymi polami, i uczestnik traci wachtę (`wachta_id` zmienia się z 1 na `None`).

Scenariusz awarii: koordynator dodaje ogłoszenie, co da się zrobić tylko z poziomu strony rejsu, bo `Ogloszenie` nie ma osobnego panelu. Przy zapisie wszystkie wachty pustoszeją. Po ponownym przydzieleniu każdy uczestnik znów dostaje mail „Dodano do wachty”. Wiersz `WachtaAdmin` (`admin.py:82-85`) jest zdefiniowany, ale niezarejestrowany (`/admin/rejs/wachta/` daje 404), więc nie da się tego obejść.

Poprawka: queryset `Q(rejs=…) & (Q(wachta=None) | Q(wachta=self.instance))`. W formularzu inline brać rejs z `self.instance.rejs_id` (w formularzu inline nie ma pola `rejs`). Zarejestrować `WachtaAdmin` przez `admin.site.register(Wachta, WachtaAdmin)`. Prościej i bezpieczniej: usunąć pole członków z inline i przydzielać wachtę przez pole `wachta` w zgłoszeniu albo przez akcję masową.

### K4. Dane wrażliwe omijają uprawnienie `export_sensitive_data` (sprawdzone)

**Stan (15.11.2026):** naprawione (321397d). Raport wymaga change_rejs, Crew List bez dokumentów, miejsca urodzenia i obywatelstwa bez export_sensitive_data, PESEL i numer dokumentu maskowane na liście i w szczegółach bez uprawnienia, lista zgłoszeń bez tokenu i wzroku, pobranie raportu w logu.

Gdzie: `rejs/reports/builder.py:117-147` (Crew List), `rejs/admin.py:9-20` (akcja bez `allowed_permissions`), `rejs/admin.py:146-147` (`list_display` z `poz1`, `poz3`), `rejs/admin.py:118`.

Opis: arkusz „Dane wrażliwe” jest chroniony uprawnieniem, ale „Crew List” zawiera typ i numer dokumentu, miejsce urodzenia i obywatelstwo każdego zakwalifikowanego, i dostaje go każdy, kto widzi listę rejsów. Test na kopii: konto `is_staff` z samym `view_rejs` pobrało raport z numerem paszportu. Lista „Dane dodatkowe” w panelu pokazuje pełny PESEL i numer dokumentu, mimo że model ma `masked_pesel` i `masked_dokument`. Lista zgłoszeń pokazuje wszystkie pola, w tym status wzroku (dane o zdrowiu) i `token` (klucz do strony uczestnika).

Scenariusz awarii: wolontariusz z kontem tylko do podglądu (np. do sprawdzania listy obecności) pobiera plik z numerami dowodów osobistych i paszportów wszystkich uczestników. Plik ląduje na prywatnym laptopie albo w mailu.

Poprawka: Crew List generować tylko przy `export_sensitive_data`, bez tego uprawnienia pomijać kolumny dokumentów. Akcji dać `allowed_permissions=("export",)` z metodą `has_export_permission` albo przynajmniej `("change",)`. W `Dane_DodatkoweAdmin.list_display` używać `masked_pesel`/`masked_dokument`, a pełne wartości pokazywać tylko w widoku szczegółów osobom z uprawnieniem. Z `ZgloszenieAdmin.list_display` usunąć `token`, `wzrok`, `rodo`, adres i datę urodzenia. Pobieranie raportu logować (kto i kiedy) przez `LogEntry` albo logger.

### K5. Niebezpieczne wartości domyślne ustawień i brak HTTPS

**Stan (15.11.2026):** naprawione w kodzie (321397d). DEBUG domyślnie False, brak SECRET_KEY poza DEBUG lub brak klucza pól przerywa start, HTTPS/HSTS/ciasteczka/SECURE_PROXY_SSL_HEADER z .env (domyślnie włączone przy DEBUG=False). Pozostaje: certyfikat i domena (poza zakresem); instancja testowa ma HTTPS=False.

Gdzie: `zm_zgloszenia/settings.py:36`, `52`, `55`, brak `SECURE_*`, brak `SECURE_PROXY_SSL_HEADER`, wynik `check --deploy` (4 ostrzeżenia).

Opis:
- `DEBUG` ma domyślnie `True` (`settings.py:55`). Wystarczy, że w `.env` zabraknie linii `DEBUG`, i produkcja pokazuje strony błędów ze zmiennymi, ustawieniami i fragmentami danych.
- `SECRET_KEY` ma publiczny fallback `"dev-only-not-for-production"` (`:52`), a warunek z `:36` wyłącza aplikację tylko wtedy, gdy nie ma ani `.env`, ani klucza, ani klucza szyfrowania. Plik `.env` bez `SECRET_KEY` uruchamia aplikację ze znanym kluczem.
- Brak `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_SSL_REDIRECT`, HSTS i `SECURE_PROXY_SSL_HEADER`. Za nginx z TLS Django uważa każde żądanie za `http`, więc linki budowane przez `build_absolute_uri` (PayU, K1/W4) mają `http://`.
- Instancja testowa działa po samym HTTP (`docs/WDROZENIE.md`). Na produkcji formularz z PESEL-em i numerem dokumentu oraz logowanie do panelu nie mogą iść otwartym tekstem.

Poprawka: `DEBUG` domyślnie `False`. Brak lub pusty `SECRET_KEY` albo `DJANGO_FIELD_ENCRYPTION_KEY` przy `DEBUG=False` ma przerywać start (`ImproperlyConfigured`). Dodać blok ustawień produkcyjnych sterowany z `.env`: `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`, `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_HSTS_SECONDS` (zacząć od 3600, potem podnosić). Certyfikat Let's Encrypt na domenie produkcyjnej. Kryterium: `check --deploy` bez ostrzeżeń.

### K6. RODO: brak klauzuli informacyjnej, dane o zdrowiu bez wyraźnej zgody, brak retencji i usuwania

**Stan (15.11.2026):** część techniczna naprawiona (a829f5f): osobna zgoda na dane o stanie wzroku, data zgód, klauzula i strona polityki jako szablony oznaczone „TREŚĆ DO UZUPEŁNIENIA PRZEZ FUNDACJĘ”, walidacja daty urodzenia, polecenie anonimizuj_dane z okresami z .env, akcja „Anonimizuj” w panelu. Pozostaje: treść prawna, okresy retencji i decyzja o małoletnich (fundacja), cron z anonimizuj_dane na produkcji, eksport danych osoby na żądanie, szyfrowanie pól wzrok i uwagi.

Gdzie: `rejs/models.py:124` (`rodo`), `rejs/forms.py` (etykieta i help_text `rodo`), `rejs/models.py:128-133` (`wzrok`), `rejs/models.py:127` (`uwagi`), `rejs/templates/rejs/zgloszenie_form.html`, `rejs/templates/emails/zgloszenie_utworzone.html:29`.

Opis:
- Formularz zbiera status wzroku (dane dotyczące zdrowia, art. 9 RODO), a pole „Uwagi” zachęca do podania „ważnych informacji o sobie”, czyli w praktyce zdrowotnych. Jedyny checkbox to ogólne „Zgadzam się na przetwarzanie danych osobowych”, bez odnośnika do polityki prywatności i bez klauzuli z art. 13 (administrator, cel, podstawa, odbiorcy, w tym ubezpieczyciel i armator przez crew list, okres przechowywania, prawa).
- Nie ma osobnej, wyraźnej zgody na dane o zdrowiu ani informacji, że podanie ich jest dobrowolne.
- Nie ma wieku minimalnego ani ścieżki dla małoletnich: `data_urodzenia` przyjmuje nawet datę z przyszłości (sprawdzone: `01.01.2100` przechodzi walidację).
- Nie ma retencji: zgłoszenia, PESEL-e i numery dokumentów zostają na zawsze, token działa bezterminowo.
- Nie ma eksportu ani anonimizacji na żądanie osoby. Usunięcie w panelu kasuje też historię wpłat (W13).
- Mail powitalny prosi o przesłanie orzeczenia o niepełnosprawności, poza systemem (mailem), czyli kolejne dane o zdrowiu w skrzynkach pocztowych.
- Status wzroku nie jest szyfrowany, w przeciwieństwie do PESEL-u.

Scenariusz awarii: skarga uczestnika albo kontrola UODO. Fundacja nie wykaże podstawy przetwarzania danych o zdrowiu ani okresu ich przechowywania.

Poprawka (do uzgodnienia z osobą odpowiedzialną za RODO w fundacji):
1. Pod formularzem krótka klauzula informacyjna i link do polityki prywatności.
2. Dwa checkboxy: ogólna zgoda lub akceptacja regulaminu oraz osobna, dobrowolna zgoda na przetwarzanie informacji o stanie zdrowia.
3. Walidacja daty urodzenia (nie w przyszłości, sensowny zakres) i ścieżka dla osób poniżej 16/18 lat (dane i zgoda opiekuna).
4. Polecenie `manage.py anonimizuj_rejsy --starsze-niz N` (usuwa `Dane_Dodatkowe` po rejsie, anonimizuje zgłoszenia po okresie rozliczeń, wpłaty zostawia) uruchamiane z crona.
5. W panelu akcje „eksportuj dane osoby” i „anonimizuj”.
6. Orzeczenia: na razie zostawić poza systemem i opisać w polityce, kto je trzyma i jak długo.

---

## Ważne

### W1. Formularz danych dodatkowych: drugi zapis daje 500, brak edycji i walidacji PESEL (sprawdzone)

**Stan (15.11.2026):** naprawione (211ed5a).

Gdzie: `rejs/views.py:32-49`, `rejs/forms.py:204-277`, `rejs/models.py:267-282`.

Opis: widok zawsze tworzy nowy obiekt. Ponowne wysłanie formularza, np. przez podwójne kliknięcie, przycisk „wstecz” i ponowne wysłanie albo odświeżenie z POST, kończy się `IntegrityError` (UNIQUE `zgloszenie_id`) i stroną 500 (sprawdzone). GET przy zapisanych już danych pokazuje pusty formularz, więc uczestnik myśli, że dane zginęły. Formularz jest dostępny przy każdym statusie, także „Odrzucone” (sprawdzone). PESEL nie ma walidacji: przechodzi „abc” (sprawdzone), bez sumy kontrolnej i bez zgodności z datą urodzenia. Data ważności dokumentu może być z przeszłości. Model ma fikcyjne wartości domyślne `"12345678900"` i `"ABC123"` (`models.py:270`, `278`), które przy imporcie lub w panelu wyglądają jak prawdziwe dane.

Poprawka: `instance = getattr(zgloszenie, "dane_dodatkowe", None)` i `Dane_DodatkoweForm(request.POST or None, instance=instance)`. Dostęp tylko dla statusu „Zakwalifikowany”. Walidator PESEL (11 cyfr, suma kontrolna, opcjonalnie zgodność z `data_urodzenia`). Data ważności nie wcześniej niż koniec rejsu. Usunąć wartości domyślne pól.

### W2. Błąd wysyłki maila daje 500 po zapisaniu danych albo cofa zapis w panelu (sprawdzone)

**Stan (15.11.2026):** naprawione (211ed5a): maile po commit, błąd SMTP tylko w logu, uczestnik widzi komunikat. Pozostaje: kolejka z ponawianiem (nieudany mail nie jest wysyłany ponownie). Uzupełnienie (16.11.2026): wynik wysyłki potwierdzenia zapisywany w zgłoszeniu (`mail_potwierdzenia_wyslany`, data próby); dopóki mail nie wyjdzie, strona zgłoszenia pokazuje komunikat, link do zapisania (z „Kopiuj link”) i treść maila z tego samego szablonu, a w panelu jest filtr „mail z potwierdzeniem: nie wysłany” i akcja „Wyślij ponownie mail z potwierdzeniem” (ponawianie ręczne, automatycznej kolejki nadal brak).

Gdzie: `rejs/mailers.py:47-52` (`raise`), `rejs/signals.py:26-117`.

Opis: mail idzie synchronicznie w `post_save`, a każdy błąd SMTP jest rzucany dalej. W widoku publicznym (bez `ATOMIC_REQUESTS`) zgłoszenie jest już zapisane, a uczestnik widzi 500. Kiedy spróbuje ponownie, dostaje „Na ten rejs istnieje już zgłoszenie”, i nie ma ani linku, ani maila (sprawdzone). W panelu (zapis w transakcji) błąd SMTP cofa cały zapis: nie da się zmienić statusu ani dodać wpłaty, dopóki serwer poczty nie działa. W webhooku PayU wpłata zostaje zapisana, ale odpowiedź to 500.

Poprawka: maile wysyłać po zatwierdzeniu transakcji (`transaction.on_commit`), błędy SMTP logować, nie rzucać ich dalej. Docelowo kolejka (np. `django-q2`/cron z tabelą „maile do wysłania”) z ponawianiem. Uczestnikowi zawsze pokazać stronę zgłoszenia, nawet jeśli mail nie wyszedł.

### W3. Widok `zaplac`: zamówienie tworzone przez GET, zaliczka bez ograniczeń, reszta 0 zł (sprawdzone)

**Stan (15.11.2026):** naprawione (211ed5a).

Gdzie: `rejs/views_payu.py:59-95`, `rejs/templates/rejs/zgloszenie_details.html:99-110`.

Opis: każdy GET tworzy nowe `PlatnoscPayU` i zamówienie w PayU, a skanery linków w poczcie i prefetch przeglądarki potrafią takie GET-y wywoływać. Zaliczkę można opłacić przy statusie „Odrzucone” i wielokrotnie (sprawdzone: 2 zamówienia dla odrzuconego). Szablon ukrywa przycisk, ale URL działa. „Reszta” przy w pełni opłaconym zgłoszeniu tworzy zamówienie na 0,00 zł (sprawdzone), a PayU odrzuci je błędem, co skończy się 500. Każdy błąd PayU (`raise_for_status`, timeout) też daje 500 zamiast komunikatu.

Poprawka: zamówienie tworzyć przyciskiem w formularzu POST z CSRF. Odmawiać przy statusie „Odrzucone”, przy `suma_wplat >= zaliczka` (dla zaliczki) i przy `do_zaplaty <= 0`. Wykorzystać ponownie istniejące `PENDING` z ostatnich ~15 minut zamiast tworzyć nowe. `requests.RequestException` przechwytywać i renderować `payu/error.html`.

### W4. Adresy `notifyUrl` i `continueUrl` budowane z żądania i ze sztywnej ścieżki

**Stan (15.11.2026):** naprawione (211ed5a). Na produkcji SITE_URL musi mieć https://.

Gdzie: `rejs/views_payu.py:84-87`.

Opis: `request.build_absolute_uri("/payu/webhook/")` bez `SECURE_PROXY_SSL_HEADER` za nginx z TLS daje `http://…` (sprawdzone na kopii: `http://testserver/payu/webhook/`). Sztywna ścieżka ignoruje ewentualne `FORCE_SCRIPT_NAME` (zakomentowane w `settings.py:205`). Host bierze się z nagłówka żądania.

Poprawka: `settings.SITE_URL + reverse("payu_webhook")` i analogicznie dla `continue`. `SITE_URL` z `https://` w `.env` produkcyjnym.

### W5. Nieobsługiwane statusy PayU i status spoza słownika (sprawdzone)

**Stan (15.11.2026):** naprawione w kodzie (321397d, strona podsumowania 211ed5a). Pozostaje: włączyć automatyczny odbiór w panelu PayU i sprawdzić w sandboxie.

Gdzie: `rejs/views_payu.py:52`, `126-128`, `rejs/models.py:311-336`, `rejs/templates/payu/summary.html:73-82`.

Opis: PayU ma statusy `NEW`, `PENDING`, `WAITING_FOR_CONFIRMATION`, `COMPLETED`, `CANCELED`. Gdy punkt płatności nie ma włączonego automatycznego odbioru, status zostaje `WAITING_FOR_CONFIRMATION`. `payu_continue` zapisuje go w polu z `max_length=20` (ma 24 znaki: SQLite to przyjmie, PostgreSQL nie) i spoza `choices`, a strona podsumowania pokazuje wtedy „Płatność nieudana” (sprawdzone), choć pieniądze są zablokowane na koncie. `"FAILED"` nie jest statusem zamówienia PayU, więc ta gałąź nigdy się nie wykona.

Poprawka: w PayU włączyć automatyczny odbiór i sprawdzić to w sandboxie. W kodzie mapować statusy PayU na własne, dodać `WAITING_FOR_CONFIRMATION` i `CANCELED`, a w `summary.html` pokazać komunikat „płatność w trakcie”.

### W6. Idempotencja wpłat bez ograniczenia w bazie

**Stan (15.11.2026):** naprawione (321397d): unikalne zrodlo_id, transakcja z select_for_update.

Gdzie: `rejs/views_payu.py:42-50` i `132-140`, `rejs/models.py:220`.

Opis: `get_or_create` po `zrodlo_id` bez `unique` nie chroni przed wyścigiem. Webhook i powrót uczestnika na `continue` przychodzą zwykle w tej samej sekundzie, a gunicorn ma 2 workery, więc mogą powstać dwie wpłaty, podwójna suma i dwa maile.

Poprawka: `UniqueConstraint(fields=["zrodlo_id"], condition=Q(zrodlo_id__isnull=False), name="unikalna_wplata_payu")` z migracją. Obsługa w `transaction.atomic()` z `select_for_update()` na `PlatnoscPayU`, a przy `IntegrityError` uznawać wpłatę za już zapisaną.

### W7. Brak wglądu w płatności PayU, wpłaty i wachty w panelu

**Stan (15.11.2026):** naprawione (211ed5a): panele Wpłat i Płatności PayU, wpłaty PayU nieedytowalne. Pozostaje: akcja „odśwież status z PayU”.

Gdzie: `rejs/admin.py` (rejestrowane są tylko `Rejs`, `Zgloszenie`, `Dane_Dodatkowe`).

Opis: `PlatnoscPayU` nie ma panelu (`/admin/rejs/platnoscpayu/` daje 404), wpłaty widać tylko w zgłoszeniu, `WachtaAdmin` jest niezarejestrowany. Nie da się uzgodnić wyciągu PayU z systemem, znaleźć płatności „wiszących” w `PENDING` ani ręcznie poprawić statusu. Wpłaty PayU są edytowalne jak ręczne (kwota, rodzaj), bez śladu, kto co zmienił poza `LogEntry`.

Poprawka: zarejestrować `PlatnoscPayU` (tylko do odczytu, filtry po statusie i dacie, akcja „odśwież status z PayU”), `Wplata` (lista z filtrem rejsu i rodzaju) i `WachtaAdmin`. Wpłaty z `rodzaj="payu"` tylko do odczytu w inline.

### W8. Brak ograniczania liczby żądań: spam zgłoszeń, rozsyłanie maili do dowolnych osób, atak na hasło panelu

**Stan (15.11.2026):** częściowo (211ed5a): pole-pułapka w formularzu, django-axes (5 prób na parę użytkownik + IP, blokada 1 h). Pozostaje: limit_req w nginx, 2FA dla kont z danymi wrażliwymi.

Gdzie: `rejs/views.py:16-30`, `zm_zgloszenia/urls.py:22`.

Opis: formularz jest publiczny, bez limitu i bez pułapki na boty. Każde zgłoszenie wysyła długi mail na podany adres. Wystarczy skrypt, żeby zasypać obcą osobę mailami fundacji (zmieniając imię, omija się blokadę duplikatu), zepsuć reputację serwera poczty i zaśmiecić bazę. Logowanie do `/admin/` nie ma limitu prób ani 2FA.

Poprawka: limit w nginx (`limit_req` na `POST /rejs/*/zgloszenie/` i `/admin/login/`), ukryte pole-pułapka w formularzu, `django-axes` dla panelu, mocne hasła i docelowo 2FA (`django-otp`) dla kont z dostępem do danych wrażliwych. CAPTCHA tylko dostępna (bez obrazkowej), bo odbiorcy są niewidomi, więc lepiej pułapka i limit.

### W9. Ogłoszenia wysyłane synchronicznie do wszystkich, także odrzuconych (sprawdzone)

**Stan (15.11.2026):** częściowo (211ed5a): bez odrzuconych, wysyłka po commit, błąd nie cofa ogłoszenia. Pozostaje: kolejka (przy dziesiątkach adresatów i wolnym SMTP pętla nadal działa w żądaniu).

Gdzie: `rejs/signals.py:100-117`.

Opis: pętla wysyła maile w żądaniu administratora. Przy kilkudziesięciu uczestnikach i SMTP ~1 s na mail przekracza się domyślny timeout gunicorna (30 s). Worker zostaje zabity w połowie, transakcja panelu się cofa, ogłoszenia nie ma, część osób dostała mail, a po ponownym zapisie dostają drugi. Ogłoszenie trafia też do osób ze statusem „Odrzucone” (sprawdzone).

Poprawka: wysyłka przez kolejkę po `on_commit` (zob. W2). Adresaci tylko ze statusem innym niż „Odrzucone”, a najlepiej wybór w formularzu ogłoszenia (wszyscy, zakwalifikowani).

### W10. Wstrzykiwanie formuł do Excela z danych uczestników (sprawdzone)

**Stan (15.11.2026):** naprawione (211ed5a).

Gdzie: `rejs/reports/excel.py:41`, `70`, `86`, `169`.

Opis: openpyxl zapisuje tekst zaczynający się od `=` jako formułę. Uczestnik wpisuje w „Uwagi” `=HYPERLINK("http://…","Kliknij")` albo formułę wyciągającą dane z innych komórek. Test na kopii: komórka imienia `=1+1` i uwag `=HYPERLINK(...)` są w pliku formułami. Kto otworzy raport, uruchamia treść podaną przez anonimowego użytkownika.

Poprawka: każdą wartość tekstową z danych użytkownika, która zaczyna się od `=`, `+`, `-`, `@`, tabulatora lub CR, poprzedzać apostrofem albo ustawiać `cell.data_type = "s"`. Formułę wieku (`excel.py:39`) zostawić.

### W11. Przestarzałe i niespójne zależności

**Stan (15.11.2026):** naprawione (211ed5a): Django 5.2.19, bez DRF i django-filter, pyproject zgodny, pip-audit w CI.

Gdzie: `requirements.txt`, `pyproject.toml`.

Opis: Django 5.2.8, a w gałęzi 5.2 LTS jest już 5.2.19 (11 wydań z poprawkami, w tym bezpieczeństwa). `pyproject.toml` wymaga `Django>=5.2.9`, a `requirements.txt` przypina 5.2.8. `gunicorn` dopisano w commicie `5e0b2dd` (równolegle z audytem), ale nadal są tam nieużywane `djangorestframework` i `django-filter` (po usuniętej aplikacji `api/`).

Poprawka: `Django==5.2.19` (albo najnowsze 5.2.x w dniu wdrożenia), usunąć DRF i django-filter, jedno źródło prawdy (albo `uv.lock`, albo `requirements.txt`). Dodać `pip-audit` do CI.

### W12. Szyfrowanie pól: utrata klucza unieruchamia aplikację, brak rotacji, klucz bez kopii

**Stan (15.11.2026):** naprawione w kodzie (211ed5a): MultiFernet i polecenie zaszyfruj_ponownie, „[dane niedostępne]” zamiast 500 bez nadpisania szyfrogramu, czytelny błąd przy braku klucza. Pozostaje: przechowanie klucza w menedżerze haseł fundacji (organizacyjne), szyfrowanie wzroku i uwag.

Gdzie: `rejs/models.py:14-25`, `zm_zgloszenia/settings.py:35`.

Opis: klucz jest wczytywany przy imporcie modeli. Gdy go brakuje, `None.encode()` daje `AttributeError` i nie startuje cała aplikacja, z nieczytelnym komunikatem. Utrata lub zmiana klucza: `fernet.decrypt` rzuca `InvalidToken` przy każdym odczycie `Dane_Dodatkowe`, więc 500 dają strona uczestnika, który podał dane (szablon czyta `masked_pesel`), lista „Dane dodatkowe” w panelu i cały raport rejsu (Crew List czyta `pos4`). Dane są wtedy nie do odzyskania, a kopia bazy bez klucza jest bezużyteczna. Nie ma rotacji (`MultiFernet`). `max_length` na `TextField` nie jest egzekwowany w bazie.

Poprawka:
1. Klucz w menedżerze haseł fundacji (dwie osoby) i osobno od kopii bazy, z procedurą odtworzenia w `docs/`.
2. `MultiFernet([nowy, *stare])` z listą kluczy w `.env` i poleceniem do ponownego zaszyfrowania.
3. Przy błędzie odszyfrowania logować i pokazywać „dane niedostępne” zamiast 500.
4. Jasny komunikat przy braku klucza.
5. Rozważyć szyfrowanie `wzrok` i `uwagi` (dane o zdrowiu).

### W13. Kaskadowe usuwanie kasuje historię finansową

**Stan (15.11.2026):** naprawione (211ed5a): PROTECT dla zgłoszeń, wpłat i płatności, brak usuwania wpłat w panelu. Uprawnienia „delete” tylko dla superużytkownika to ustawienie kont.

Gdzie: `rejs/models.py:135` (`Zgloszenie.rejs` CASCADE), `221-227` (`Wplata.zgloszenie` CASCADE), `323-327` (`PlatnoscPayU` CASCADE).

Opis: usunięcie rejsu (jedno kliknięcie w panelu, z ekranem potwierdzenia) usuwa wszystkie zgłoszenia, wpłaty i płatności PayU. Usunięcie zgłoszenia na prośbę uczestnika (RODO) kasuje też jego wpłaty, a dowody wpłat fundacja musi przechowywać 5 lat (ustawa o rachunkowości).

Poprawka: `on_delete=PROTECT` dla `Wplata` i `PlatnoscPayU` oraz dla `Zgloszenie.rejs`. Zamiast usuwać, anonimizować zgłoszenie (zob. K6). Uprawnienie „delete” dla rejsów i zgłoszeń mieć tylko na koncie superużytkownika.

### W14. Wartości domyślne zapisane jako krotki: status wzroku z góry „widzący” (sprawdzone)

**Stan (15.11.2026):** naprawione (211ed5a): wzrok bez wartości domyślnej z „— wybierz —”, Wplata domyślnie „wplata”, migracja 0032 naprawia zapisane krotki. Suma wpłat sprawdzona testem.

Gdzie: `rejs/models.py:131` (`default=wzrok_statusy[0]`), `217` (`default=rodzaje[1]`), `274` (`default=typ_dokumentu[0]`).

Opis: wartość domyślna to krotka `('WIDZI', 'widzący')`, a nie `'WIDZI'`. W formularzu żadna opcja nie jest oznaczona jako wybrana, więc przeglądarka wybiera pierwszą: „widzący”. Pole „Status wzroku” nie ma pustej opcji „wybierz”, więc osoba niewidoma, która przejdzie dalej bez otwierania listy, zostaje zapisana jako widząca. Zgłoszenie nie jest wtedy rozpatrywane właściwie, a lista do dotacji ministerstwa jest błędna. `Wplata` utworzona w kodzie bez `rodzaj` zapisuje tekst `"('zwrot', 'Zwrot')"` i nie jest liczona w `suma_wplat` (sprawdzone: suma 0).

Poprawka: `default="WIDZI"` lub, lepiej, brak wartości domyślnej i wymagany wybór z pustą opcją „— wybierz —” dla `wzrok`, `plec`, `obecnosc`. `Wplata.rodzaj` domyślnie `"wplata"`, `poz2` domyślnie `"dowod-osobisty"` lub brak. Migracja `AlterField` i sprawdzenie istniejących rekordów (`Wplata.objects.exclude(rodzaj__in=[...])`).

### W15. Brak limitu miejsc i terminu zamknięcia zapisów

**Stan (15.11.2026):** pozostaje: decyzja autora (liczba miejsc, termin zamknięcia zapisów).

Gdzie: `rejs/models.py:28-41`, `rejs/views.py:18`, `rejs/views.py:7-13`.

Opis: model rejsu nie ma liczby miejsc ani daty końca rekrutacji. Zapisy są otwarte do dnia wypłynięcia (`rejs.od < localdate()`), chyba że ktoś ręcznie wyłączy `aktywna_rekrutacja`. Kwalifikacja jest ręczna, więc nadmiar zgłoszeń nie psuje danych, ale nic nie ostrzega przed zakwalifikowaniem większej liczby osób, niż jest koi, a uczestnik może płacić zaliczkę za rejs, który jest już pełny.

Poprawka (do decyzji autora): pola `liczba_miejsc` i `koniec_rekrutacji`. Komunikat na liście rejsów (miejsca, lista rezerwowa) i ostrzeżenie w panelu przy kwalifikowaniu ponad limit.

### W16. Dostępność: obsługa błędów formularza dla czytnika ekranu

**Stan (15.11.2026):** naprawione (211ed5a): fokus na podsumowaniu (static/js/formularz.js), jeden role="alert", „Błąd:” w tytule, wskazówka przy duplikacie. Komunikat o niewysłanym mailu (16.11.2026) to jeden region z nagłówkiem, na który fokus przechodzi raz po wysłaniu formularza, bez `role="alert"`, z ogłoszeniem kopiowania w `aria-live`. Pozostaje: przycisk „wyślij ponownie link” i test z VoiceOverem i NVDA.

Gdzie: `rejs/templates/rejs/zgloszenie_form.html:18-33`, `58-62`, to samo w `dane_dodatkowe_form.html`.

Opis: po błędzie strona przeładowuje się, a fokus zostaje na początku dokumentu. Podsumowanie ma `role="alert"`, ale każdy błąd przy polu też ma `role="alert"`, więc VoiceOver lub NVDA odczytują naraz kilka do kilkunastu komunikatów albo, zależnie od przeglądarki, żaden (alert obecny już przy ładowaniu strony nie zawsze jest ogłaszany). Tytuł strony się nie zmienia, choć dobrą praktyką jest „Błąd: …”. Błąd duplikatu („istnieje już zgłoszenie”) nie ma odnośnika ani wskazówki, co dalej robić (np. „sprawdź maila z linkiem”).

Poprawka: podsumowanie z `tabindex="-1"` i fokusem ustawianym po załadowaniu (`autofocus` na kontenerze albo 2 linie JS). Usunąć `role="alert"` z błędów przy polach (zostają podpięte przez `aria-describedby`, co już jest zrobione dobrze). `<title>` z przedrostkiem „Błąd:” przy błędach. Przy duplikacie link „wyślij mi ponownie link do zgłoszenia”.

### W17. Dostępność: pola daty, listy wyboru, zgoda

**Stan (15.11.2026):** naprawione (211ed5a).

Gdzie: `rejs/forms.py:247-253` (`pos6`), `rejs/forms.py:78-86` (`data_urodzenia`), `rejs/models.py:116`, `120-123` (`plec`, `obecnosc`), `rejs/forms.py` (`rodo`).

Opis:
- „Data ważności dokumentu” ma `type="date"` i jednocześnie `format="%d.%m.%Y"`. Przeglądarka akceptuje tylko `RRRR-MM-DD`, więc po błędzie w innym polu wpisana data znika i trzeba ją podać od nowa. Natywny wybór daty bywa też trudny w obsłudze z VoiceOverem na Macu. Data urodzenia jest zrobiona lepiej (pole tekstowe `dd.mm.rrrr`).
- Listy `plec` i `obecnosc` mają pustą opcję `---------`, którą czytnik odczytuje jako „minus minus minus…”.
- Zgoda RODO nie ma linku do treści, której dotyczy (zob. K6), a wskazówka powtarza etykietę.
- W danych dodatkowych etykiety są małą literą („pesel”), brakuje `autocomplete="off"` i `inputmode="numeric"` dla PESEL-u.

Poprawka: `pos6` jak `data_urodzenia` (pole tekstowe z formatem i wskazówką). Pusta opcja „— wybierz —” (`choices=[("", "— wybierz —"), …]` w formularzu). Etykiety z wielkiej litery. `inputmode="numeric"`, `maxlength="11"` dla PESEL-u.

### W18. Treść i szablony maili z błędami

**Stan (15.11.2026):** naprawione (211ed5a): wspólny szablon z lang="pl", poprawione treści, link w ogłoszeniu, Reply-To.

Gdzie:
- `rejs/templates/emails/zgloszenie_utworzone.txt:25`: zepsuty znacznik `% zgl.rejs.cena - zgl.rejs.zaliczka %}` trafia do maila dosłownie, zamiast kwoty.
- `zgloszenie_utworzone.txt:17`, `:32`: znaczniki HTML (`<a href…>`, `</p>`) w wersji tekstowej.
- `zgloszenie_utworzone.html:6` i `:15`: `</br>` i zabłąkany `\`.
- `zgloszenie_o.html:6-7`: zmienne `finanse.suma_wplat` i `finanse.kwota_do_zaplaty` nie istnieją w kontekście, więc podsumowanie finansów w wersji HTML (tej, którą widzi większość osób) jest puste.
- `wplata.html`: brak stopki z kontaktem.
- `ogloszenie.html:5`: brak linku do zgłoszenia (zmienna `link` jest w kontekście, ale nieużyta), tekst bez `linebreaks`.
- `zgloszenie_o.html:3` i `.txt:3`: link `http://www.zobaczycmorze.pl/zgloszenie/` (stary formularz, bez https).
- Maile HTML nie mają `<html lang="pl">`, więc czytnik w kliencie poczty może czytać polski tekst angielskim głosem.

Poprawka: poprawić szablony. Wspólny szablon bazowy maila z `<html lang="pl">`, nagłówkiem i stopką. Test renderowania każdego szablonu z kontrolą, że w wyniku nie ma `{%`, `%}`, `{{` i `<` w wersji txt (zob. plan testów).

### W19. Raport: wiek na dziś zamiast w dniu rejsu, braki w Crew List, surowe kody (sprawdzone)

**Stan (15.11.2026):** naprawione (211ed5a).

Gdzie: `rejs/reports/excel.py:39`, `rejs/reports/builder.py:136`, `143`, `rejs/reports/excel.py:128-165`, `rejs/models.py:146-154`.

Opis:
- Arkusz „Załoga” liczy wiek formułą `DATEDIF(…;TODAY();"Y")`, więc wynik zmienia się przy każdym otwarciu pliku, a „Crew List” liczy go na dzień generowania (`date.today()`). Do ubezpieczenia i dla armatora liczy się wiek w dniu rejsu, a 17-latek w dniu raportu może mieć 18 lat w dniu wypłynięcia.
- Crew List wylicza `document_expiry`, ale nie ma takiej kolumny w nagłówkach ani w wierszach.
- Wartości są surowymi kodami (`WIDZI`, `mezczyzna`, `ZALOGANT`, `paszport`) zamiast etykiet, a w Crew List „Sex” powinno być `M`/`F`.
- Data urodzenia w „Załodze” jest zapisana jako data z godziną 00:00 bez formatu.
- Nazwa pliku z nazwą rejsu z polskimi znakami albo cudzysłowem daje nagłówek zakodowany MIME (`=?utf-8?b?…`, sprawdzone), który przeglądarki pokazują jako dziwną nazwę.

Poprawka: wiek liczony w Pythonie na `rejs.od` (formuła `DATEDIF(data;DATA(rok;mies;dzień);"Y")` z datą rejsu, jeśli ma zostać w Excelu). Dodać kolumnę ważności dokumentu. `get_*_display()` dla wartości z `choices`. `number_format = "DD.MM.YYYY"`. Nazwę pliku przepuścić przez `slugify` albo zwracać `FileResponse(..., as_attachment=True, filename=...)`, który poprawnie koduje nagłówek.

### W20. Brak konfiguracji logowania: błędy produkcyjne nigdzie nie trafiają

**Stan (15.11.2026):** naprawione (211ed5a). ADMINS trzeba ustawić w .env produkcji.

Gdzie: `zm_zgloszenia/settings.py` (brak `LOGGING`, `ADMINS`, `SERVER_EMAIL`).

Opis: przy `DEBUG=False` domyślna konfiguracja Django wysyła ślady błędów 500 tylko mailem do `ADMINS`, a lista jest pusta, więc 500 nie zostawiają śladu w `journalctl`. Komunikaty `rejs.mailers` (logger.info/exception) też giną. Przy problemach z PayU albo SMTP nie będzie z czego diagnozować.

Poprawka: `LOGGING` z handlerem `StreamHandler` na stderr (gunicorn i journald), poziom INFO dla `rejs`, ERROR dla `django.request`. Opcjonalnie `ADMINS` z adresem fundacji. Nie logować treści formularzy ani PESEL-i.

### W21. Testy w repozytorium się nie uruchamiają i są nieaktualne (sprawdzone)

**Stan (15.11.2026):** naprawione (22c36bf, 211ed5a): 167 testów, GitHub Actions.

Gdzie: `rejs/tests/` (brak `__init__.py`), `rejs/tests/tests.py:10-12`, `rejs/tests/test_payu_webhook.py:50-53`.

Opis: `manage.py test` znajduje 0 testów. Po naprawie importów: 55 testów, 18 OK, 5 nie przechodzi, 32 z błędem. Testy webhooka utrwalają błędny algorytm podpisu (K1). Bez działających testów nie da się bezpiecznie zrobić poprawek z tego audytu w tydzień.

Poprawka: `rejs/tests/__init__.py`, importy `from rejs.admin import …`, daty rejsów liczone względem `date.today()`, pełny zestaw pól. Testy z `docs/PLAN-TESTOW.md`. Uruchamianie w GitHub Actions przy każdym pushu.

---

## Drobne

D1. Dwa nagłówki `h1` na każdej stronie (`rejs/templates/rejs/base.html:15` „Zobaczyć Morze” plus `h1` treści, sprawdzone). Nawigacja nagłówkami w VoiceOverze („następny nagłówek poziomu 1”) trafia najpierw na nazwę serwisu. W nagłówku strony użyć `<p class="site-name">`. **Stan:** naprawione (211ed5a).

D2. Link „Zapisz się na ten rejs” ma `aria-label="Zapisz się na rejs {{ nazwa }}"` (`rejs/templates/rejs/index.html:46-48`). Nazwa dostępna nie zawiera widocznego tekstu (WCAG 2.5.3), a użytkownik sterowania głosem powie „kliknij Zapisz się na ten rejs” i nic się nie stanie. Lepiej: widoczny tekst plus `<span class="sr-only"> {{ nazwa }}</span>`. Linki płatności (`zgloszenie_details.html:101-108`) bez kwoty w treści: „Opłać zaliczkę 500 zł”. **Stan:** naprawione (211ed5a).

D3. Strony PayU nie dziedziczą po `base.html` (`rejs/templates/payu/summary.html`, `error.html`): nie mają linku „przejdź do treści”, wspólnego stylu ani nawigacji, a `error.html` nie ma `viewport`. Brak własnych stron 404 i 500 po polsku (domyślna 500 Django to angielskie „Server Error (500)”). **Stan:** naprawione (211ed5a).

D4. Literówki i teksty: „pesel::” (`zgloszenie_details.html:65`), „Rozmiar Koszulki” (`forms.py` labels), „osobym” (`emails/wplata.*:2`), rozmiar „s” małą literą (`models.py:95`), „santbox” i „protokuł” w `.env.example`. **Stan:** naprawione (211ed5a).

D5. Martwy kod: `rejs/templates/rejs/__*.html` (4 stare szablony), `ExcelExporter.save()`/`filename` (`excel.py:6-11`), warunek `"QUALIFIED"` (`views.py:53`), nieużywane `Wplata.rodzaj_id` (`models.py:219`), `PAYU_API_URL` (`settings.py:202`), zakomentowane `FORCE_SCRIPT_NAME` z hostingiem (`settings.py:205-207`), `aria-required` przy polach, które i tak mają `required`. **Stan:** naprawione (211ed5a).

D6. `.env.example`: opisy pól PayU są zamienione (przy `PAYU_CLIENT_ID` stoi „pos_id”, przy `PAYU_POS_ID` „OAuth client_id”), co grozi pomyleniem kluczy przy konfiguracji produkcji. `DATABASE_URL` jest opisany, ale `settings.py:119-124` go nie czyta. `EMAIL_FILE_PATH` nie jest czytany (zauważone też w `WDROZENIE.md`). **Stan:** naprawione (211ed5a, 216cb21).

D7. W repozytorium jest śledzony katalog `venv/` (4303 pliki z bezwzględnymi ścieżkami i binariami). Usunąć z indeksu (`git rm -r --cached venv`) i dopisać do `.gitignore`. Nieśledzony `staticfiles/` nie zgadza się ze `STATIC_ROOT = BASE_DIR / "static"` (`settings.py:168`): to resztka po starej konfiguracji, do usunięcia. **Stan:** naprawione (211ed5a): venv/ usunięty z indeksu (historia bez zmian), staticfiles/ w .gitignore (katalog lokalny zostawiony).

D8. `Zgloszenie.wiek` używa `date.today()` (czas systemowy serwera, może być UTC) zamiast `timezone.localdate()` (`models.py:148`). Ma znaczenie około północy w dniu urodzin. **Stan:** naprawione (211ed5a).

D9. Telefon: walidator dopuszcza `+` i 15 cyfr (16 znaków, `forms.py:6-9`), a model ma `max_length=15` (`models.py:112-114`), więc numer z maksymalną liczbą cyfr i plusem dostaje mylący błąd długości. **Stan:** naprawione (216cb21).

D10. `UniqueConstraint` na (rejs, imię, nazwisko, email) rozróżnia wielkość liter (`models.py:201-206`), a formularz sprawdza bez niej (`forms.py:153-166`). Przy równoczesnym wysłaniu dwóch zgłoszeń drugie dostaje `IntegrityError` i 500 zamiast komunikatu. **Stan:** naprawione (211ed5a).

D11. `customerIp` na sztywno `127.0.0.1` (`rejs/payu.py:36`). PayU używa tego pola w ocenie ryzyka. Przekazać IP z `X-Forwarded-For` ustawianego przez nginx. `@csrf_exempt` przy `payu_continue` (`views_payu.py:98`) jest zbędne, bo widok obsługuje GET. **Stan:** naprawione (211ed5a).

D12. Token zgłoszenia nie wygasa i nie da się go unieważnić. Link z maila daje bezterminowy dostęp do adresu, telefonu, maskowanego PESEL-u i formularza danych dokumentu. Po rejsie i rozliczeniu ograniczyć widok (albo wymienić token przy anonimizacji). Dodać akcję „wygeneruj nowy link” w panelu na wypadek przesłania maila dalej. **Stan:** częściowo (216cb21, a829f5f): akcja „Wygeneruj nowy link”, anonimizacja wymienia token. Pozostaje: ograniczenie widoku po rejsie.

D13. `masked_pesel` pokazuje pierwsze 2 i ostatnią cyfrę (`models.py:295-297`), a dla wartości krótszych niż 3 znaki daje dziwne wyniki. Wystarczy pokazać 4 ostatnie znaki. **Stan:** naprawione (321397d).

D14. `Wplata.zgloszenie` dopuszcza `NULL` (`models.py:221-227`), a sygnał zakłada, że zgłoszenie jest: wpłata bez zgłoszenia daje `AttributeError` (sprawdzone, `signals.py:83-85`). Ustawić `null=False`. **Stan:** naprawione (211ed5a); migracja 0032 zatrzyma się z komunikatem, jeśli w bazie są wpłaty bez zgłoszenia.

D15. `ZgloszenieAdmin.fieldsets` (`admin.py:123-143`) nie zawiera daty urodzenia, adresu, płci, roli, rozmiaru koszulki, uwag ani udziału w poprzednich rejsach. Koordynator nie zobaczy w formularzu zgłoszenia uwag uczestnika (często zdrowotnych), a rolę zmieni tylko w inline na stronie rejsu. **Stan:** naprawione (211ed5a).

D16. Strona zgłoszenia przekierowuje zakwalifikowanego uczestnika na formularz danych wrażliwych bez wyjaśnienia (`views.py:53-54`). Nie zobaczy płatności ani ogłoszeń, dopóki nie poda PESEL-u. Lepiej pokazać szczegóły z wyraźnym komunikatem i linkiem „Uzupełnij dane do ubezpieczenia”. **Stan:** naprawione (211ed5a).

D17. Formularze odczytują `self.errors` w `__init__` (`forms.py:137`, `273`), przez co walidacja uruchamia się już przy tworzeniu obiektu formularza. Działa, ale jest kruche, bo każda zmiana w `clean()` wykona się w konstruktorze. Lepiej ustawiać `aria-invalid` w szablonie (`{% if field.errors %}`) albo w `BoundField`. **Stan:** naprawione (211ed5a).

D18. Mail o zmianie statusu wychodzi tylko przy „Zakwalifikowany” i „Odrzucone”. Przeniesienie z wachty A do B nie wysyła nic, a dopisanie do wachty wysyła (`signals.py:65-76`). Mailom brakuje nagłówka `Reply-To` z adresem fundacji (`DEFAULT_FROM_EMAIL` to `noreply@`). **Stan:** naprawione (211ed5a).

---

## Do zrobienia przed produkcją (w kolejności)

1. **Sekrety (K2):** potwierdzić, że żadna instancja ani kopia bazy nie używa klucza z `key.txt` ani starego `SECRET_KEY`. Klucz pól i klucz Django zapisać w menedżerze haseł fundacji, osobno od kopii bazy (W12).
2. **Ustawienia produkcyjne (K5, W20):** `DEBUG` domyślnie `False`, twarde wymaganie kluczy, ustawienia HTTPS i proxy, `LOGGING`. Certyfikat TLS na domenie. Kryterium: `check --deploy` bez ostrzeżeń.
3. **Testy (W21):** naprawić uruchamianie, żeby każda następna poprawka miała test (minimum z planu testów, sekcja 1).
4. **PayU (K1, W3-W6):** poprawny podpis, obsługa błędów, `SITE_URL` w adresach, POST zamiast GET, blokady zaliczki i reszty, unikalne `zrodlo_id`, statusy `WAITING_FOR_CONFIRMATION` i `CANCELED`. Przejść pełny test w sandboxie PayU (plan testów, sekcja 5).
5. **Wachty (K3):** poprawić queryset lub zrezygnować z pola członków w inline, zarejestrować `WachtaAdmin`.
6. **Dane wrażliwe w panelu i raporcie (K4, W10):** Crew List tylko z uprawnieniem, maskowanie na listach, `allowed_permissions` dla akcji, zabezpieczenie przed formułami w Excelu.
7. **RODO (K6):** klauzula informacyjna z linkiem do polityki, osobna zgoda na dane o zdrowiu, walidacja daty urodzenia i decyzja w sprawie małoletnich, retencja (choćby ręczna procedura na start i polecenie anonimizacji w ciągu miesiąca).
8. **Maile (W2, W9, W18):** wysyłka po `on_commit` bez rzucania błędów, ogłoszenia bez odrzuconych, poprawione szablony. Prawdziwy SMTP z SPF, DKIM i DMARC dla domeny nadawcy.
9. **Formularz danych dodatkowych (W1):** edycja zamiast 500, walidacja PESEL-u i daty ważności, dostęp tylko dla zakwalifikowanych.
10. **Domyślne wartości (W14):** wymagany świadomy wybór statusu wzroku, poprawione wartości domyślne wpłat z migracją.
11. **Dostępność (W16, W17, D1-D3):** fokus na podsumowaniu błędów, jeden `role="alert"`, pola dat tekstowe, „— wybierz —”, jeden `h1`. Test z VoiceOverem i NVDA według planu testów.
12. **Panel (W7, W13, D15):** panele `PlatnoscPayU` i `Wplata`, `PROTECT` dla wpłat, pełne fieldsety zgłoszenia, konta z minimalnymi uprawnieniami (grupy „koordynator” i „podgląd”).
13. **Zależności (W11, D7):** Django 5.2.19, usunięcie DRF i `venv/` z repo.
14. **Ograniczanie żądań (W8):** `limit_req` w nginx, pułapka w formularzu, `django-axes`.
15. **Raport (W19):** wiek na dzień rejsu, kolumna ważności dokumentu, etykiety zamiast kodów.
16. Decyzja autora o limicie miejsc i terminie zamknięcia zapisów (W15). Pozostałe drobne można zrobić po starcie.
17. Kopia bazy i odtworzenie na czysto (próba odtworzenia z kopii plus klucz) przed wpuszczeniem pierwszych prawdziwych zgłoszeń.
