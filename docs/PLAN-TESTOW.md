# Plan testów „Zobaczyć Morze – zgłoszenia”

Uzupełnia `docs/AUDYT.md`. Oznaczenia K, W i D odsyłają do znalezisk z audytu. Testy oznaczone „(regresja K1)” itp. mają najpierw nie przechodzić na obecnym kodzie, a przejść po poprawce.

Środowiska:
- **lokalne/CI:** `python manage.py test` z ustawieniami testowymi (zmienne środowiskowe zamiast `.env`, `EMAIL_BACKEND` locmem, osobny losowy klucz Fernet na przebieg),
- **instancja testowa:** `http://kacper180.mikrus.xyz:30180/` (opis w `docs/WDROZENIE.md`), docelowo z HTTPS, maile w `journalctl -u zobaczycmorze`, PayU w trybie sandbox,
- **produkcja:** tylko test dymny po wdrożeniu (sekcja 7).

---

## 0. Naprawa uruchamiania istniejących testów (warunek wstępny)

1. Dodać `rejs/tests/__init__.py`.
2. W `rejs/tests/tests.py` zamienić `from .admin`, `.forms`, `.models` na `from rejs.admin` itd.
3. Daty rejsów w danych testowych liczyć względem dziś (`date.today() + timedelta(days=30)`), bo widoki odrzucają rejsy z przeszłości.
4. Wspólna fabryka `utworz_zgloszenie(rejs, **pola)` z kompletem wymaganych pól (`data_urodzenia`, `plec`, `adres`, `kod_pocztowy`, `miejscowosc`, `obecnosc`, `rodo`) w `rejs/tests/fabryki.py`.
5. Klucz Fernet dla testów generować w `conftest` lub w `settings` testowych, nigdy nie brać z repozytorium.
6. GitHub Actions: `python manage.py check`, `makemigrations --check --dry-run`, `test`, `pip-audit` przy każdym pushu i pull requeście.

Stan wyjściowy (15.11.2026): `manage.py test` znajduje 0 testów. Po ręcznej naprawie importów: 55 testów, 18 OK, 5 nie przechodzi, 32 z błędem.

---

## 1. Testy automatyczne do napisania

Każdy punkt to jeden lub kilka testów (`TestCase`). Nazwy plików są propozycją.

### 1.1. Modele i logika (`test_modele.py`)

- `suma_wplat`: wpłaty `wplata` i `payu` się sumują, `zwrot` się odejmuje, brak wpłat daje `0`, wynik to `Decimal`.
- `do_zaplaty`: cena minus suma. Nadpłata daje wartość ujemną, a strona ma wtedy pokazać „nadpłata”, nie „-200 zł”.
- `Wplata` bez podanego `rodzaj` ma domyślnie `"wplata"` i jest liczona w sumie (regresja W14).
- `Zgloszenie` ma domyślny `wzrok` jako kod, nie krotkę, albo nie ma wartości domyślnej i pole jest wymagane (regresja W14).
- `wiek`: urodziny dziś, wczoraj, jutro i 29 lutego. Wiek liczony na `rejs.od` (regresja W19).
- `Rejs.clean`: `od > do` daje błąd.
- `Zgloszenie.clean`: wachta z innego rejsu daje błąd.
- `EncryptedTextField`: zapis i odczyt dają ten sam tekst, a w bazie (surowe `cursor.execute`) nie ma jawnego PESEL-u.
- Odczyt rekordu zaszyfrowanego innym kluczem daje kontrolowany wynik („dane niedostępne”) zamiast 500 (regresja W12).
- `MultiFernet`: rekord zaszyfrowany starym kluczem jest czytelny po dodaniu nowego (jeśli wdrożone).
- `masked_pesel` i `masked_dokument` nie ujawniają więcej niż 4 znaki, a krótkie wartości ich nie wywracają.
- Usunięcie zgłoszenia z wpłatą jest zablokowane (`ProtectedError`) (regresja W13).
- Unikalność `Wplata.zrodlo_id`: druga wpłata z tym samym `zrodlo_id` daje `IntegrityError` (regresja W6).

### 1.2. Formularze (`test_formularze.py`)

`ZgloszenieForm`:
- poprawne dane przechodzą,
- każdy wymagany brak daje błąd przy właściwym polu,
- telefon: `123 456 789`, `+48123456789`, `(12) 345-67-89` są przyjmowane i normalizowane, a `12345`, litery i 17 cyfr są odrzucane,
- telefon z `+` i 15 cyframi daje sensowny komunikat (D9),
- kod pocztowy: `00123` zamienia się na `00-123`, `00-123` jest przyjmowany, a `0012`, `AB-123` i `00-1234` są odrzucane,
- `rodo` niezaznaczone daje komunikat o zgodzie,
- osobna zgoda na dane o zdrowiu (po wdrożeniu K6),
- data urodzenia: format `dd.mm.rrrr` przyjmowany, data z przyszłości odrzucona, wiek poniżej progu daje ścieżkę opiekuna lub błąd (regresja K6),
- duplikat (to samo imię, nazwisko i email na ten sam rejs, wielkość liter bez znaczenia) daje błąd ogólny formularza, a ta sama osoba na inny rejs przechodzi,
- `aria-invalid="true"` i `aria-describedby` z identyfikatorami `-hint` i `-error` są w HTML pola z błędem.

