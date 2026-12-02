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

## Lista zmian od autora (20.11.2026) i propozycje
Kod dopiero po zatwierdzeniu planu. Produkcja: MySQL, inna konfiguracja niż test; autor zorganizuje dostęp SSH.

1. Konfiguracja w panelu zamiast .env. Do panelu (jeden rekord „Ustawienia”, edytuje tylko rola Administrator, każda zmiana w dzienniku): klucze PayU i środowisko sandbox/produkcja, SMTP, adres nadawcy, Reply-To, adresy powiadomień i raportów błędów, SITE_URL, polityka prywatności, okresy retencji, dane fundacji z szablonów (konto, adres, telefon, termin zaliczki). Sekrety w panelu tylko do wpisania, nigdy do odczytu (widać „ustawiony, zmieniony dnia…”), w bazie zaszyfrowane. Przyciski „wyślij mail testowy” i „sprawdź połączenie z PayU”. W .env zostaje tylko to, czego nie da się trzymać w bazie: SECRET_KEY, dane bazy MySQL, ALLOWED_HOSTS i CSRF, DEBUG/HTTPS, klucz do szyfrowania sekretów ustawień. Wartości z .env, jeśli są, działają jako zapas przy pierwszym uruchomieniu.
2. Szyfrowanie danych wrażliwych, wersja bezpieczniejsza. Dziś: Fernet, klucz w .env na tym samym serwerze co baza, więc włamanie na serwer = wszystkie PESEL-e. Propozycja: szyfrowanie kluczem publicznym (X25519 + AES-GCM z biblioteki cryptography). Serwer ma tylko klucz publiczny: szyfruje przy zapisie, sam odszyfrować nie umie. Klucz prywatny w bazie zaszyfrowany osobno hasłem do danych wrażliwych każdej upoważnionej osoby (scrypt/Argon2), plus kopia awaryjna na papierze w sejfie fundacji. Odszyfrowanie (Crew List, podgląd PESEL) wymaga wpisania tego hasła, klucz żyje w pamięci tylko na czas jednego żądania albo krótkiej sesji. Dodatkowo: wiązanie szyfrogramu z rekordem i polem (AAD), dziennik każdego odczytu i eksportu danych wrażliwych, szyfrowane kopie bazy, migracja istniejących danych komendą. Koszt: utrata wszystkich haseł i kopii awaryjnej = utrata danych; nowa osoba dostaje dostęp od kogoś już upoważnionego.
3. Role kont w panelu (grupy zakładane migracją): Administrator (wszystko, ustawienia, konta), Koordynator (rejsy, zgłoszenia, statusy, wachty, ogłoszenia), Księgowy (wpłaty, PayU, raporty finansowe, bez danych wrażliwych), Kapitan (swoje rejsy, lista załogi, wachty, tylko podgląd; dane wrażliwe do ustalenia), Podgląd archiwum. Role załogantów: dziś załogant, oficer wachty, starszy oficer; autor sprawdza, czego brakuje.
4. MySQL na produkcji: sterownik mysqlclient, utf8mb4, testy na MySQL (porównania tekstu bez wielkości liter, strefy czasu), migracja danych jeśli produkcja ma coś w bazie.

Propozycje dodatkowe (do wyboru przez autora):
- Logowanie dwuskładnikowe (TOTP) do panelu, obowiązkowe dla ról z dostępem do danych wrażliwych.
- Dziennik zmian widoczny w panelu: kto zmienił status, wpłatę, ustawienia, kto pobrał dane wrażliwe.
- Szablony maili edytowalne w panelu.
- Automatyczne przypomnienia mailem o zaliczce i dopłacie przed terminem.
- Limit miejsc, termin zapisów, lista rezerwowa, rezygnacja uczestnika z jego linku (W15).
- Archiwizacja rejsów (ustalona wcześniej) i ograniczenie strony uczestnika po rejsie.
- Data przelewu przy wpłacie ręcznej, wyszukiwanie zgłoszeń po mailu i telefonie, wysyłka ogłoszeń w tle.
- Automatyczne szyfrowane kopie bazy i powiadomienie o błędach.

