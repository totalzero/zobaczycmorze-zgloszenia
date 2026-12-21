# Przegląd modułu PayU (21.12.2026)

Autor: Radosław Smolka

Pliki: rejs/payu.py (klient API), rejs/payu_verify.py (podpis powiadomień), rejs/views_payu.py (zapłać, webhook, powrót), rejs/platnosci.py (zapis statusu i wpłaty), rejs/konfiguracja.py (klucze z panelu lub .env), szablon rejs/zgloszenie_details.html (przyciski).

## Ocena ogólna

Rdzeń jest zrobiony porządnie: kwota zawsze z bazy, podpis powiadomień liczony zgodnie z dokumentacją PayU i porównywany bezpiecznie, jedna wpłata na jedno zamówienie (blokada wiersza i unikalny zrodlo_id), spóźnione CANCELED nie cofa COMPLETED, sprawdzanie kwoty i waluty z powiadomienia, zakładanie zamówienia tylko POST-em z CSRF, 20 testów webhooka przechodzi. Adres powiadomień https://zobaczycmorze.pl/zgloszenia/payu/webhook/ jest osiągalny z internetu.

## Stan na produkcji

Klucze PayU w .env to zaślepki (abcdef i 999999), PAYU_ENV=sandbox. Ponieważ panel uznaje PayU za włączone, gdy pola są niepuste, uczestnicy widzą przycisk „Opłać zaliczkę przez PayU”, a po kliknięciu dostają błąd. Już się zdarzyło: 6.12 i 8.12 cztery próby zapłaty zaliczki 1000 zł (status CANCELED, bez zamówienia w PayU). W bazie jest też 227 starych płatności NEW z marca do sierpnia 2026 (56 zgłoszeń), żadna z numerem zamówienia PayU, i zero wpłat PayU: w starej wersji PayU na produkcji nigdy nie zadziałało.

## Stan 21.12.2026 wieczór

Zaślepki kluczy usunięte z .env na produkcji (kopia ~/kopie/env-przed-payu-2026-12-21), przycisk PayU zniknął. Usunięta też stara sklejona linia PAYU_API_URL=…SECRET_KEY=… (nieużywana). Punkty 1–12 zrobione w kodzie z testami (263 testy). Punkt 4: zwrot trafia do Dziennika zdarzeń, wpis „Zwrot” w zgłoszeniu dalej ręcznie. Punkt 9: platforma sama odbiera płatności WAITING_FOR_CONFIRMATION, więc autoodbiór w punkcie PayU nie jest konieczny (ale zalecany). Nowy cron: manage.py uzgodnij_payu co 15 minut. Zostały punkty 13–16 i sprawy po stronie fundacji.

## Lista poprawek

### Pilne (przed podpięciem prawdziwych kluczy, część od razu)

1. Ukryć przycisk PayU, dopóki nie ma prawdziwych kluczy: usunąć zaślepki z .env na produkcji (od razu) i zmienić payu_wlaczone tak, żeby nie wystarczały niepuste pola, tylko udane pobranie tokenu (sprawdzenie przy zapisie Ustawień, wynik zapamiętany).
2. Przycisk „Sprawdź połączenie z PayU” w Ustawieniach: pobranie tokenu OAuth i informacja, czy klucze i środowisko (sandbox czy produkcja) pasują.
3. Ta sama blokada po stronie serwera co w szablonie: widok zaplac odmawia dziś tylko przy Odrzuconym, a przycisk jest ukryty też przy Rezygnacji, Rezerwowej i po rejsie. Ręcznie wysłany formularz przejdzie.
4. Powiadomienia o zwrotach: PayU wysyła je w innym kształcie (pole refund zamiast order), nasz webhook odpowiada 400 i PayU ponawia je w kółko. Przyjąć z kodem 200, zapisać w Zdarzeniach i dać znać księgowemu (zwrot w naszym panelu zostaje ręczny albo dopisujemy go automatycznie, do decyzji).
5. Sprawdzać statusCode SUCCESS w odpowiedzi na założenie zamówienia (dziś brany jest redirectUri bez sprawdzenia).

### Ważne