`Dane_DodatkoweForm`:
- PESEL: 11 cyfr z poprawną sumą kontrolną jest przyjmowany, a zła suma, 10 cyfr i litery są odrzucane (regresja W1),
- data ważności z przeszłości lub sprzed końca rejsu jest odrzucana,
- `pos6` zachowuje wpisaną wartość po błędzie w innym polu (regresja W17).

### 1.3. Widoki publiczne (`test_widoki.py`)

- `index`: pokazuje rejsy z aktywną rekrutacją i `od >= dziś`. Ukrywa rejsy nieaktywne i przeszłe.
- `zgloszenie_utworz`:
  - GET daje 200 i formularz,
  - rejs nieaktywny lub przeszły daje przekierowanie na listę,
  - nieistniejący rejs daje 404,
  - poprawny POST tworzy zgłoszenie z `rejs` z URL-a (nie z danych POST), przekierowuje na `zgloszenie/<token>/` i wysyła 1 mail,
  - błędny POST daje 200, nie zapisuje niczego i nie wysyła maila,
  - POST bez tokenu CSRF (`Client(enforce_csrf_checks=True)`) daje 403.
- `zgloszenie_details`:
  - nieprawidłowy UUID daje 404, losowy UUID daje 404,
  - strona nie pokazuje pełnego PESEL-u ani numeru dokumentu (tylko maskę),
  - zakwalifikowany bez danych dodatkowych trafia na formularz danych albo widzi komunikat (zależnie od decyzji z D16).
- `dane_dodatkowe_form`:
  - zgłoszenie niezakwalifikowane lub odrzucone daje 403 albo przekierowanie (regresja W1),
  - pierwszy POST zapisuje dane,
  - drugi POST aktualizuje zamiast dawać 500 (regresja W1),
  - GET przy istniejących danych pokazuje formularz z danymi lub informację „dane zapisane”.
- Strony 404 i 500 są po polsku i mają `lang="pl"` (D3).

### 1.4. PayU: tworzenie zamówienia (`test_payu_zamowienie.py`, mock)

Mockować `rejs.views_payu.PayUClient` (albo `requests.post`/`requests.get` w `rejs.payu`), bez połączeń sieciowych.

- Zaliczka: kwota w `create_order` to `rejs.zaliczka` (z bazy, niezależnie od parametrów żądania), powstaje `PlatnoscPayU` w `PENDING` z `payu_order_id` i następuje przekierowanie na `redirectUri`.
- Reszta przy statusie innym niż „Zakwalifikowany” daje 404. Reszta przy statusie „Zakwalifikowany” to `do_zaplaty`.
- Reszta przy `do_zaplaty <= 0` jest odrzucana bez wywołania PayU (regresja W3).
- Zaliczka przy statusie „Odrzucone” lub już opłaconej jest odrzucana (regresja W3).
- GET na adres płatności nie tworzy zamówienia (po zmianie na POST), a POST bez CSRF daje 403 (regresja W3).
- Ponowne kliknięcie w ciągu 15 minut wykorzystuje istniejące `PENDING` (jeśli wdrożone).
- `notifyUrl` i `continueUrl` zaczynają się od `settings.SITE_URL` (https) i zawierają `reverse("payu_webhook")` (regresja W4).
- `totalAmount` i `unitPrice` to grosze jako int: `Decimal("500.00")` daje `50000`, `Decimal("0.10")` daje `10`.
- Błąd PayU (`HTTPError`, `Timeout`) daje stronę `payu/error.html` z kodem 200 lub 502, nie 500 (regresja W3).

### 1.5. PayU: webhook (`test_payu_webhook.py`, przepisać)

Podpisywać tak, jak robi to PayU: `signature = md5(body + second_key)` w nagłówku `sender=checkout;signature=<hex>;algorithm=MD5;content=DOCUMENT`. Do tego jeden przypadek z `algorithm=SHA-256` i jeden test na stałym przykładzie z dokumentacji PayU (treść, klucz i oczekiwany podpis wpisane na sztywno, żeby test nie liczył podpisu tą samą funkcją co kod).

