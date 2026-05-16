#!/usr/bin/env python3
"""Scraper nabídek práce z Jobs.cz.

Skript stahuje veřejnou stránku výsledků vyhledávání na Jobs.cz a ukládá
základní údaje o nabídkách (název, firma, lokalita, mzda, štítky a URL) do
CSV nebo JSON.

Používejte ohleduplně: nízký počet stránek, prodleva mezi požadavky a v souladu
s podmínkami používání portálu Jobs.cz.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from typing import Iterable
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse
from urllib.request import Request, urlopen

BASE_URL = "https://www.jobs.cz"
SEARCH_PATH = "/prace/"
DEFAULT_USER_AGENT = "Mozilla/5.0 (compatible; JobsCzScraper/1.0; +https://example.com/bot)"
SALARY_RE = re.compile(r"\b\d[\d\s\u00a0]*(?:[–—-]\s*\d[\d\s\u00a0]*)?\s*(?:Kč|CZK)\b", re.I)
NOISE_RE = re.compile(
    r"^(?:příležitost dne|odpověď do 2 týdnů|významní zaměstnavatelé|životopis za|našli jsme|stránka \d+|následující)$",
    re.I,
)


@dataclass(slots=True)
class JobOffer:
    title: str
    company: str = ""
    location: str = ""
    salary: str = ""
    date: str = ""
    tags: list[str] | None = None
    url: str = ""

    def normalized(self) -> dict[str, object]:
        data = asdict(self)
        data["tags"] = self.tags or []
        return data


class JobsHtmlParser(HTMLParser):
    """Lehký fallback parser bez externích závislostí.

    Preferovaná cesta je BeautifulSoup, pokud je nainstalovaný. Tenhle parser
    ale stačí pro CI nebo minimalistické prostředí a pracuje s běžným HTML
    výsledků Jobs.cz, kde jsou nabídky v nadpisech H2 s odkazem.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.offers: list[dict[str, object]] = []
        self._in_h2 = False
        self._current_href = ""
        self._current_title: list[str] = []
        self._current_text: list[str] = []
        self._active_offer: dict[str, object] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = dict(attrs)
        if tag == "h2":
            self._finish_offer()
            self._in_h2 = True
            self._current_title = []
            self._current_href = ""
        if self._in_h2 and tag == "a" and attrs_dict.get("href"):
            self._current_href = attrs_dict["href"] or ""

    def handle_endtag(self, tag: str) -> None:
        if tag == "h2" and self._in_h2:
            title = clean_text(" ".join(self._current_title))
            if title and not title.lower().startswith("životopis"):
                self._active_offer = {"title": title, "url": absolutize(self._current_href), "lines": []}
            self._in_h2 = False

    def handle_data(self, data: str) -> None:
        text = clean_text(data)
        if not text:
            return
        if self._in_h2:
            self._current_title.append(text)
        elif self._active_offer is not None:
            self._current_text.append(text)
            self._active_offer.setdefault("lines", []).append(text)

    def close(self) -> None:
        super().close()
        self._finish_offer()

    def _finish_offer(self) -> None:
        if self._active_offer is not None:
            self.offers.append(self._active_offer)
            self._active_offer = None
            self._current_text = []


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("\xa0", " ")).strip()


def absolutize(href: str) -> str:
    return urljoin(BASE_URL, href or "")


def build_search_url(keyword: str, page: int = 1, base_url: str | None = None) -> str:
    """Sestaví URL pro vyhledávání; zachová parametry z --url, pokud je zadán."""
    if base_url:
        parsed = urlparse(base_url)
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))
        if page > 1:
            query["page"] = str(page)
        elif "page" in query:
            query.pop("page")
        return urlunparse(parsed._replace(query=urlencode(query, doseq=True)))

    params: list[tuple[str, str]] = []
    if keyword:
        params.append(("q[]", keyword))
    if page > 1:
        params.append(("page", str(page)))
    return f"{BASE_URL}{SEARCH_PATH}?{urlencode(params)}" if params else f"{BASE_URL}{SEARCH_PATH}"


def fetch_html(url: str, timeout: int, user_agent: str) -> str:
    request = Request(url, headers={"User-Agent": user_agent, "Accept-Language": "cs,en;q=0.8"})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - CLI scraper for user-provided public URL.
        encoding = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(encoding, errors="replace")


def parse_jobs(html: str) -> list[JobOffer]:
    try:
        from bs4 import BeautifulSoup  # type: ignore
    except ImportError:
        return parse_jobs_with_stdlib(html)
    return parse_jobs_with_bs4(html, BeautifulSoup)


def parse_jobs_with_bs4(html: str, soup_factory: object) -> list[JobOffer]:
    soup = soup_factory(html, "html.parser")
    offers: list[JobOffer] = []
    for heading in soup.find_all("h2"):
        link = heading.find("a", href=True)
        title = clean_text(heading.get_text(" "))
        if not link or not looks_like_job_title(title):
            continue
        lines = collect_card_lines(heading)
        offers.append(lines_to_offer(title, absolutize(link.get("href", "")), lines))
    return dedupe_offers(offers)


def parse_jobs_with_stdlib(html: str) -> list[JobOffer]:
    parser = JobsHtmlParser()
    parser.feed(html)
    parser.close()
    offers = [lines_to_offer(str(item["title"]), str(item["url"]), list(item.get("lines", []))) for item in parser.offers]
    return dedupe_offers(offers)


def looks_like_job_title(title: str) -> bool:
    if not title or NOISE_RE.search(title):
        return False
    return len(title) > 2


