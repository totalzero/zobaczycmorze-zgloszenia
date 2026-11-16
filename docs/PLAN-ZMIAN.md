# Plan zmian przed produkcją

Termin: nowa platforma na serwerze produkcyjnym do piątku 20.11.2026, najpóźniej do niedzieli 22.11.2026.
Etap: planowanie z autorem. Najpierw pełny przegląd kodu, potem omówienie każdej zmiany i sposobu wdrożenia, dopiero potem kod.

## Ustalenia
- Serwer kacper180 (port 30180) jest testowy, dane w starej bazie są testowe (pisane przez autora). Wyciek klucza z historii repo nie dotyczył prawdziwych danych; produkcja i tak dostaje nowe klucze.
- Archiwizacja dotyczy produkcji: funkcja archiwizacji rejsów razem z uczestnikami. Rejs po dacie końca automatycznie przechodzi do archiwum. Podgląd archiwum: administrator, kapitan i konta upoważnione. Roli kapitana jeszcze nie ma.
- Dostęp do serwera produkcyjnego: klucz SSH z kacper180 dopisany na produkcji. Hasła nie przez czat.
- 16.11.2026: autor ma serwer produkcyjny, ale jeszcze nie ma do niego danych dostępowych.

## Zrobione (lokalne commity, bez pusha)
- Audyt i poprawki: docs/AUDYT.md (stan każdego znaleziska), testy: 178 przechodzi.
- Komunikat i treść maila na stronie zgłoszenia, gdy mail się nie wyśle; ponowna wysyłka z panelu.

## Do omówienia
- Pełna lista nowych funkcji i zmian od autora (zapowiedział więcej).
- Archiwizacja: szczegóły (co widać w archiwum, czy kapitan widzi tylko swoje rejsy, eksport, czy i kiedy anonimizacja).
- Produkcja: gdzie i jaka domena (HTTPS), PostgreSQL czy SQLite, SMTP, klucze PayU, treść klauzuli RODO.
- Repo: wypchnięcie lokalnych commitów na GitHub; czy przepisywać historię albo uczynić repo prywatnym.
- Kolejność prac i plan wdrożenia na produkcję z próbą generalną.

## Przegląd kodu (16.11.2026)
Przeczytany cały kod aplikacji (modele, widoki, panel, formularze, sygnały, maile, PayU, raporty, komendy, ustawienia, szablony). Stan: 178 testów przechodzi, 14 lokalnych commitów przed origin/main, instancja testowa działa.

Jak jest zbudowana: jedna aplikacja `rejs`. Uczestnik nie ma konta, wszystko idzie przez tajny link ze zgłoszenia (token UUID). Cała obsługa po stronie fundacji to panel administracyjny Django; poza superużytkownikiem nie ma ról, jest tylko jedno własne uprawnienie (export_sensitive_data do PESEL-i i dokumentów). Maile wychodzą z sygnałów po zapisie (zgłoszenie, zmiana statusu, wachta, wpłata, ogłoszenie).