- Poprawny podpis i `COMPLETED`: płatność `COMPLETED`, 1 wpłata `payu` z kwotą z `PlatnoscPayU`, 1 mail do uczestnika, odpowiedź 200 (regresja K1).
- Ten sam webhook dwa razy daje 1 wpłatę i 1 mail.
- Webhook i `payu_continue` dla tego samego zamówienia dają 1 wpłatę (regresja W6). Dodatkowo test z `TransactionTestCase` i dwoma wątkami, jeśli baza docelowa to PostgreSQL.
- Brak nagłówka daje 403. Zły podpis daje 403. Podpis policzony starą metodą HMAC daje 403.
- Pusty lub brakujący `WEBHOOK_SECRET` daje błąd konfiguracji przy starcie albo 500 bez zapisu, nigdy 200 (regresja K1).
- Niepoprawny JSON z poprawnym podpisem daje 400. Brak `order`, `orderId` lub `status` daje 400 (regresja K1).
- Nieznany `orderId` daje 200 lub 404 bez zapisu (PayU przy 404 ponawia, więc warto ustalić, którą odpowiedź zwracamy).
- `totalAmount` różny od kwoty płatności: brak wpłaty i wpis w logu (regresja K1).
- `CANCELED` daje status anulowany i brak wpłaty. `WAITING_FOR_CONFIRMATION` i `PENDING` dają brak wpłaty i status zgodny ze słownikiem (regresja W5).
- `COMPLETED` po `CANCELED` jest przyjmowany. `CANCELED` po `COMPLETED` nie zmienia zapisanej wpłaty.
- Webhook bez CSRF przechodzi (widok ma `csrf_exempt`).

### 1.6. PayU: powrót uczestnika (`payu_continue`, mock `get_order`)

- `COMPLETED` daje 1 wpłatę i stronę „Dziękujemy za płatność”.
- `PENDING` i `WAITING_FOR_CONFIRMATION` dają „Płatność w trakcie”, a nie „nieudana” (regresja W5).
- `CANCELED` daje „Płatność nieudana” z linkiem do ponowienia.
- Token z innego zgłoszenia przy `platnosc_id` daje 404 (IDOR).
- Błąd PayU daje `payu/error.html`.
- Odpowiedź PayU bez `orders` daje stronę błędu, nie 500.

### 1.7. Maile (`test_maile.py`, `mail.outbox`)

Dla każdego zdarzenia sprawdzić liczbę maili, adresata, temat, obecność linku `SITE_URL + /zgloszenie/<token>/` i brak resztek szablonu (`{%`, `%}`, `{{`, `}}`), a w wersji txt także brak `<`.

- Nowe zgłoszenie: `zgloszenie_utworzone`, kwota zaliczki i reszty (regresja W18, zepsuty znacznik w `.txt:25`).
- Zmiana statusu na „Zakwalifikowany”: `zgloszenie_potwierdzone` z linkiem do uzupełnienia danych.
- Zmiana statusu na „Odrzucone”: `zgloszenie_o` z wypełnionym podsumowaniem finansów w HTML (regresja W18).
- Zmiana na „Niezakwalifikowany”: brak maila. Zapis bez zmiany statusu: brak maila.
- Dopisanie do wachty: `wachta_added`. Ponowny zapis bez zmiany: brak maila. Zapis rejsu w panelu: brak maili (regresja K3).
- Nowa wpłata ręczna i PayU: `wplata` z kwotą i sumą. Zwrot: `wplata_zwrot`. Edycja wpłaty: brak maila.
- Ogłoszenie: maile tylko do nieodrzuconych (regresja W9). Edycja ogłoszenia: brak maili.
- SMTP rzuca wyjątek: zgłoszenie zapisane, uczestnik dostaje stronę zgłoszenia (nie 500), błąd w logu (regresja W2). W panelu zmiana statusu zapisuje się mimo błędu SMTP (regresja W2).
- Maile HTML mają `<html lang="pl">` (W18).
- `SITE_URL` z ukośnikiem na końcu nie daje `//zgloszenie` w linku.

### 1.8. Panel i uprawnienia (`test_admin.py`)

- Zapis strony rejsu bez zmian nie zmienia `wachta_id` żadnego zgłoszenia (regresja K3; na obecnym kodzie test nie przechodzi, sprawdzone).
- Dodanie ogłoszenia przez stronę rejsu nie zmienia wacht (regresja K3).
- Edycja wachty: obecni członkowie są na liście wybranych, dodanie i usunięcie członka działa.
- `/admin/rejs/wachta/`, `/admin/rejs/platnoscpayu/` i `/admin/rejs/wplata/` dają 200 dla superużytkownika (regresja W7).
- Lista „Dane dodatkowe” nie zawiera pełnego PESEL-u ani numeru dokumentu (regresja K4).
- Lista zgłoszeń nie zawiera tokenu ani statusu wzroku (regresja K4).
- Konto tylko z `view_rejs`: akcja raportu niedostępna albo raport bez kolumn dokumentów i bez arkusza Crew List (regresja K4).
- Konto z `export_sensitive_data`: pełny raport.
- Użytkownik niezalogowany: `/admin/` przekierowuje na logowanie. Konto bez `is_staff` nie wchodzi do panelu.
- Usunięcie rejsu z wpłatami jest zablokowane (regresja W13).

