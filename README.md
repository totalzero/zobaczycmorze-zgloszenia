# Zobaczyć Morze - System Zgłoszeń

System zgłoszeń na rejsy żeglarskie dla osób z dysfunkcją wzroku, prowadzony przez Fundację Zobaczyć Morze.

## Wymagania

- Python 3.12 lub nowszy
- pip (menedżer pakietów Python)

## Instalacja

### Instalacja z UV (zalecana)

[UV](https://github.com/astral-sh/uv) to nowoczesny, szybki menedżer pakietów Python.

1. **Zainstaluj UV** (jeśli nie masz):

   ```bash
   # Windows (PowerShell)
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

   # macOS/Linux
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

2. **Zainstaluj zależności:**

   ```bash
   uv sync
   ```

3. **Skonfiguruj środowisko:**

   ```bash
   cp .env.example .env
   ```

   Następnie edytuj plik `.env` i ustaw `SECRET_KEY` (instrukcja w pliku).

4. **Pierwsze uruchomienie:**

   ```bash
   uv run poe setup
   ```

### Instalacja tradycyjna (pip)

1. **Utwórz wirtualne środowisko Python:**

   ```bash
   python -m venv venv
   ```

2. **Aktywuj wirtualne środowisko:**

   - Windows:
     ```bash
     venv\Scripts\activate
     ```
   - macOS/Linux:
     ```bash
     source venv/bin/activate
     ```

3. **Zainstaluj zależności:**

   ```bash
   pip install -r requirements.txt
   pip install poethepoet python-dotenv
   ```

4. **Skonfiguruj środowisko:**

   ```bash
   cp .env.example .env
   ```

   Następnie edytuj plik `.env` i ustaw `SECRET_KEY`.
   `DJANGO_FIELD_ENCRYPTION_KEY`.

5. **Pierwsze uruchomienie:**

   ```bash
   poe setup
   ```

## Konfiguracja środowiska (.env)

Projekt wymaga pliku `.env` z konfiguracją. Skopiuj szablon:

```bash
cp .env.example .env
```

### Wymagane zmienne

- `SECRET_KEY`: klucz Django. Bez niego aplikacja nie wystartuje (wyjątek: `DEBUG=True` na komputerze programisty).
- `DJANGO_FIELD_ENCRYPTION_KEY`: klucz szyfrowania PESEL-i i danych dokumentów. Bez niego aplikacja nie wystartuje.

### Najważniejsze opcjonalne zmienne

Pełna lista z opisami jest w `.env.example`.

- `DEBUG`: domyślnie `False`.
- `HTTPS`: domyślnie `True` przy `DEBUG=False` (przekierowanie na HTTPS, ciasteczka secure, HSTS). Na instancji po samym HTTP ustaw `HTTPS=False`.
- `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SITE_URL`.
- `DATABASE_URL`: PostgreSQL (`postgres://…`); pusty oznacza SQLite.
- `EMAIL_*`, `EMAIL_REPLY_TO`, `ADMINS`: poczta i raporty błędów.
- `POLITYKA_PRYWATNOSCI_URL`, `RETENCJA_*`: RODO.
- `PAYU_*`, `WEBHOOK_SECRET`: płatności.

## Polecenia zarządzania

- `python manage.py anonimizuj_dane [--dry-run]`: usuwa dane do ubezpieczenia i anonimizuje zgłoszenia po okresach retencji. Uruchamiać codziennie z crona.
- `python manage.py zaszyfruj_ponownie`: po zmianie klucza szyfrowania (stary klucz w `DJANGO_FIELD_ENCRYPTION_OLD_KEYS`).

## Kolejne uruchomienia

Aby uruchomić serwer deweloperski:

```bash
# Z UV (zalecane)
uv run poe serve

# Lub tradycyjnie
poe serve
```

Następnie otwórz przeglądarkę i wpisz adres:
- **Strona główna:** http://localhost:8000
- **Panel administracyjny:** http://localhost:8000/admin

## Komendy deweloperskie

| Komenda | Opis |
|---------|------|
| `poe serve` | Uruchom serwer deweloperski |
| `poe migrate` | Zastosuj migracje bazy danych |
| `poe makemigrations` | Utwórz nowe migracje |
| `poe createsuperuser` | Utwórz konto administratora |
| `poe test` | Uruchom testy |
| `poe shell` | Uruchom shell Django |
| `poe setup` | Pierwsze uruchomienie (migrate + createsuperuser) |

**Uwaga:** Jeśli używasz UV, poprzedź komendy `uv run`, np. `uv run poe serve`.

## Uruchamianie testów

```bash
# Z UV
uv run poe test

# Lub tradycyjnie
poe test

# Lub bezpośrednio
python manage.py test
```

Testy nie potrzebują pliku `.env`: przy `manage.py test` brakujące `SECRET_KEY` i klucz szyfrowania są generowane losowo na czas przebiegu. Te same testy uruchamia GitHub Actions (`.github/workflows/testy.yml`).

## Struktura projektu

```
zobaczycmorze-zgloszenia/
├── rejs/                   # Główna aplikacja Django
│   ├── migrations/         # Migracje bazy danych
│   ├── static/css/         # Arkusze stylów
│   ├── templates/          # Szablony HTML
│   ├── models.py           # Modele danych
│   ├── views.py            # Widoki
│   ├── forms.py            # Formularze
│   ├── admin.py            # Konfiguracja panelu admina
│   ├── signals.py          # Sygnały (np. wysyłanie emaili)
│   └── tests.py            # Testy
├── zm_zgloszenia/          # Ustawienia projektu Django
│   └── settings.py         # Konfiguracja
├── .env.example            # Szablon konfiguracji środowiska
├── manage.py               # Skrypt zarządzania Django
├── pyproject.toml          # Konfiguracja projektu i zadań
├── requirements.txt        # Zależności (dla pip)
├── CLAUDE.md               # Konwencje projektu
└── README.md               # Ten plik
```

## Grupy użytkowników

System posiada trzy predefiniowane grupy użytkowników:

| Grupa | Uprawnienia |
|-------|-------------|
| **Administratorzy** | Pełny dostęp do wszystkich funkcji |
| **Koordynatorzy Rejsów** | Zarządzanie rejsami, wachtami i ogłoszeniami |
| **Obsługa Zgłoszeń** | Zarządzanie zgłoszeniami i wpłatami |

Grupy są tworzone automatycznie podczas migracji. Przypisz użytkowników do grup w panelu administracyjnym: http://localhost:8000/admin/auth/group/

## Panel administracyjny

Po zalogowaniu do panelu admina (http://localhost:8000/admin) możesz:

- Dodawać i edytować rejsy
- Przeglądać i zarządzać zgłoszeniami
- Rejestrować wpłaty i zwroty
- Przypisywać uczestników do wacht
- Publikować ogłoszenia dla uczestników

Panel jest zaprojektowany tak, aby był prosty i intuicyjny. Jeśli masz problemy z obsługą, zgłoś to.

## Przygotowanie do produkcji

Przed wdrożeniem na serwer produkcyjny:

Lista kontrolna jest w `docs/AUDYT.md` i `docs/WDROZENIE.md`. W skrócie: nowe klucze w `.env`, `DEBUG=False`, HTTPS z certyfikatem (`HTTPS=True`), `ALLOWED_HOSTS` i `SITE_URL` z domeną produkcyjną, SMTP fundacji, klucze PayU, treść polityki prywatności, cron z `anonimizuj_dane`, `manage.py check --deploy`.
## Wdrożenie aplikacji (bez UV, bez poe – czysty Python + pip)

Poniższe kroki opisują pełną konfigurację i uruchomienie aplikacji przy użyciu standardowego Pythona i `pip`.

### 1. Utworzenie i aktywacja środowiska wirtualnego

```bash
python -m venv venv
2. Instalacja zależności
pip install -r requirements.txt
Sprawdzenie poprawnej instalacji Django:
python -m django --version
3. Konfiguracja środowiska (.env)
Skopiuj plik konfiguracyjny:
cp .env.example .env
Następnie edytuj plik .env i ustaw co najmniej:
SECRET_KEY
DJANGO_FIELD_ENCRYPTION_KEY
Bez tych zmiennych aplikacja nie uruchomi się.
4. Migracje bazy danych (krok wymagany)
Zastosuj migracje:
python manage.py migrate
Ten krok:
tworzy strukturę bazy danych
automatycznie tworzy grupy użytkowników (Administratorzy, Koordynatorzy Rejsów, Obsługa Zgłoszeń)
5. Utworzenie konta administratora
python manage.py createsuperuser
6. Zebranie plików statycznych (collectstatic)
Ten krok jest wymagany, szczególnie przed wdrożeniem produkcyjnym:
python manage.py collectstatic
Pliki statyczne (CSS, JS, panel admina) zostaną zebrane do katalogu STATIC_ROOT.
7. Uruchomienie serwera
python manage.py runserver
Aplikacja będzie dostępna pod adresami:
Strona główna: http://localhost:8000
Panel administracyjny: http://localhost:8000/admin
8. Sprawdzenie poprawności działania (zalecane)
python manage.py check
Testy:
python manage.py test
Skrócona lista kroków wdrożeniowych
Utwórz virtualenv
Zainstaluj zależności
Skonfiguruj .env
python manage.py migrate
python manage.py createsuperuser
python manage.py collectstatic
python manage.py runserver
Uwagi produkcyjne
Przed wdrożeniem na serwer produkcyjny:
Ustaw DEBUG=False
Skonfiguruj ALLOWED_HOSTS
Ustaw poprawny SITE_URL
Skonfiguruj backend email (SMTP)
Uruchamiaj aplikację przez WSGI (np. gunicorn)
Serwuj pliki statyczne przez serwer WWW (np. nginx)