Rzeczy ważne dla planu, których nie było w audycie albo które zmieniają się przez nowe funkcje:
- Archiwum a retencja danych: komenda anonimizuj_dane anonimizuje zgłoszenia 365 dni po rejsie i usuwa PESEL-e i dokumenty po 30 dniach. Archiwum „rejsu z uczestnikami” po roku pokaże więc „Zanonimizowano #12”. Trzeba ustalić, co archiwum ma pokazywać i jak długo (to też treść klauzuli RODO).
- Rola kapitana: w kodzie nie ma przypisania osoby do rejsu. Najprościej: kapitan to konto w panelu z grupą „Kapitan” i polem „kapitan” (lub kilku) przy rejsie; panel filtruje mu rejsy i zgłoszenia do swoich, tylko podgląd. Do ustalenia, czy kapitan widzi też bieżące rejsy (lista załogi, wachty), czy tylko archiwum, i czy widzi dane wrażliwe (Crew List z dokumentami).
- Grupy uprawnień: dziś każdy pracownik fundacji z dostępem do panelu dostaje uprawnienia ręcznie. Warto od razu przygotować grupy (np. koordynator, księgowość, kapitan, podgląd archiwum) komendą lub migracją.
- Treści na sztywno w szablonach: numer konta, adres fundacji, telefon do Roberta, termin 15 dni na zaliczkę, adres fundacja@... w kilku miejscach. Zmiana wymaga programisty; można przenieść do ustawień albo do pól rejsu.
- Wpłaty ręczne mają datę wpisania do panelu, nie datę przelewu (data ustawiana automatycznie). Przy uzgadnianiu z wyciągiem to przeszkadza.
- Statusy: tylko niezakwalifikowany, zakwalifikowany, odrzucone. Nie ma rezygnacji ani listy rezerwowej; z W15 (limit miejsc, termin zapisów) to jeden temat.
- Mail wspomina o orzeczeniu o niepełnosprawności, ale system go nie zbiera (świadomie brak uploadu plików; jeśli ma być, to dane szczególnej kategorii).
- Ogłoszenie wysyła maile do całego rejsu w jednym żądaniu panelu; przy wolnym SMTP zapis ogłoszenia może trwać długo (W9 częściowo).
- Wyszukiwarka zgłoszeń w panelu szuka tylko po imieniu i nazwisku, nie po mailu ani telefonie.
- Strona uczestnika działa bez końca także po rejsie (D12 częściowo); przy archiwizacji można ją ograniczyć.

## Do zrobienia (stan 16.11.2026, wieczór; temat odłożony na rzecz innego)
Pytania do autora, od których zależy dalsza praca:
1. Pełna lista nowych funkcji i zmian (zapowiedziana, jeszcze nie podana). Potem ułożyć kolejność pod termin 20–22.11.
2. Archiwum: kapitan widzi tylko swoje rejsy czy całe archiwum; jak długo dane uczestników są widoczne w archiwum przed anonimizacją (zmienić RETENCJA_ZGLOSZEN_DNI albo wyłączyć anonimizację dla archiwum).
3. Dane dostępowe do serwera produkcyjnego i domena: potem HTTPS, PostgreSQL czy SQLite, SMTP, klucze PayU (sandbox, potem produkcja).
4. Repo: zgoda na push lokalnych commitów; czy repo prywatne lub przepisanie historii (K2).
5. Treść klauzuli RODO i polityki prywatności od fundacji.

Propozycje do omówienia (z przeglądu kodu):
- Archiwizacja: rejs po dacie końca znika z bieżącej listy w panelu i trafia do osobnej sekcji „Archiwum rejsów” (tylko podgląd), razem ze zgłoszeniami, wpłatami i wachtami.
- Rola kapitana: grupa „Kapitan” i pole kapitana przy rejsie, panel filtruje do jego rejsów.
- Gotowe grupy uprawnień zakładane komendą (koordynator, księgowość, kapitan, podgląd archiwum).
- Dane fundacji z szablonów maili (konto, adres, telefon, termin zaliczki) do ustawień albo do pól rejsu.
- Data przelewu przy wpłacie ręcznej (pole edytowalne, domyślnie dziś).
- Statusy rezygnacja i lista rezerwowa; limit miejsc i termin zapisów (W15).
- Wyszukiwanie zgłoszeń po mailu i telefonie.
- Ograniczenie strony uczestnika po rejsie (D12).
- Wysyłka ogłoszeń w tle albo partiami (W9).
- Orzeczenie o niepełnosprawności: czy system ma je zbierać (upload danych szczególnej kategorii) czy zostaje poza systemem.

Wdrożenie produkcyjne (po otrzymaniu dostępu): klucz SSH z kacper180, nowe SECRET_KEY i klucz pól, próba generalna na instancji testowej, kopia bazy, cron anonimizacji i kopii, test PayU w sandboxie, test z VoiceOverem.
