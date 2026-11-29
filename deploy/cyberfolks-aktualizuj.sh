#!/bin/bash
# Aktualizacja platformy na cyber_Folks (uruchamiać na serwerze, w katalogu aplikacji):
#   bash deploy/cyberfolks-aktualizuj.sh
# Kroki: kopia bazy do ~/kopie, git pull, zależności, migracje, pliki statyczne, restart.
set -euo pipefail
APP="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${VENV:-$HOME/virtualenv/domains/zobaczycmorze.pl/zobaczycmorze-zgloszenia/3.11}"
PY="$VENV/bin/python"
cd "$APP"

# 1. kopia bazy (katalog poza hostingiem WWW, tylko dla właściciela)
umask 077
KOPIE="$HOME/kopie"; mkdir -p "$KOPIE"; chmod 700 "$KOPIE"
STAMP="$(date +%Y-%m-%d_%H%M)"
"$PY" - "$KOPIE/zm-$STAMP.sql" <<'PYEOF'
import os, subprocess, sys
from pathlib import Path
from dotenv import dotenv_values
env = dotenv_values(Path(".env"))
nazwa, user, haslo = env.get("DB_NAME"), env.get("DB_USER"), env.get("DB_PASSWORD") or ""
if not nazwa:
    sys.exit("Brak DB_NAME w .env")
with open(sys.argv[1], "wb") as f:
    subprocess.run(["mysqldump", "-u", user, "-h", env.get("DB_HOST") or "localhost", "--single-transaction",
                    "--default-character-set=utf8mb4", nazwa], stdout=f, check=True, env={**os.environ, "MYSQL_PWD": haslo})
PYEOF
echo "Kopia bazy: $KOPIE/zm-$STAMP.sql"

# 2. kod
git pull --ff-only

# 3. zależności, migracje, statyki
# bez sterownika PostgreSQL i gunicorna (na hostingu MySQL i Passenger)
grep -v -i -E "^(psycopg|gunicorn)" requirements.txt > "$HOME/tmp/req-prod.txt"
"$VENV/bin/pip" install -q -r "$HOME/tmp/req-prod.txt"
"$PY" manage.py migrate --noinput
"$PY" manage.py collectstatic --noinput -v 0
"$PY" manage.py check --deploy || true

# 4. restart (Passenger)
mkdir -p tmp && touch tmp/restart.txt
echo "Gotowe: $(git log --oneline -1)"
