# Produkcja na cyber_Folks

Serwer: s114.cyber-folks.pl, SSH port 222, konto riqskkdgbd (dane dostępowe u autora, nie w repozytorium).
Adres: https://zobaczycmorze.pl/zgloszenia (Passenger przez CloudLinux „Python Selector”, Python 3.11).

Katalogi:
- aplikacja: ~/domains/zobaczycmorze.pl/zobaczycmorze-zgloszenia (repozytorium git, plik .env, passenger_wsgi.py)
- virtualenv: ~/virtualenv/domains/zobaczycmorze.pl/zobaczycmorze-zgloszenia/3.11
- pliki statyczne: ~/domains/zobaczycmorze.pl/public_html/zgloszenia/static (serwuje serwer WWW)
- konfiguracja Passengera: ~/domains/zobaczycmorze.pl/public_html/zgloszenia/.htaccess (nie ruszać)
- kopie bazy: ~/kopie (prawa 700, poza hostingiem WWW, dostęp tylko przez SSH)
- restart aplikacji: touch tmp/restart.txt w katalogu aplikacji

Baza: MariaDB 10.6 (riqskkdgbd_zmzgloszenia). Brak dostępu do tabel stref czasowych MySQL, więc w panelu nie używamy date_hierarchy.

## Plik .env (wzór, bez sekretów)
```
SECRET_KEY=...                      # bez zmian (istniejące sesje)
DJANGO_FIELD_ENCRYPTION_KEY=...     # BEZ ZMIAN: nim zaszyfrowane są PESEL-e i dokumenty
DEBUG=False
ALLOWED_HOSTS=zobaczycmorze.pl,www.zobaczycmorze.pl
CSRF_TRUSTED_ORIGINS=https://zobaczycmorze.pl,https://www.zobaczycmorze.pl
SITE_URL=https://zobaczycmorze.pl
FORCE_SCRIPT_NAME=/zgloszenia
STATIC_URL=/zgloszenia/static/
STATIC_ROOT=/home/riqskkdgbd/domains/zobaczycmorze.pl/public_html/zgloszenia/static
DB_NAME=riqskkdgbd_zmzgloszenia
DB_USER=riqskkdgbd_totalzm
DB_PASSWORD=...
DB_HOST=localhost
# HTTPS: przekierowanie robi .htaccess; Passenger podaje https w wsgi.url_scheme
SECURE_PROXY_SSL_HEADER=False
SECURE_SSL_REDIRECT=False
# poczta i PayU: najlepiej w panelu (Ustawienia); wartości tutaj są zapasem
```
DATABASE_URL nie używamy: hasło bazy zawiera znaki specjalne, które psują adres.

## Pierwsze wdrożenie (z wersji z lutego 2026)
Na serwerze migracje były spłaszczone do jednej 0001_initial. Struktura bazy jest identyczna jak po naszej migracji 0029 (sprawdzone 29.11.2026), więc:
1. kopia bazy (mysqldump) do ~/kopie;
2. zachowanie zmienionych lokalnie plików (settings.py admina, 0001_initial.py) do ~/kopie, przywrócenie ich wersji z repozytorium (git checkout), usunięcie pliku passenger_wsgi.py spoza repozytorium (jest w repozytorium);
3. git pull, pip install -r requirements.txt;
4. `python manage.py migrate rejs 0029 --fake`, potem `python manage.py migrate`;
5. konwersja tabel do utf8mb4 (emoji w treściach): ALTER TABLE ... CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
6. collectstatic, touch tmp/restart.txt, sprawdzenie strony i panelu;
7. cron: `*/5 * * * * cd <aplikacja> && <venv>/bin/python manage.py wyslij_maile` (kolejka maili).
8. cron: `*/15 * * * * cd <aplikacja> && <venv>/bin/python manage.py uzgodnij_payu` (płatności PayU, o których nie przyszło powiadomienie; bez kluczy PayU nic nie robi).

## Kolejne aktualizacje
```
cd ~/domains/zobaczycmorze.pl/zobaczycmorze-zgloszenia && bash deploy/cyberfolks-aktualizuj.sh
```

## Uwaga: retencja danych
Komenda anonimizuj_dane usuwa PESEL-e i dokumenty 30 dni po rejsie i anonimizuje zgłoszenia po 365 dniach (okresy można zmienić w panelu, Ustawienia). Na produkcji NIE jest w cronie: kapitan chce zachować dane z rejsów 2026. Włączyć dopiero po decyzji fundacji co do okresów (i wpisaniu ich do polityki prywatności).

## Limit wysyłki maili
Serwer poczty s114 odrzuca maile po przekroczeniu limitu („has sent too many emails”). Kolejka wysyła najwyżej tyle maili na jedno uruchomienie, ile ustawiono w panelu (Ustawienia, limit maili z kolejki), nieudane ponawia.