### Ustalenia z rozmowy 20.11.2026 (zmiany robione jednym rzutem po pełnym omówieniu)
- Szablony maili muszą być edytowalne w panelu (obowiązkowo).
- Kapitan widzi dane wrażliwe swojej załogi; ma pamiętać jedno hasło (do panelu). Propozycja: klucz rejsu odblokowywany hasłem logowania, w sesji tylko szyfrogram, klucz do niego w ciasteczku (szczegóły w odpowiedzi z 20.11).
- Księgowy: tylko wpłaty, bez danych wrażliwych; raporty rozdzielone wg roli (finansowy bez danych wrażliwych).
- Crew List zgodna z IMO FAL Form 5 (18 pól): brakuje nagłówka statku (nazwa, IMO, sygnał, bandera, numer rejsu, port, data, ostatni port, przyjazd/wyjazd), państwa wydania dokumentu, podpisu kapitana, numeracji stron; kolumna „Age” spoza wzoru do usunięcia. Autor szuka starego szablonu.
- 2FA: obawa, że kapitan nie ogarnie aplikacji. Do omówienia lżejsze warianty (kod mailem raz na urządzenie na 30 dni, obowiązkowe tylko dla administratora).
- Dane wrażliwe: tylko kapitan (swoje rejsy) i główny administrator (autor, dostęp awaryjny do wszystkich rejsów). Koordynator i księgowy bez dostępu.
- Nagłówek Crew List (statek, bandera, IMO, sygnał, numer podróży, porty) wypełniany w panelu; kapitan może go uzupełniać przy swoim rejsie.
- Ponaglenia do zapłaty mailem z panelu (szablon edytowalny).
- Lista zgłoszeń: wyraźny stan płatności tekstem (brak wpłat / zaliczka / całość / nadpłata), filtr i sortowanie.
- Zatwierdzone propozycje 1–7: kontrola ważności dokumentów i kompletności danych do Crew List, kontakt alarmowy, historia korespondencji, mail do wybranych osób, podsumowanie rejsu, limit miejsc + lista rezerwowa + rezygnacja, historia uczestnika.
- 2FA aplikacją (TOTP) tylko dla głównego administratora; kapitan bez 2FA.
- Stanowiska załogi jako lista edytowalna w panelu (nazwa polska + angielska do Crew List): kapitan, starszy oficer (chief officer), II oficer, oficer wachtowy, bosman, mechanik, kuk, lekarz/ratownik, załogant (trainee) i inne.
- Produkcja: cyber_Folks, hosting współdzielony (DirectAdmin, moduł „Aplikacje Python”, LiteSpeed/Passenger, MySQL, brak PostgreSQL, brak systemd i nginx, cron z panelu do 60 min, limit maili 1000–5000/dzień). Skutki: sterownik MySQL bez kompilacji (PyMySQL) lub sprawdzić mysqlclient, pliki statyczne przez WhiteNoise, wysyłka maili przez kolejkę obsługiwaną cronem (przy okazji historia korespondencji), restart przez tmp/restart.txt lub panel.
- Klucz SSH do produkcji: /root/.ssh/zobaczycmorze_prod na kacper180 (wygenerowany 20.11). Preferowane: autor wkleja klucz publiczny w panelu cyber_Folks; hasło tylko awaryjnie, potem zmiana.

## Stan na 20.11.2026 wieczór i następny krok (punkt powrotu)
Plan zmian jest prawie zamknięty; wszystkie decyzje autora są w sekcjach od „Lista zmian od autora (20.11.2026)” w dół. Kod nie był ruszany od commita 21ac90a (tylko dokumentacja). Zmiany robimy jednym rzutem po ostatecznym zatwierdzeniu.

Czeka na autora:
- Dostęp do produkcji: autor NIE ma panelu cyber_Folks, tylko ograniczone SSH; kontaktuje się z administratorem serwera; poda hasło SSH w czacie. Wtedy: hasło do pliku /root/.config/zobaczycmorze/prod-ssh (chmod 600, poza repo), logowanie (sshpass lub expect), próba dopisania klucza /root/.ssh/zobaczycmorze_prod.pub do ~/.ssh/authorized_keys; jeśli klucz działa, poprosić autora o zmianę hasła. Na serwerze sprawdzić: wersję Pythona, sposób uruchamiania aplikacji (Passenger/.htaccess), MySQL (wersja, dane dostępowe, czy jest już baza i dane), cron, możliwość instalacji mysqlclient, katalogi, co już stoi i jaka domena.
- Stary szablon Crew List (jeśli się znajdzie); inaczej wzór IMO FAL Form 5.
- Czy uczestnicy na Crew List jako załoga (trainee) czy pasażerowie (FAL Form 6) — pytanie do kapitana.

Potem: jedna uporządkowana lista wszystkich zmian z kolejnością i oceną czasu do zatwierdzenia, następnie implementacja, testy (także na MySQL), próba generalna na kacper180, wdrożenie na produkcję z kopią bazy. Autor upoważnił do zmian na produkcji w jego imieniu; o rzeczach nieodwracalnych (migracje danych, usuwanie, zmiana kluczy) pytać przed wykonaniem.

„Główny administrator” = autor, jedyny poza kapitanem z dostępem do danych wrażliwych.