### 1.9. Raport Excel (`test_raport.py`, `openpyxl.load_workbook` na odpowiedzi)

- Arkusze: „Załoga”, „Wachty” (gdy są), „Wpłaty” (gdy są), „Dane wrażliwe” (tylko z uprawnieniem), „Crew List”.
- Kolumny „Załogi” w ustalonej kolejności. Wiek liczony na dzień rejsu (regresja W19). Data urodzenia z formatem `DD.MM.YYYY`.
- Crew List: tylko zakwalifikowani, posortowani po nazwisku, numeracja od 1, wiersz nagłówka 8, kolumna ważności dokumentu, płeć `M`/`F`, etykiety zamiast kodów (regresja W19).
- Wartości użytkownika zaczynające się od `=`, `+`, `-` lub `@` są w pliku tekstem (`data_type == "s"`), a nie formułą (regresja W10).
- Wpłaty: daty w czasie warszawskim (wpłata z 23:30 UTC 31.12 ma datę 01.01).
- Nazwa rejsu z polskimi znakami i cudzysłowem daje poprawny nagłówek `Content-Disposition` (`filename*=UTF-8''…`) (W19).
- Zgłoszenie bez danych dodatkowych daje puste komórki w Crew List, nie błąd.

### 1.10. Ustawienia (`test_ustawienia.py`, podprocesy z różnymi zmiennymi)

- Brak `DEBUG` w środowisku daje `DEBUG == False` (regresja K5).
- `DEBUG=False` bez `SECRET_KEY` albo bez `DJANGO_FIELD_ENCRYPTION_KEY`: start się nie udaje z czytelnym komunikatem (regresja K5, W12).
- `check --deploy --fail-level WARNING` z ustawieniami produkcyjnymi przechodzi (regresja K5).
- `makemigrations --check --dry-run` jest czyste (już teraz przechodzi).

### 1.11. Dostępność automatycznie (opcjonalnie, Playwright + axe-core)

Uruchomić `@axe-core/playwright` (albo `pa11y-ci`) na: liście rejsów, formularzu zgłoszenia (pustym i po błędnym wysłaniu), stronie zgłoszenia, formularzu danych dodatkowych i stronach PayU (summary, error). Kryterium: zero naruszeń „serious” i „critical”. Automat wyłapie około 30–40% problemów, więc test ręczny z czytnikiem (sekcja 4) jest obowiązkowy.

---

## 2. Scenariusze ręczne: ścieżka uczestnika

Na instancji testowej. Rejs testowy: aktywna rekrutacja, `od` za 30 dni, cena 1500, zaliczka 500. Adres mailowy, do którego mamy dostęp (albo podgląd w `journalctl`).

### 2.1. Zgłoszenie

1. Otworzyć stronę główną. Oczekiwane: lista z rejsem testowym, termin z polskimi nazwami miesięcy, cena i zaliczka.
2. Kliknąć „Zapisz się na ten rejs”. Oczekiwane: formularz, nagłówek „Zgłoszenie na rejs”, dane rejsu.
3. Wysłać pusty formularz. Oczekiwane: podsumowanie błędów na górze z odnośnikami, każdy błąd po polsku. Kliknięcie odnośnika przenosi fokus do pola.
4. Wpisać telefon `12 345` i kod `0012`. Oczekiwane: konkretne komunikaty o formacie.
5. Wypełnić poprawnie, z kodem `81572` i telefonem `+48 601 000 000`, nie zaznaczać zgody. Oczekiwane: błąd tylko przy zgodzie. Wpisane dane zostają w polach, łącznie z datą urodzenia.
6. Zaznaczyć zgodę i wysłać. Oczekiwane: przekierowanie na „Szczegóły Twojego zgłoszenia”, status „Niezakwalifikowany”, kod zapisany jako `81-572`, telefon bez spacji.
7. Sprawdzić maila. Oczekiwane: temat „Potwierdzenie zgłoszenia na rejs …”, działający link `https://…/zgloszenie/<token>/`, kwota zaliczki 500 zł i reszty 1000 zł (w wersji tekstowej też), brak `{%`, `%}` i znaczników HTML w wersji tekstowej.
8. Wysłać ten sam formularz drugi raz (inną wielkością liter w nazwisku). Oczekiwane: „Na ten rejs istnieje już zgłoszenie dla tej osoby.”
9. Zmienić w adresie strony zgłoszenia ostatni znak tokenu. Oczekiwane: 404 po polsku.

