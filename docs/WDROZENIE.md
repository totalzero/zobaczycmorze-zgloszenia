# Wdrożenie: instancja testowa na kacper180.mikrus.xyz

Stan na 15.11.2026 (aktualizacja po poprawkach z audytu: sekcja „Zmiany konfiguracji”). Ten plik nie zawiera sekretów. Hasło testowego administratora jest poza repozytorium, w `/root/zobaczycmorze-zgloszenia-dostep.txt` (tylko root).

## Co postawiono

Instancja testowa aplikacji pod adresem **http://kacper180.mikrus.xyz:30180/** (panel: `/admin/`). Działa bez HTTPS, z `DEBUG=False`, bazą SQLite, mailami wypisywanymi do dziennika systemowego zamiast wysyłanymi i bez kluczy PayU.

Układ:

- przeglądarka → nginx na porcie 30180 (Mikrus przekierowuje ten port publiczny na serwer),
- nginx serwuje `/static/` (i zarezerwowane `/media/`) bezpośrednio z dysku, resztę przekazuje do gunicorna przez gniazdo unixowe,
- gunicorn (2 workery) działa jako użytkownik `django`, nie root.

## Ścieżki

- Kod aplikacji (kopia robocza wdrożenia): `/home/django/zobaczycmorze-zgloszenia` (git, gałąź `main`, właściciel `django`).
- Źródło kodu do wdrożeń: `/root/zobaczycmorze-zgloszenia` (główna kopia robocza, z niej robi się fast-forward).
- Virtualenv: `/home/django/venv-zobaczycmorze` (poza repozytorium; stary `/home/django/venv` jest nieużywany).
- Konfiguracja: `/home/django/zobaczycmorze-zgloszenia/.env` (chmod 600, właściciel `django`, w `.gitignore`). Klucze `SECRET_KEY` i `DJANGO_FIELD_ENCRYPTION_KEY` wygenerowano na nowo; stary `SECRET_KEY` jest w publicznej historii gita i nie może być nigdzie używany.
- Baza: `/home/django/zobaczycmorze-zgloszenia/db.sqlite3` (świeża, po `migrate`).
- Pliki statyczne (wynik `collectstatic`): `/home/django/zobaczycmorze-zgloszenia/static/`.
- Gniazdo gunicorna: `/run/zobaczycmorze/gunicorn.sock`.
- Kopie baz: `/home/django/kopie-bazy/` (codziennie, 14 dni).
- Kopia stanu sprzed wdrożenia (stary katalog, stara baza, stary `.env`, stary `gunicorn.service`): `/root/kopie/zobaczycmorze-2026-11-15/`. Stara baza była zaszyfrowana starym kluczem pól, dlatego nie została przeniesiona.

## Usługi i porty

- `zobaczycmorze.service` (systemd): gunicorn, `Restart=on-failure`, włączony przy starcie systemu. Plik: `/etc/systemd/system/zobaczycmorze.service`. Stary, nieaktywny `gunicorn.service` usunięto (kopia w katalogu kopii).
- nginx: `/etc/nginx/sites-available/zobaczycmorze`, link w `sites-enabled`. Nasłuch na 30180. Logi: `/var/log/nginx/zobaczycmorze.access.log` i `.error.log`. Użytkownik `www-data` został dodany do grupy `django`, żeby nginx miał dostęp do gniazda.
- Pozostałe porty na serwerze, których ta aplikacja nie dotyka: 80 (domyślna strona nginx), 20180 (inny serwis), lokalnie 4321, 4330, 5432 (PostgreSQL), 6379 (redis).
- Cron: `/etc/cron.d/zobaczycmorze-kopia`, codziennie o 3:30 uruchamia `/usr/local/bin/zobaczycmorze-kopia.sh` jako `django`.

Przydatne polecenia:

```
systemctl status zobaczycmorze
journalctl -u zobaczycmorze -f        # logi aplikacji i treść „wysłanych” maili
systemctl restart zobaczycmorze
nginx -t && systemctl reload nginx
```

## Maile

`EMAIL_BACKEND` to backend konsolowy: każdy mail trafia do `journalctl -u zobaczycmorze`, nic nie wychodzi na zewnątrz. Backendu plikowego nie użyto, bo `settings.py` nie czyta `EMAIL_FILE_PATH` z `.env`.

## Procedura aktualizacji (deploy)

1. W `/root/zobaczycmorze-zgloszenia` mieć zatwierdzony (commit) stan gałęzi `main`.
2. Jako root uruchomić:

```
/usr/local/bin/zobaczycmorze-deploy.sh
```