## Realizacja 29.11.2026 (termin: poniedziałek 30.11)
Autor: 2FA odłożone na później; zrobić resztę planu i dodatkowo dziennik wszystkich akcji z podglądem w panelu, zwłaszcza maili wychodzących.
Kolejność: (1) dziennik zdarzeń i dziennik/kolejka maili, (2) ustawienia i szablony maili w panelu, (3) role, kapitan, archiwum, dostęp do danych wrażliwych, (4) zgłoszenia: lista rezerwowa, rezygnacja, limit miejsc, termin zapisów, stan płatności, ponaglenia, mail do wybranych, kontakt alarmowy, stanowiska, data przelewu, wyszukiwanie, historia uczestnika, kontrola dokumentów, podsumowanie rejsu, (5) Crew List FAL Form 5, (6) cyber_Folks: PyMySQL, WhiteNoise, passenger_wsgi, (7) szyfrowanie kluczem publicznym (na końcu, najwięcej ryzyka).
Stan prac: zapisywany niżej po każdym etapie.

### Stan 29.11.2026, 13:15
Zrobione (commity lokalne 5e8bb32..48310ca, bez pusha): etapy 1–6. Dziennik zdarzeń i maili z podglądem (tylko Administrator), kolejka maili (manage.py wyslij_maile, cron co 5 min na kacper180), ustawienia i szablony maili w panelu, role i kapitan, archiwum, lista rezerwowa, rezygnacja, limit miejsc, termin zapisów, stanowiska, kontakt alarmowy, państwo wydania dokumentu, kontrola kompletności, stan płatności, ponaglenia, mail do wybranych, historia uczestnika, podsumowanie rejsu, data przelewu, Crew List FAL 5, przygotowanie pod cyber_Folks (docs/WDROZENIE-CYBERFOLKS.md, deploy/cyberfolks-aktualizuj.sh). 221 testów na SQLite i MariaDB. Instancja testowa zaktualizowana.
Próba migracji na strukturze bazy z produkcji (bez danych): migrate rejs 0029 --fake, potem migrate, konwersja do utf8mb4 — działa.
Nie zrobione: 2FA (odłożone przez autora), szyfrowanie kluczem publicznym (etap 7, propozycja: po wdrożeniu, osobno, bo dotyczy prawdziwych danych).
Czeka na autora: zgoda na push na GitHub i na wdrożenie produkcji; role kont operator, adbe, kapitan (i do których rejsów kapitan); retencja (cron anonimizacji wyłączony, kapitan chce zachować dane).

### Wdrożenie produkcji 29.11.2026, 13:35
Wdrożone na https://zobaczycmorze.pl/zgloszenia (commit 6f6f1d6). Kopia przed wdrożeniem: ~/kopie/przed-wdrozeniem-2026-11-29_1332 na serwerze (zrzut bazy, .env, settings.py admina, łatka z lokalnych zmian). Migracje: rejs 0029 --fake, potem 0030–0040; tabele w utf8mb4. Dane sprawdzone: 103 zgłoszenia, 191 wpłat, 45 danych dodatkowych (wszystkie się odszyfrowują), 227 płatności PayU. Cron: wyslij_maile co 5 minut. Anonimizacja NIE w cronie.
Do zrobienia: role kont (operator, adbe, kapitan), mail testowy z panelu (Ustawienia), szyfrowanie kluczem publicznym (osobno), 2FA (później).

### 29.11.2026 wieczór: po rolach kont
- Panel Ustawień: puste pola pokazują wartości z .env (wdrożone, e886836).
- Na produkcji usunięte konta operator, adbe, kapitan (zostało adminzm); nowe konta autor zakłada już z rolami. Kopia bazy sprzed usunięcia: ~/kopie/zm-2026-11-29_2207.sql.
- Etap 7, szyfrowanie kluczem publicznym (robione teraz):
  - każdy rejs ma parę kluczy X25519; serwer zna tylko klucz publiczny i nim szyfruje PESEL, dokumenty, obywatelstwo, miejsce urodzenia i kontakt alarmowy (każde pole osobno, AES-GCM, powiązane z rekordem i polem);
  - klucz prywatny rejsu jest zaszyfrowany osobno dla: głównego administratora, kapitanów tego rejsu i klucza awaryjnego (do wydruku i sejfu);
  - każde konto ma własną parę kluczy, a jej prywatna część jest zaszyfrowana hasłem logowania (scrypt); po zalogowaniu klucz leży w sesji zaszyfrowany kluczem z osobnego ciasteczka; serwer sam niczego nie odszyfruje;
  - zmiana własnego hasła zachowuje dostęp; reset hasła przez kogoś innego kasuje dostęp tego konta, a główny administrator nadaje go ponownie (automatycznie przy swoim zalogowaniu albo przy zapisie rejsu);
  - włączenie: przycisk w Ustawieniach (tylko główny administrator) tworzy klucz awaryjny (pokazywany raz, do zapisania) i przeszyfrowuje istniejące dane, także archiwalne rejsy z sierpnia i września 2026;
  - uczestnik po zapisaniu danych widzi tylko „zapisane”; przy poprawce puste pole zostawia starą wartość.