### 2.2. Zaliczka przez PayU (sandbox, szczegóły w sekcji 5)

1. Na stronie zgłoszenia kliknąć „Opłać zaliczkę”. Oczekiwane: przekierowanie na stronę płatności PayU sandbox, kwota 500,00 PLN, opis z nazwą rejsu.
2. Zapłacić testową metodą zakończoną sukcesem. Oczekiwane: powrót na „Dziękujemy za płatność”, kwota 500 zł, ID PayU.
3. Wrócić do zgłoszenia. Oczekiwane: „Suma wpłat: 500 zł”, „Pozostało: 1000 zł”, brak przycisku zaliczki.
4. Mail „Zarejestrowaliśmy nową wpłatę” przychodzi dokładnie raz.
5. W panelu, w zgłoszeniu: jedna wpłata `payu` 500 zł. W panelu płatności PayU (po W7): `COMPLETED`.
6. Powtórzyć płatność i zamknąć kartę PayU po zapłacie, nie wracając do serwisu. Po 1–2 minutach wpłata ma być w systemie (przyszła przez webhook). To jest kluczowy test K1.
7. Płatność anulowana na stronie PayU. Oczekiwane: komunikat „Płatność nieudana” z możliwością ponowienia, brak wpłaty.

### 2.3. Kwalifikacja i dane dodatkowe

1. Administrator zmienia status na „Zakwalifikowany”. Oczekiwane: mail „Potwierdzamy zakwalifikowanie…” z linkiem i poprawnym podsumowaniem finansów.
2. Uczestnik otwiera link. Oczekiwane: formularz danych dodatkowych (albo strona zgłoszenia z wyraźnym komunikatem, zależnie od D16).
3. Wpisać PESEL `12345678901` (zła suma kontrolna). Oczekiwane: błąd (po W1).
4. Wpisać poprawne dane i wysłać. Oczekiwane: powrót na stronę zgłoszenia z maskowanym PESEL-em i dokumentem.
5. Wrócić przyciskiem „wstecz” i wysłać formularz ponownie. Oczekiwane: brak błędu 500, dane zaktualizowane (po W1).
6. Kliknąć „Opłać pozostałą kwotę” i zapłacić w sandboxie. Oczekiwane: suma 1500 zł, „Pozostało 0 zł”, „Opłacono”, brak przycisków płatności.
7. Wejść ręcznie na adres płatności reszty. Oczekiwane: odmowa, bez nowego zamówienia w PayU (po W3).

### 2.4. Odrzucenie

1. Drugi uczestnik po zapłacie zaliczki dostaje status „Odrzucone”. Oczekiwane: mail o odrzuceniu z sumą wpłat 500 zł w wersji HTML i tekstowej.
2. Na stronie zgłoszenia brak przycisków płatności. Wejście na adres płatności zaliczki daje odmowę (po W3).
3. Nowe ogłoszenie dla rejsu nie trafia do odrzuconego (po W9).

---

## 3. Scenariusze ręczne: administrator i raporty

### 3.1. Panel

1. Logowanie na konto koordynatora (nie superużytkownika, grupa z uprawnieniami do rejsów, zgłoszeń i wpłat, bez `export_sensitive_data`).
2. Utworzyć rejs z `od > do`. Oczekiwane: błąd walidacji.
3. Utworzyć wachty „Dziobowa” i „Rufowa”, przydzielić po 2 osoby. Zapisać.
4. Na stronie rejsu dodać ogłoszenie i zapisać. Oczekiwane: wachty bez zmian (K3), maile o ogłoszeniu tylko do nieodrzuconych, brak maili „Dodano do wachty”.
5. Przenieść osobę z wachty do wachty. Oczekiwane: zapis bez błędów. Uczestnik widzi nową wachtę na swojej stronie.
6. Dodać wpłatę ręczną 200 zł (przelew). Oczekiwane: suma i „do zapłaty” przeliczone, mail o wpłacie. Dodać zwrot 200 zł: mail o zwrocie, saldo poprawne.
7. Spróbować edytować wpłatę PayU. Oczekiwane: tylko odczyt (po W7).
8. Spróbować usunąć zgłoszenie z wpłatami, a potem rejs. Oczekiwane: blokada (po W13).
9. Lista „Dane dodatkowe”: tylko maski (K4).
10. Odciąć SMTP (na instancji testowej: błędny `EMAIL_HOST` w `.env` i restart) i zmienić status zgłoszenia. Oczekiwane: zapis się udaje, błąd w `journalctl` (po W2). Przywrócić SMTP.
11. Wylogowanie. Pięć błędnych haseł z rzędu daje blokadę lub opóźnienie (po W8).