Skrypt kolejno: robi kopię bazy, pobiera `main` z `/root/zobaczycmorze-zgloszenia` i robi fast-forward (jeśli historia się rozjechała, przerywa), poprawia właściciela plików, instaluje zależności z `requirements.txt`, wykonuje `migrate` i `collectstatic`, pokazuje `check --deploy`, restartuje usługę i sprawdza stronę główną. Inne źródło można podać jako argument (ścieżka do repozytorium).

Ręcznie to samo:

```
cd /home/django/zobaczycmorze-zgloszenia
git -c safe.directory=$PWD fetch /root/zobaczycmorze-zgloszenia main
git -c safe.directory=$PWD merge --ff-only FETCH_HEAD
chown -R django:django .
sudo -u django /home/django/venv-zobaczycmorze/bin/pip install -r requirements.txt
sudo -u django /home/django/venv-zobaczycmorze/bin/python manage.py migrate
sudo -u django /home/django/venv-zobaczycmorze/bin/python manage.py collectstatic --noinput
systemctl restart zobaczycmorze
```

## Kopia i odtworzenie bazy

Kopia na żądanie (spójna, przez mechanizm backup SQLite, działa przy pracującej aplikacji):

```
sudo -u django /usr/local/bin/zobaczycmorze-kopia.sh
ls -l /home/django/kopie-bazy/
```

Odtworzenie:

```
systemctl stop zobaczycmorze
gunzip -c /home/django/kopie-bazy/db-RRRR-MM-DD_GGMMSS.sqlite3.gz > /home/django/zobaczycmorze-zgloszenia/db.sqlite3
chown django:django /home/django/zobaczycmorze-zgloszenia/db.sqlite3
chmod 640 /home/django/zobaczycmorze-zgloszenia/db.sqlite3
systemctl start zobaczycmorze
```

Uwaga: dane osobowe w bazie są szyfrowane kluczem `DJANGO_FIELD_ENCRYPTION_KEY`. Kopia bazy bez tego klucza jest bezużyteczna, a zmiana klucza bez migracji danych czyni bazę nieczytelną. Klucz trzeba przechowywać osobno, w bezpiecznym miejscu, razem z planem kopii.

## Zmiany konfiguracji po poprawkach z audytu (15.11.2026)

- W `.env` instancji dopisano `HTTPS=False`: od poprawki K5 przy `DEBUG=False` aplikacja domyślnie wymusza HTTPS (przekierowanie, ciasteczka secure, HSTS), a instancja testowa działa po HTTP. Kluczy nie zmieniano. Kopia `.env` sprzed zmiany: `/root/kopie/zobaczycmorze-env-przed-wdrozeniem-2026-11-15`.
- Nowe zależności: `django-axes` (blokada logowania do panelu po 5 nieudanych próbach dla pary użytkownik + IP, IP z nagłówka `X-Real-IP` od nginx), `dj-database-url` i `psycopg` (obsługa `DATABASE_URL`). Django 5.2.19.
- Nowe polecenia: `manage.py anonimizuj_dane [--dry-run]` (retencja, okresy `RETENCJA_*` w `.env`) i `manage.py zaszyfruj_ponownie` (rotacja klucza pól). Na produkcji `anonimizuj_dane` uruchamiać z crona raz dziennie, dopiero gdy fundacja ustali okresy retencji. Na instancji testowej crona nie dodano.
- Skrypt wdrożenia trzeba uruchamiać z katalogu dostępnego dla użytkownika `django` (np. `cd / && /usr/local/bin/zobaczycmorze-deploy.sh`); uruchomiony z `/root/...` przerywa się na kopii bazy.
- Przyciski PayU pokazują się tylko przy komplecie kluczy; webhook bez `WEBHOOK_SECRET` odpowiada 503.

## Wynik `manage.py check --deploy`

Cztery ostrzeżenia, wszystkie związane z brakiem HTTPS:

- W004: brak `SECURE_HSTS_SECONDS`,
- W008: `SECURE_SSL_REDIRECT` nie jest włączone,
- W012: `SESSION_COOKIE_SECURE` nie jest włączone,
- W016: `CSRF_COOKIE_SECURE` nie jest włączone.

Na HTTP tych opcji włączyć się nie da (ciasteczka „secure” nie działałyby i logowanie przestałoby działać), dlatego instancja testowa ma `HTTPS=False`. Po przejściu na HTTPS wystarczy usunąć tę linię: wtedy wszystkie cztery opcje i `SECURE_PROXY_SSL_HEADER` włączają się same, a `check --deploy` zgłasza tylko W005 i W021 (HSTS dla subdomen i preload, celowo wyłączone; można włączyć `SECURE_HSTS_INCLUDE_SUBDOMAINS` i `SECURE_HSTS_PRELOAD` w `.env`).

