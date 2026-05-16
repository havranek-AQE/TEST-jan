#!/usr/bin/env bash
set -euo pipefail

# Jednoduché spuštění z kořene projektu:
#   ./stahnout_jobs_csv.sh
#   ./stahnout_jobs_csv.sh python
#   ./stahnout_jobs_csv.sh "datový analytik" --pages 2
#
# Výsledek se vždy uloží do souboru jobs.csv ve stejné složce jako tento skript.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUTPUT_FILE="$SCRIPT_DIR/jobs.csv"

for arg in "$@"; do
  if [[ "$arg" == "-h" || "$arg" == "--help" ]]; then
    exec python3 "$SCRIPT_DIR/jobs_cz_scraper.py" "$@"
  fi
done

python3 "$SCRIPT_DIR/jobs_cz_scraper.py" "$@" --format csv --output "$OUTPUT_FILE"

echo "CSV soubor byl uložen sem: $OUTPUT_FILE"