### 3.2. Raporty

1. Koordynator bez `export_sensitive_data` generuje raport rejsu. Oczekiwane: brak arkusza „Dane wrażliwe” i brak numerów dokumentów w „Crew List” (K4).
2. Konto z `export_sensitive_data`: komplet arkuszy.
3. Otworzyć plik w Excelu i LibreOffice. Sprawdzić:
   - nazwę pliku (polskie znaki w nazwie rejsu),
   - kolejność kolumn „Załogi”,
   - wiek osoby, która kończy 18 lat między dniem raportu a dniem rejsu (ma być wiek w dniu rejsu, W19),
   - datę urodzenia w formacie DD.MM.RRRR,
   - sumy wpłat zgodne z panelem,
   - czy uwaga uczestnika `=1+1` wyświetla się jako tekst `=1+1`, a nie `2` (W10).
4. Crew List: tylko zakwalifikowani, nagłówki po angielsku, kolumna ważności dokumentu, płeć `M`/`F`, wydruk na jednej szerokości strony A4 poziomo.
5. Raport rejsu bez zgłoszeń i bez wacht generuje się bez błędu.

### 3.3. Przypadki brzegowe

- Rejs zaczynający się dziś: widoczny na liście do końca dnia (czas warszawski), następnego dnia znika, formularz przekierowuje.
- Zgłoszenie wysłane o 23:59 i 00:01 czasu polskiego: poprawna data zgłoszenia w panelu (strefa czasowa).
- Imię i nazwisko z polskimi znakami, apostrofem i myślnikiem (`O'Brien`, `Kowalska-Nowak`, `Żaneta Łęcka`): zapis, mail, raport.
- Bardzo długie uwagi (800 znaków i więcej): komunikat o limicie, a nie obcięcie bez ostrzeżenia.
- Email z plusem (`jan+rejs@…`) i wielkimi literami.
- Dwa zgłoszenia tej samej osoby na dwa różne rejsy: osobne tokeny i osobne rozliczenia.
- Zmiana ceny rejsu po wpłatach: `do_zaplaty` przeliczone. Ustalić, czy to pożądane.
- Uczestnik nadpłaca (wpłata ręczna ponad cenę): strona pokazuje nadpłatę, a nie ujemne „do zapłaty”.
- Podwójne kliknięcie „Wyślij zgłoszenie”: jedno zgłoszenie, brak 500.
- Wyłączony JavaScript: wszystkie formularze działają.
- Powiększenie 200% i 400% (szerokość 320 px): brak przewijania w poziomie, wszystko czytelne.
- Tryb wysokiego kontrastu (Windows) i `prefers-contrast: more` (macOS): fokus i przyciski widoczne.

---

## 4. Test z czytnikiem ekranu

Najlepiej z udziałem 1–2 osób niewidomych lub słabowidzących z grona fundacji, bo to one są użytkownikami. Wariant minimalny to tester, który zna czytnik.

Konfiguracje:
- macOS + Safari + VoiceOver (Cmd+F5), rotor (VO+U),
- iOS + Safari + VoiceOver (wielu uczestników zapisuje się z telefonu),
- Windows + Firefox lub Chrome + NVDA (tryb przeglądania i tryb formularza),
- opcjonalnie Android + TalkBack.

Dla każdej konfiguracji:

