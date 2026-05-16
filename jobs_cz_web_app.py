#!/usr/bin/env python3
"""Lokální webová aplikace pro stažení nabídek z Jobs.cz do CSV.

Aplikace běží jen na počítači uživatele (localhost), zobrazí formulář v
prohlížeči a po kliknutí uloží CSV přímo na disk.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
from typing import Any
from urllib.parse import parse_qs
import webbrowser

from jobs_cz_scraper import DEFAULT_USER_AGENT, scrape, write_output

HOST = "127.0.0.1"
PORT = 8765
DEFAULT_OUTPUT = Path(__file__).with_name("jobs.csv")


@dataclass(slots=True)
class WebScrapeSettings:
    keyword: str = "python"
    pages: int = 1
    url: str = ""
    output: Path = DEFAULT_OUTPUT


def build_scrape_namespace(settings: WebScrapeSettings) -> argparse.Namespace:
    """Převede nastavení z webového formuláře na argumenty scraperu."""
    return argparse.Namespace(
        keyword=settings.keyword.strip(),
        url=settings.url.strip() or None,
        pages=settings.pages,
        delay=2.0,
        timeout=20,
        format="csv",
        output=str(settings.output),
        user_agent=DEFAULT_USER_AGENT,
    )


def settings_from_form(form: dict[str, list[str]]) -> WebScrapeSettings:
    """Načte a zvaliduje hodnoty z HTML formuláře."""
    keyword = form.get("keyword", ["python"])[0].strip()
    url = form.get("url", [""])[0].strip()
    output_text = form.get("output", [str(DEFAULT_OUTPUT)])[0].strip() or str(DEFAULT_OUTPUT)

    try:
        pages = int(form.get("pages", ["1"])[0])
    except ValueError as exc:
        raise ValueError("Počet stránek musí být celé číslo.") from exc
    if pages < 1:
        raise ValueError("Počet stránek musí být alespoň 1.")
    if pages > 20:
        raise ValueError("Z bezpečnostních důvodů je maximum 20 stránek najednou.")

    output = Path(output_text).expanduser()
    if not output.name:
        raise ValueError("Vyplň, kam se má CSV uložit.")
    if output.suffix.lower() != ".csv":
        output = output.with_suffix(".csv")

    return WebScrapeSettings(keyword=keyword, pages=pages, url=url, output=output)


def render_page(message: str = "", is_error: bool = False, settings: WebScrapeSettings | None = None) -> str:
    settings = settings or WebScrapeSettings()
    escaped_message = escape(message)
    alert_class = "error" if is_error else "success"
    alert = f'<div class="alert {alert_class}">{escaped_message}</div>' if message else ""
    return f"""<!doctype html>
<html lang="cs">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Jobs.cz scraper</title>
  <style>
    body {{ font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #f5f7fb; margin: 0; }}
    main {{ max-width: 760px; margin: 40px auto; background: white; padding: 32px; border-radius: 18px; box-shadow: 0 10px 35px rgba(20, 35, 70, .12); }}
    h1 {{ margin-top: 0; }}
    label {{ display: block; margin: 18px 0 6px; font-weight: 700; }}
    input {{ width: 100%; box-sizing: border-box; font: inherit; padding: 12px; border: 1px solid #cbd5e1; border-radius: 10px; }}
    .hint {{ color: #64748b; font-size: .95rem; margin-top: 6px; }}
    button {{ margin-top: 24px; width: 100%; border: 0; border-radius: 12px; padding: 16px; font: inherit; font-weight: 800; cursor: pointer; color: white; background: #2563eb; }}
    button:hover {{ background: #1d4ed8; }}
    .alert {{ padding: 14px 16px; border-radius: 12px; margin-bottom: 20px; white-space: pre-wrap; }}
    .success {{ background: #dcfce7; color: #14532d; }}
    .error {{ background: #fee2e2; color: #7f1d1d; }}
    code {{ background: #eef2ff; padding: 2px 6px; border-radius: 6px; }}
  </style>
</head>
<body>
  <main>
    <h1>Jobs.cz scraper</h1>
    <p>Vyplň formulář a klikni na tlačítko. CSV se uloží přímo na disk.</p>
    {alert}
    <form method="post" action="/scrape">
      <label for="keyword">Co hledat</label>
      <input id="keyword" name="keyword" value="{escape(settings.keyword)}" placeholder="např. python nebo datový analytik">

      <label for="pages">Počet stránek</label>
      <input id="pages" name="pages" type="number" min="1" max="20" value="{settings.pages}">
      <div class="hint">Doporučení: začni s 1 stránkou.</div>

      <label for="url">URL z Jobs.cz (volitelné)</label>
      <input id="url" name="url" value="{escape(settings.url)}" placeholder="Vlož sem URL, pokud si na Jobs.cz naklikáš filtry">

      <label for="output">Kam uložit CSV na disku</label>
      <input id="output" name="output" value="{escape(str(settings.output))}">
      <div class="hint">Výchozí cesta je <code>{escape(str(DEFAULT_OUTPUT))}</code>.</div>

      <button type="submit">Stáhnout nabídky do CSV</button>
    </form>
  </main>
</body>
</html>"""


class JobsCzWebHandler(BaseHTTPRequestHandler):
    server_version = "JobsCzWebScraper/1.0"

    def do_GET(self) -> None:
        if self.path not in {"/", "/index.html"}:
            self.send_error(HTTPStatus.NOT_FOUND, "Stránka neexistuje")
            return
        self._send_html(render_page())

    def do_POST(self) -> None:
        if self.path != "/scrape":
            self.send_error(HTTPStatus.NOT_FOUND, "Stránka neexistuje")
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length).decode("utf-8")
            settings = settings_from_form(parse_qs(raw_body, keep_blank_values=True))
            settings.output.parent.mkdir(parents=True, exist_ok=True)
            args = build_scrape_namespace(settings)
            offers = scrape(args)
            write_output(offers, "csv", str(settings.output))
        except Exception as exc:  # Web app should return a clear error page instead of dropping the connection.
            fallback_settings = WebScrapeSettings()
            self._send_html(render_page(f"Nepovedlo se stáhnout nabídky:\n{exc}", True, fallback_settings), HTTPStatus.BAD_REQUEST)
            return

        message = f"Hotovo! Staženo nabídek: {len(offers)}\nCSV soubor je uložený tady:\n{settings.output}"
        self._send_html(render_page(message, False, settings))

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - signature required by BaseHTTPRequestHandler.
        return

    def _send_html(self, html: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        encoded = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


def open_browser(url: str) -> None:
    threading.Timer(0.4, lambda: webbrowser.open(url)).start()


def run_server(host: str = HOST, port: int = PORT, open_in_browser: bool = True) -> None:
    server = ThreadingHTTPServer((host, port), JobsCzWebHandler)
    url = f"http://{host}:{port}/"
    if open_in_browser:
        open_browser(url)
    print(f"Webová aplikace běží na {url}")
    print("Pro ukončení stiskni Ctrl+C.")
    server.serve_forever()


def main() -> int:
    run_server()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