- Do zrobienia później: **przewodnik dla operatorów platformy**, napisany dla kogoś, kto nic nie wie o panelu: logowanie, utworzenie rejsu, przypisanie kapitana, przyjmowanie i kwalifikacja zgłoszeń, lista rezerwowa, wpisanie wpłaty ręcznej, PayU, dodanie wachty i przypisanie ludzi, ogłoszenie do uczestników, mail do wybranych, ponaglenia, Crew List i raport Excel, archiwum, zakładanie kont i role, co robić, gdy mail nie dochodzi. Krok po kroku, z nazwami przycisków dokładnie jak w panelu, osobno dla każdej roli; forma przyjazna dla VoiceOvera.

### Stan 29.11.2026, 22:20: szyfrowanie wdrożone, czeka na włączenie
Commit e65fb2d na GitHubie i na produkcji (migracja 0041, kopia ~/kopie/zm-2026-11-29_2219.sql). 233 testy. Próba generalna na kacper180 przez HTTP przeszła.
Włącza autor (tylko on, bo trzeba hasła głównego administratora): wylogować się, zalogować jako adminzm, Ustawienia, sekcja „Szyfrowanie danych wrażliwych kluczem publicznym”, zaznaczyć potwierdzenie, „Włącz szyfrowanie”, zapisać klucz awaryjny na papierze (pokazany tylko raz). Przeszyfrowuje 45 rekordów danych dodatkowych z obu archiwalnych rejsów.
Po włączeniu: kapitan dostaje dostęp po swoim pierwszym zalogowaniu i najbliższym zalogowaniu adminzm (albo zapisie rejsu przez adminzm). Odzyskanie po utracie hasła: manage.py changepassword, logowanie, manage.py odzyskaj_dostep <konto> z kluczem awaryjnym.
30.11, 00:32: wdrożony wariant B (feb4c68): gdy ty albo kapitan jesteście zalogowani bez klucza w sesji, panel wylogowuje i prosi o hasło. Rola „dane wrażliwe wszystkich rejsów” nie zamówiona.
Po potwierdzeniu, że wszystko działa: usunąć stare kopie z danymi zaszyfrowanymi Fernetem (~/kopie na produkcji, zrzuty sprzed 22:19 razem z .env z kluczem), bo omijają nowe szyfrowanie.

### 30.11.2026, 01:10
Autor włączył szyfrowanie, działa. Dodana rola Operator (54f4c4c): podgląd wszystkich rejsów, zgłoszeń, wacht i wpłat, bez edycji i bez danych dodatkowych. Księgowy: wpłaty z edycją (bez zmian). Kapitan: swoje rejsy i dane wrażliwe swojej załogi (bez zmian). Stare kopie Fernet w ~/kopie czekają na zgodę na usunięcie.

30.11: kapitan zakłada rejsy (zostaje ich kapitanem) i zmienia wszystkie pola swoich rejsów poza listą kapitanów.

### Punkt powrotu (30.11.2026, praca przerwana na prośbę autora)
Produkcja na af93975: szyfrowanie włączone i sprawdzone przez autora, role Administrator, Koordynator, Księgowy (edytuje wpłaty), Operator (sam podgląd; autor NIE chce na razie przycinać mu adresu i danych o zdrowiu), Kapitan (zakłada rejsy, zostaje ich kapitanem, zmienia swoje rejsy poza listą kapitanów), Podgląd archiwum. Konta: tylko adminzm; resztę autor zakłada sam i sam ustawia hasła (wymogu długości haseł nie chce). Stare kopie Fernet z ~/kopie usunięte 30.11 01:27; zostały zrzuty 0110 i 0123 (już z nowym szyfrowaniem).
Następne kroki do wyboru: przewodnik dla operatorów (opis wyżej, sekcja „29.11.2026 wieczór”), 2FA dla głównego administratora, ewentualnie rola z dostępem do danych wrażliwych wszystkich rejsów (nie zamówiona).

### 2.12.2026: przewodnik po panelu wdrożony
Produkcja na a045a8b. Przewodnik dla operatorów: /zgloszenia/admin/przewodnik/ (tylko po zalogowaniu), szablon rejs/templates/admin/przewodnik.html; link „Przewodnik po panelu” w nagłówku każdej strony panelu i ramka „Pierwszy raz w panelu?” na stronie głównej. Nazwy przycisków sprawdzone na wyrenderowanym panelu (Django 5.2, pl). Przy zmianach w panelu aktualizować przewodnik. Przy okazji: „Płatności PayU” zamiast „platnosc pay us”, pole „zgłoszenie” przy wpłacie (migracja 0042). Konta na produkcji: dalej tylko adminzm, grupy puste; nowych rejsów 2027 jeszcze brak. Dalej: konta (autor), 2FA głównego administratora.