1. **Strona główna:** czytnik ogłasza tytuł „Lista Rejsów – Zobaczyć Morze” i język polski (polski syntezator, nie angielski). Link „Przejdź do treści głównej” jest pierwszy w kolejności Tab i działa. Rotor „Nagłówki”: jeden `h1` „Dostępne rejsy” (D1), rejsy jako `h2`. Rotor „Punkty orientacyjne”: banner, nawigacja, główna, stopka. Lista rejsów ogłaszana jako lista z liczbą elementów. Termin czytany jako data. Strzałka `→` w trasie czytana sensownie albo zamieniona na „do”.
2. **Link zapisu:** w rotorze linków nazwa jednoznacznie wskazuje rejs. Sterowanie głosem (Voice Control: „kliknij Zapisz się na ten rejs”) działa (D2).
3. **Formularz, przejście Tabem:** kolejność zgodna z wizualną, każde pole ma etykietę, informację „wymagane” (tylko raz, bez dublowania „gwiazdką, pole wymagane, wymagane”) i odczytaną wskazówkę formatu. Listy wyboru (płeć, status wzroku, udział, rozmiar): da się je otworzyć i wybrać. Status wzroku nie jest wybrany z góry (W14), pusta opcja czytana jako „wybierz”, a nie „minus minus” (W17). Checkbox zgody czytany razem z treścią i linkiem do polityki (K6).
4. **Data urodzenia:** wpisanie `05.10.1990` z klawiatury bez wybieraka daty. Na iOS klawiatura numeryczna.
5. **Błędy:** wysłać formularz z 3 błędami. Oczekiwane: czytnik od razu ogłasza „Formularz zawiera błędy” (fokus na podsumowaniu, W16), a nie kilkanaście komunikatów naraz. Odnośnik z podsumowania przenosi do pola, czytnik ogłasza etykietę, „nieprawidłowe” i treść błędu. Poprawienie pola i ponowne wysłanie: wpisane wcześniej dane są na miejscu.
6. **Strona zgłoszenia:** status ogłaszany raz i zrozumiale. Lista definicji (dt/dd) czytana jako pary „Imię: Jan”. Kwoty czytane z „zł”. Przyciski płatności z kwotą w nazwie. „pesel::” poprawione (D4).
7. **Płatność PayU:** przejście na stronę PayU i powrót. Strona podsumowania ma tytuł, nagłówek z wynikiem płatności, link powrotu i ten sam układ co reszta serwisu (D3). Ocenić też dostępność samej bramki PayU z czytnikiem. Na nią nie mamy wpływu, ale jeśli jest nieużywalna, uczestnicy muszą wiedzieć o przelewie tradycyjnym (dane do przelewu na stronie zgłoszenia, nie tylko w mailu).
8. **Formularz danych dodatkowych:** wszystkie pola jak w p. 3. Data ważności wpisywana tekstem (W17). Po wysłaniu jasne potwierdzenie.
9. **Maile:** otworzyć mail powitalny w Apple Mail lub iOS Mail i w Outlooku lub Thunderbirdzie z czytnikiem. Polski głos, link opisany słowami, a nie samym adresem. Numer konta czytelny (do skopiowania).
10. **Klawiatura bez czytnika:** cała ścieżka tylko klawiaturą, fokus zawsze widoczny i nigdy nie gubi się na stronie.

Wynik zapisać w tabeli: konfiguracja, krok, OK lub problem, opis, waga. Każdy problem w krokach 3–8, który uniemożliwia wysłanie formularza lub płatność, blokuje produkcję.

---

## 5. Test płatności w sandboxie PayU

Przygotowanie:
1. Konto sandbox PayU (rejestracja na `secure.snd.payu.com`), punkt płatności typu REST API (Checkout). Z konfiguracji punktu: `POS ID` do `PAYU_POS_ID`, `OAuth client_id` do `PAYU_CLIENT_ID`, `OAuth client_secret` do `PAYU_CLIENT_SECRET`, „Drugi klucz (MD5)” do `WEBHOOK_SECRET`. Uwaga: opisy w `.env.example` są zamienione (D6).
2. W punkcie płatności włączyć automatyczny odbiór płatności. Bez tego status zostaje `WAITING_FOR_CONFIRMATION` (W5).
3. `PAYU_ENV=sandbox`, `SITE_URL` ustawiony na publiczny adres instancji testowej. `notifyUrl` musi być osiągalny z internetu: sprawdzić, czy PayU sandbox akceptuje adres z portem 30180 i bez HTTPS. Jeśli nie, potrzebna domena z certyfikatem albo tymczasowy tunel.
4. Podgląd logów: `journalctl -u zobaczycmorze -f` i log nginx dla `/payu/webhook/` (kody odpowiedzi).

Przypadki (dane testowych kart i metod „Test PBL” z aktualnej dokumentacji PayU, sekcja testowania w sandboxie):

- P1. Płatność kartą testową zakończona sukcesem, z powrotem na stronę. Oczekiwane: `COMPLETED`, 1 wpłata, 1 mail, webhook w logu nginx z kodem 200.
- P2. Jak P1, ale karta PayU zamknięta przed powrotem. Oczekiwane: Wpłata pojawia się po samym webhooku (K1).
- P3. Płatność odrzucona (karta testowa z odmową). Oczekiwane: Brak wpłaty, status anulowany, strona „nieudana”.
- P4. Anulowanie na stronie PayU („Wróć do sklepu”). Oczekiwane: Jak P3.
- P5. Szybka metoda testowa (PBL) z opóźnionym potwierdzeniem. Oczekiwane: Najpierw „w trakcie”, potem `COMPLETED` po webhooku.
- P6. Podwójny webhook (PayU ponawia powiadomienia; można też odtworzyć zapisane żądanie `curl`em z tym samym nagłówkiem). Oczekiwane: 1 wpłata, 1 mail.
- P7. Webhook ze zmienionym jednym bajtem treści (`curl`). Oczekiwane: 403, brak zmian.
- P8. Zaliczka, potem reszta. Oczekiwane: Suma 1500 zł, dwie wpłaty PayU, „Opłacono”.
- P9. Próba zapłaty reszty przy 0 zł do zapłaty. Oczekiwane: Odmowa po naszej stronie, brak zamówienia w panelu PayU.
- P10. Zwrot zrobiony w panelu PayU. Oczekiwane: Ustalić procedurę: zwrot w PayU plus ręczna „Wpłata: zwrot” w naszym panelu. Sprawdzić maila o zwrocie.
- P11. Uzgodnienie: lista transakcji w panelu PayU sandbox i w naszym panelu `PlatnoscPayU`/`Wplata`. Oczekiwane: Zgodne co do liczby, kwot i statusów.

