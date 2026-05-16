# TEST-jan

Jednoduchý Python skript pro scraping veřejných nabídek práce z portálu Jobs.cz.

## Webová aplikace pro úplné začátečníky

Pokud nechceš psát parametry do terminálu, spusť lokální webovou aplikaci jedním z těchto způsobů:

1. Dvojklikem otevři soubor `Jobs.cz scraper.desktop`.
2. Pokud dvojklik není povolený, spusť `spustit_web_aplikaci.sh`.

Otevře se prohlížeč s jednoduchým formulářem. Vyplň, co chceš hledat, případně počet stránek a cestu k CSV. Pak klikni na tlačítko **Stáhnout nabídky do CSV**. Výsledek se uloží přímo na disk do vybraného CSV souboru.

## Desktop okno jako záloha

Pokud chceš raději klasické malé okno mimo prohlížeč, můžeš spustit:

```bash
./spustit_aplikaci.sh
```

## Nejjednodušší spuštění v terminálu

Z této složky stačí spustit:

```bash
./stahnout_jobs_csv.sh
```

Výsledek se uloží do souboru `jobs.csv` ve stejné složce.

Pokud chceš hledat konkrétní výraz, přidej ho za název skriptu:

```bash
./stahnout_jobs_csv.sh python
./stahnout_jobs_csv.sh "datový analytik" --pages 2
```

## Přímé spuštění přes Python

```bash
python3 jobs_cz_scraper.py python
python3 jobs_cz_scraper.py "datový analytik" --pages 2
```

Výchozí výstup je CSV soubor `jobs.csv`. Pokud chceš JSON, nastav formát ručně:

```bash
python3 jobs_cz_scraper.py python --format json --output jobs.json
```

Pro složitější filtry si vyhledávání naklikejte přímo na Jobs.cz a vložte URL:

```bash
./stahnout_jobs_csv.sh --url 'https://www.jobs.cz/prace/?q%5B%5D=python' --pages 1
```

## Výstupní pole

- `title` – název pozice
- `company` – firma, pokud ji parser rozpozná
- `location` – lokalita, pokud ji parser rozpozná
- `salary` – mzda, pokud je u nabídky veřejně uvedená
- `date` – datum zveřejnění/aktualizace nebo informace o konci inzerátu
- `tags` – doplňkové štítky, například home office
- `url` – odkaz na detail nabídky

## Poznámky k ohleduplnému scrapingu

- Stahujte pouze rozumný počet stránek.
- Ponechte prodlevu mezi požadavky (`--delay`, výchozí 2 sekundy).
- Ověřte si, že vaše použití odpovídá podmínkám používání Jobs.cz a právním požadavkům.
- Struktura HTML portálu se může měnit; pokud parser přestane rozpoznávat některá pole, upravte heuristiky v `jobs_cz_scraper.py`.