def collect_card_lines(heading: object) -> list[str]:
    """Vrátí texty mezi aktuálním H2 a dalším H2 v rámci stejného rodiče."""
    lines: list[str] = []
    for sibling in heading.next_siblings:  # type: ignore[attr-defined]
        name = getattr(sibling, "name", None)
        if name == "h2":
            break
        if name is None:
            text = clean_text(str(sibling))
            if text:
                lines.append(text)
            continue
        for text in sibling.stripped_strings:  # type: ignore[attr-defined]
            cleaned = clean_text(text)
            if cleaned:
                lines.append(cleaned)
    return lines


def lines_to_offer(title: str, url: str, raw_lines: Iterable[str]) -> JobOffer:
    lines = [line for line in (clean_text(item) for item in raw_lines) if line]
    lines = [line for line in lines if not line.startswith("Image:") and not line.startswith("hodnocení")]

    salary = next((match.group(0) for line in lines if (match := SALARY_RE.search(line))), "")
    date = next((line for line in lines if is_date_or_deadline(line)), "")
    meaningful = [line for line in lines if line != date and not NOISE_RE.search(line) and not SALARY_RE.fullmatch(line)]

    company = ""
    location = ""
    for line in meaningful:
        if not company and is_probable_company(line):
            company = line
            continue
        if company and not location and is_probable_location(line):
            location = line
            break

    tags = [line for line in meaningful if line not in {company, location} and is_probable_tag(line)]
    return JobOffer(title=title, company=company, location=location, salary=salary, date=date, tags=tags, url=url)


def is_probable_company(line: str) -> bool:
    company_markers = (" s.r.o", " s. r. o", " a.s", " a. s", " spol.", " inc", " ltd", " gmbh", "ag", "se")
    return any(marker in line.lower() for marker in company_markers) or (len(line.split()) <= 6 and not is_probable_location(line))


def is_probable_location(line: str) -> bool:
    location_words = ("praha", "brno", "ostrava", "plzeň", "olomouc", "liberec", "pardubice", "hradec", "české", "remote")
    return any(word in line.lower() for word in location_words) or "–" in line or "+ " in line


def is_probable_tag(line: str) -> bool:
    lowered = line.lower()
    return any(token in lowered for token in ("home", "domova", "remote", "odpověď", "částečný", "plný", "zkrácen"))


def is_date_or_deadline(line: str) -> bool:
    lowered = line.lower()
    months = ("ledna", "února", "března", "dubna", "května", "června", "července", "srpna", "září", "října", "listopadu", "prosince")
    return lowered.startswith(("aktualizováno", "končí")) or any(month in lowered for month in months)


def dedupe_offers(offers: Iterable[JobOffer]) -> list[JobOffer]:
    seen: set[tuple[str, str]] = set()
    result: list[JobOffer] = []
    for offer in offers:
        key = (offer.title, offer.url)
        if key in seen:
            continue
        seen.add(key)
        result.append(offer)
    return result


def write_output(offers: list[JobOffer], output_format: str, output_file: str | None) -> None:
    target = open(output_file, "w", encoding="utf-8", newline="") if output_file else sys.stdout
    try:
        if output_format == "json":
            json.dump([offer.normalized() for offer in offers], target, ensure_ascii=False, indent=2)
            target.write("\n")
        else:
            fieldnames = ["title", "company", "location", "salary", "date", "tags", "url"]
            writer = csv.DictWriter(target, fieldnames=fieldnames)
            writer.writeheader()
            for offer in offers:
                row = offer.normalized()
                row["tags"] = "; ".join(row["tags"])  # type: ignore[arg-type]
                writer.writerow(row)
    finally:
        if output_file:
            target.close()


def scrape(args: argparse.Namespace) -> list[JobOffer]:
    all_offers: list[JobOffer] = []
    for page in range(1, args.pages + 1):
        url = build_search_url(args.keyword, page, args.url)
        print(f"Stahuji stránku {page}: {url}", file=sys.stderr)
        html = fetch_html(url, args.timeout, args.user_agent)
        offers = parse_jobs(html)
        if not offers:
            print(f"Na stránce {page} nebyly nalezeny žádné nabídky; končím.", file=sys.stderr)
            break
        all_offers.extend(offers)
        if page < args.pages:
            time.sleep(args.delay)
    return dedupe_offers(all_offers)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Scraper veřejných nabídek práce z Jobs.cz")
    parser.add_argument("keyword", nargs="?", default="", help="Hledaný výraz, např. python nebo datový analytik")
    parser.add_argument("--url", help="Vlastní URL výsledků Jobs.cz; hodí se pro složitější filtry z prohlížeče")
    parser.add_argument("--pages", type=int, default=1, help="Počet stránek ke stažení (výchozí: 1)")
    parser.add_argument("--delay", type=float, default=2.0, help="Prodleva mezi stránkami v sekundách (výchozí: 2.0)")
    parser.add_argument("--timeout", type=int, default=20, help="Timeout HTTP požadavku v sekundách")
    parser.add_argument("--format", choices=("csv", "json"), default="csv", help="Výstupní formát (výchozí: csv)")
    parser.add_argument("--output", default="jobs.csv", help="Soubor pro uložení výsledků (výchozí: jobs.csv)")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT, help="Vlastní HTTP User-Agent")
    args = parser.parse_args(argv)
    if args.pages < 1:
        parser.error("--pages musí být alespoň 1")
    if args.delay < 0:
        parser.error("--delay nesmí být záporný")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    offers = scrape(args)
    write_output(offers, args.format, args.output)
    print(f"Hotovo: {len(offers)} nabídek.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