6. extOrderId (np. ZM-<numer płatności>) w zamówieniu: w panelu PayU od razu widać, które zgłoszenie, i łatwo uzgodnić wyciąg z naszą listą.
7. Uzgadnianie w cronie: płatności W toku starsze niż np. 30 minut sprawdzane w PayU (get_order), gdyby powiadomienie nie doszło. Dziś bez powiadomienia i bez powrotu uczestnika wpłata nigdy się nie zapisze.
8. Anulowanie starszego zamówienia W toku, gdy uczestnik zakłada nowe (po 15 minutach albo przy innej kwocie). Dziś stare zamówienie da się dalej opłacić i wychodzi podwójna wpłata.
9. Autoodbiór płatności w konfiguracji punktu PayU musi być włączony: kod nie potwierdza płatności WAITING_FOR_CONFIRMATION, więc bez autoodbioru wiszą i PayU sam je anuluje. Do sprawdzenia w panelu PayU (albo dopisać potwierdzanie).
10. Powrót uczestnika też porównuje kwotę z PayU z zapisaną (webhook już to robi).
11. Dane kupującego w zamówieniu: imię, nazwisko i language pl, żeby strona PayU była po polsku i wypełniona.
12. Odczyt nagłówka podpisu także w wariancie X-OpenPayU-Signature.

### Porządkowe

13. Sprzątnięcie 227 starych płatności NEW bez numeru zamówienia (po kopii bazy, za zgodą autora).
14. Adres IP klienta: na cyber_Folks nie ma nginx z X-Real-IP, więc nagłówek może podać sam klient. To tylko informacja dla systemu antyfraudowego PayU, ale lepiej brać REMOTE_ADDR albo zaufany nagłówek serwera.
15. Testy: dopisać testy widoku zaplac i payu_continue (dziś jest głównie webhook) i test powiadomienia o zwrocie.
16. Token OAuth pobierany przy każdym żądaniu: przy tej skali bez znaczenia, można zostawić.

## Poza kodem (fundacja i PayU)

- Umowa z PayU i punkt płatności typu REST API (Checkout) na produkcji; z niego POS ID, client_id, client_secret i drugi klucz (MD5), wpisane w panelu w Ustawieniach, środowisko „production”.
- W konfiguracji punktu: adres powiadomień jak wyżej, autoodbiór włączony.
- PayU przy akceptacji sprawdza stronę: regulamin z zasadami płatności i zwrotów, dane fundacji, kontakt, informacja o PayU jako operatorze płatności. Te treści muszą być na zobaczycmorze.pl.
- Ustalić procedurę zwrotów (zwrot w panelu PayU i wpis „Zwrot” u nas).
- Pierwsza prawdziwa płatność próbna na małą kwotę, potem zwrot.

## Punkt powrotu (22.12.2026)

Zrobione 21.12: przegląd, zaślepki usunięte z .env produkcji, punkty 1–12 wdrożone (053d8ca), cron uzgodnij_payu co 15 min, test na publicznym sandboksie PayU (założenie, odczyt, anulowanie). PayU na produkcji wyłączone, dopóki nie ma prawdziwych kluczy.

Do zrobienia:

1. Fundacja: umowa z PayU, punkt płatności REST API (Checkout), cztery klucze (POS ID, client_id, client_secret, drugi klucz MD5), środowisko „production”; w punkcie adres powiadomień https://zobaczycmorze.pl/zgloszenia/payu/webhook/ i najlepiej autoodbiór.
2. Fundacja: regulamin płatności i zwrotów, dane fundacji i informacja o PayU na zobaczycmorze.pl (PayU sprawdza przed akceptacją); procedura zwrotów (zwrot w panelu PayU + ręczny wpis „Zwrot” w zgłoszeniu).
3. Po otrzymaniu kluczy: wpisać w Ustawieniach (zapis sam sprawdza połączenie), płatność próbna na małą kwotę i zwrot, porównanie z panelem PayU.
4. Kod, punkty 13–16: sprzątnięcie 227 starych płatności NEW bez zamówienia (po kopii, za zgodą autora), adres IP klienta (REMOTE_ADDR zamiast X-Real-IP na cyber_Folks), testy widoków zapłaty i powrotu (częściowo już są), token OAuth (zostawić).
5. Do decyzji: czy zwrot z powiadomienia PayU ma sam dopisywać wpis „Zwrot” w zgłoszeniu.
