# Plan zmian przed produkcją

Termin: nowa platforma na serwerze produkcyjnym do piątku 20.11.2026, najpóźniej do niedzieli 22.11.2026.
Etap: planowanie z autorem. Najpierw pełny przegląd kodu, potem omówienie każdej zmiany i sposobu wdrożenia, dopiero potem kod.

## Ustalenia
- Serwer kacper180 (port 30180) jest testowy, dane w starej bazie są testowe (pisane przez autora). Wyciek klucza z historii repo nie dotyczył prawdziwych danych; produkcja i tak dostaje nowe klucze.
- Archiwizacja dotyczy produkcji: funkcja archiwizacji rejsów razem z uczestnikami. Rejs po dacie końca automatycznie przechodzi do archiwum. Podgląd archiwum: administrator, kapitan i konta upoważnione. Roli kapitana jeszcze nie ma.
- Dostęp do serwera produkcyjnego: klucz SSH z kacper180 dopisany na produkcji (autor zbiera dane serwera). Hasła nie przez czat.

## Zrobione (lokalne commity, bez pusha)
- Audyt i poprawki: docs/AUDYT.md (stan każdego znaleziska), testy: 178 przechodzi.
- Komunikat i treść maila na stronie zgłoszenia, gdy mail się nie wyśle; ponowna wysyłka z panelu.

## Do omówienia
- Pełna lista nowych funkcji i zmian od autora (zapowiedział więcej).
- Archiwizacja: szczegóły (co widać w archiwum, czy kapitan widzi tylko swoje rejsy, eksport, czy i kiedy anonimizacja).
- Produkcja: gdzie i jaka domena (HTTPS), PostgreSQL czy SQLite, SMTP, klucze PayU, treść klauzuli RODO.
- Repo: wypchnięcie lokalnych commitów na GitHub; czy przepisywać historię albo uczynić repo prywatnym.
- Kolejność prac i plan wdrożenia na produkcję z próbą generalną.