Po teście: przełączenie na produkcję tylko przez zmianę zmiennych w `.env` (`PAYU_ENV=production` i nowe klucze z produkcyjnego punktu płatności), a potem płatność na 1 zł z prawdziwej karty (rejs testowy z zaliczką 1 zł, ukryty) i zwrot.

---

## 6. Bezpieczeństwo: testy ręczne

- `curl -I https://…/`: nagłówki `Strict-Transport-Security`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`. Ciasteczka `sessionid` i `csrftoken` z `Secure` i `HttpOnly` (dla sesji).
- `http://…` przekierowuje na `https://`.
- Nieistniejący adres daje 404 bez śladu stosu (DEBUG wyłączony).
- `Host: evil.example` daje 400.
- Formularz POST bez CSRF (`curl` bez tokenu) daje 403.
- 30 zgłoszeń w minutę z jednego IP: limit zadziała (po W8).
- Brute-force `/admin/login/`: blokada (po W8).
- Konto tylko do podglądu nie widzi pełnych PESEL-i ani numerów dokumentów (K4).
- Kopia bazy: odczyt `rejs_dane_dodatkowe` z pliku `db.sqlite3` pokazuje tylko szyfrogramy. Próba odtworzenia z kopii na czystej maszynie z kluczem z menedżera haseł się udaje.
- `git log --all -p | gitleaks detect --pipe` (albo `gitleaks detect`) nie znajduje nowych sekretów poza znanymi i unieważnionymi z K2.
- `pip-audit -r requirements.txt` bez znanych podatności.

---

## 7. Kryteria gotowości na produkcję

Wszystkie muszą być spełnione:

1. Wszystkie znaleziska krytyczne (K1–K6) zamknięte i potwierdzone testem automatycznym lub opisanym testem ręcznym.
2. Z ważnych zamknięte co najmniej: W1, W2, W3, W4, W5, W6, W10, W11, W14, W16, W17, W18, W20, W21. Pozostałe ważne mają właściciela i termin (W15 i W19 przed pierwszym raportem dla armatora).
3. `python manage.py test` przechodzi w całości w CI. Pokrycie testami `rejs/views*.py`, `payu_verify.py`, `signals.py` i `reports/` co najmniej 80% (`coverage`).
4. `makemigrations --check` czyste, migracje przetestowane na kopii danych testowych.
5. `check --deploy --fail-level WARNING` bez ostrzeżeń na ustawieniach produkcyjnych. HTTPS z ważnym certyfikatem.
6. Sandbox PayU: przypadki P1–P9 i P11 zaliczone. Produkcyjna płatność 1 zł z zwrotem zaliczona.
7. Test z czytnikiem ekranu: co najmniej VoiceOver na iOS i NVDA na Windows, przez całą ścieżkę z sekcji 4, bez problemów blokujących. Najlepiej potwierdzony przez co najmniej jedną osobę niewidomą.
8. Maile: prawdziwy SMTP z SPF, DKIM i DMARC. Każdy z 7 szablonów wysłany testowo i sprawdzony w Gmailu i Apple Mail (nie trafia do spamu, wersje HTML i tekstowa poprawne).
9. RODO: klauzula i polityka prywatności opublikowane i zaakceptowane przez fundację. Osobna zgoda na dane o zdrowiu. Spisana procedura retencji i usuwania.
10. Kopie: codzienna kopia bazy działa (już jest na instancji testowej), klucz szyfrowania jest w menedżerze haseł u dwóch osób, odtworzenie z kopii przetestowane.
11. Logi: błąd 500 wywołany celowo widać w `journalctl`.
12. Konta panelu: osobne konta imienne, grupy z minimalnymi uprawnieniami, superużytkownik tylko dla administratora technicznego, mocne hasła.

### Test dymny po wdrożeniu na produkcję (15 minut)

1. Strona główna przez HTTPS, poprawny certyfikat.
2. Zgłoszenie na ukryty rejs testowy, mail dochodzi, link w mailu prowadzi do HTTPS i domeny produkcyjnej.
3. Płatność 1 zł, wpłata i mail, zwrot w panelu PayU.
4. Logowanie do panelu, raport rejsu testowego.
5. Usunięcie lub anonimizacja danych testowych, wyłączenie rejsu testowego.