## Jak dojść do HTTPS

HTTPS jest konieczny przed produkcją: PayU wymaga adresu `notifyUrl` po HTTPS dla powiadomień o płatnościach, a bez HTTPS ciasteczka sesji i hasła idą otwartym tekstem.

Ograniczenie Mikrusa: po IPv4 publicznie dostępne są tylko porty 10180, 20180 i 30180, a nie 80 i 443. Serwer ma za to własny publiczny adres IPv6 (2a01:4f9:3a:3c0b::180), na którym 80 i 443 są osiągalne. Możliwe drogi (do wyboru przez właściciela domeny; nic nie zostało kupione ani zmienione w DNS):

1. Domena fundacji, np. `zgloszenia.zobaczycmorze.pl`, z rekordem AAAA na adres IPv6 serwera i przepuszczona przez proxy Cloudflare (Cloudflare przyjmuje ruch IPv4 i IPv6, łączy się z serwerem po IPv6). Na serwerze certyfikat Let's Encrypt (`certbot --nginx`, wyzwanie HTTP po IPv6) albo certyfikat „origin” Cloudflare, tryb SSL „Full (strict)”.
2. Subdomena z panelu Mikrusa (np. darmowe subdomeny z proxy HTTPS, które Mikrus oferuje dla portów usług) wskazująca na port 30180. Do sprawdzenia w panelu, czy jest dostępna dla tego serwera.
3. Hosting docelowy fundacji (zakomentowane w `settings.py` ślady wskazują na `zobaczycmorze.pl/zgloszenia`), jeśli tam ma ostatecznie działać aplikacja.

Po uzyskaniu HTTPS: usunąć `HTTPS=False` z `.env` (ustawienia bezpieczeństwa są już w kodzie i czytane z `.env`), zmienić `SITE_URL`, `ALLOWED_HOSTS` i `CSRF_TRUSTED_ORIGINS` na adres `https://…`.

## Czego brakuje do produkcji

- **HTTPS** (wyżej). Bez tego nie ma działających powiadomień PayU ani bezpiecznych ciasteczek.
- **PayU**: brak kluczy sandbox, pola `PAYU_*` i `WEBHOOK_SECRET` są puste. Płatności nie zadziałają (przyciski płatności są ukryte, webhook odpowiada 503). Potrzebne: klucze sandbox do testów, potem produkcyjne, i publiczny adres HTTPS dla `notifyUrl`.
- **Prawdziwa wysyłka maili**: dane SMTP fundacji (`EMAIL_*`), rekordy SPF/DKIM dla domeny nadawcy, test dostarczania.
- **Baza danych**: `DATABASE_URL` jest obsługiwany (PostgreSQL przez psycopg). Dla produkcji warto rozważyć PostgreSQL (działa na tym serwerze). SQLite jest wystarczające przy małym ruchu, pod warunkiem kopii.
- **Kopie poza serwerem**: kopie bazy leżą na tym samym dysku. Potrzebna kopia zewnętrzna oraz bezpieczne przechowanie `DJANGO_FIELD_ENCRYPTION_KEY`.
- **Repozytorium**: `venv/` usunięty z indeksu (historia bez zmian), Django 5.2.19, `pyproject.toml` zgodny z `requirements.txt`.
- **Pliki użytkowników (media)**: aplikacja nie ma `MEDIA_ROOT`/`MEDIA_URL`; nginx ma zarezerwowaną lokalizację `/media/`. Jeśli dojdą załączniki, trzeba dodać ustawienia i nie wystawiać publicznie wrażliwych plików.
- **Logowanie i monitoring**: `LOGGING` pisze do `journalctl`; `ADMINS` (adresy dla raportów błędów 500) trzeba ustawić w `.env` po skonfigurowaniu SMTP. Brakuje monitoringu dostępności.
- **RODO**: treść klauzuli i polityki prywatności (szablony oznaczone „TREŚĆ DO UZUPEŁNIENIA PRZEZ FUNDACJĘ”), okresy retencji, cron z `anonimizuj_dane`.
- **Testowy administrator** `admin_test` jest tylko dla instancji testowej; na produkcji założyć imienne konta i usunąć testowe.
- Weryfikacja z zewnątrz: z samego serwera nie da się sprawdzić publicznego adresu (brak „hairpin NAT” u Mikrusa); dostępność z internetu trzeba potwierdzić z przeglądarki.
