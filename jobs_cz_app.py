#!/usr/bin/env python3
"""Jednoduchá klikací aplikace pro stažení nabídek z Jobs.cz do CSV."""
from __future__ import annotations

import argparse
import queue
import threading
from dataclasses import dataclass
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from jobs_cz_scraper import DEFAULT_USER_AGENT, scrape, write_output

APP_TITLE = "Jobs.cz scraper"
DEFAULT_OUTPUT = Path(__file__).with_name("jobs.csv")


@dataclass(slots=True)
class ScrapeSettings:
    keyword: str = ""
    pages: int = 1
    output: Path = DEFAULT_OUTPUT
    delay: float = 2.0
    timeout: int = 20
    url: str = ""


def build_scrape_namespace(settings: ScrapeSettings) -> argparse.Namespace:
    """Převede nastavení z formuláře na argumenty používané CLI scraperem."""
    return argparse.Namespace(
        keyword=settings.keyword.strip(),
        url=settings.url.strip() or None,
        pages=settings.pages,
        delay=settings.delay,
        timeout=settings.timeout,
        format="csv",
        output=str(settings.output),
        user_agent=DEFAULT_USER_AGENT,
    )


class JobsScraperApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("620x360")
        self.minsize(560, 340)

        self.keyword_var = tk.StringVar(value="python")
        self.pages_var = tk.StringVar(value="1")
        self.url_var = tk.StringVar(value="")
        self.output_var = tk.StringVar(value=str(DEFAULT_OUTPUT))
        self.status_var = tk.StringVar(value="Připraveno. Klikni na tlačítko a stáhnu nabídky do CSV.")
        self.result_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self.worker: threading.Thread | None = None

        self._build_layout()

    def _build_layout(self) -> None:
        root = ttk.Frame(self, padding=16)
        root.pack(fill=tk.BOTH, expand=True)
        root.columnconfigure(1, weight=1)

        title = ttk.Label(root, text="Stažení nabídek práce z Jobs.cz", font=("TkDefaultFont", 14, "bold"))
        title.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 14))

        ttk.Label(root, text="Co hledat:").grid(row=1, column=0, sticky="w", pady=6)
        ttk.Entry(root, textvariable=self.keyword_var).grid(row=1, column=1, columnspan=2, sticky="ew", pady=6)

        ttk.Label(root, text="Počet stránek:").grid(row=2, column=0, sticky="w", pady=6)
        ttk.Spinbox(root, from_=1, to=20, textvariable=self.pages_var, width=8).grid(row=2, column=1, sticky="w", pady=6)

        ttk.Label(root, text="URL z Jobs.cz (volitelné):").grid(row=3, column=0, sticky="w", pady=6)
        ttk.Entry(root, textvariable=self.url_var).grid(row=3, column=1, columnspan=2, sticky="ew", pady=6)

        ttk.Label(root, text="Kam uložit CSV:").grid(row=4, column=0, sticky="w", pady=6)
        ttk.Entry(root, textvariable=self.output_var).grid(row=4, column=1, sticky="ew", pady=6)
        ttk.Button(root, text="Vybrat…", command=self.choose_output).grid(row=4, column=2, padx=(8, 0), pady=6)

        help_text = (
            "Tip: nech URL prázdné a vyplň jen hledaný výraz. "
            "Pokud si na Jobs.cz naklikáš filtry, vlož sem jejich URL."
        )
        ttk.Label(root, text=help_text, foreground="#555", wraplength=560).grid(
            row=5, column=0, columnspan=3, sticky="ew", pady=(8, 12)
        )

        self.start_button = ttk.Button(root, text="Stáhnout nabídky do CSV", command=self.start_scraping)
        self.start_button.grid(row=6, column=0, columnspan=3, sticky="ew", ipady=8, pady=(0, 12))

        ttk.Label(root, textvariable=self.status_var, wraplength=560).grid(row=7, column=0, columnspan=3, sticky="ew")

    def choose_output(self) -> None:
        filename = filedialog.asksaveasfilename(
            title="Kam uložit CSV",
            defaultextension=".csv",
            initialfile=Path(self.output_var.get() or DEFAULT_OUTPUT).name,
            filetypes=(("CSV soubor", "*.csv"), ("Všechny soubory", "*.*")),
        )
        if filename:
            self.output_var.set(filename)

    def start_scraping(self) -> None:
        if self.worker and self.worker.is_alive():
            return

        settings = self._read_settings()
        if settings is None:
            return

        self.start_button.config(state=tk.DISABLED)
        self.status_var.set("Stahuji nabídky… aplikaci nezavírej.")
        self.worker = threading.Thread(target=self._scrape_in_background, args=(settings,), daemon=True)
        self.worker.start()
        self.after(200, self._poll_result_queue)

    def _read_settings(self) -> ScrapeSettings | None:
        try:
            pages = int(self.pages_var.get())
        except ValueError:
            messagebox.showerror(APP_TITLE, "Počet stránek musí být celé číslo.")
            return None
        if pages < 1:
            messagebox.showerror(APP_TITLE, "Počet stránek musí být alespoň 1.")
            return None

        output = Path(self.output_var.get()).expanduser()
        if not output.name:
            messagebox.showerror(APP_TITLE, "Vyber soubor, kam se má CSV uložit.")
            return None

        return ScrapeSettings(
            keyword=self.keyword_var.get(),
            pages=pages,
            output=output,
            url=self.url_var.get(),
        )

    def _scrape_in_background(self, settings: ScrapeSettings) -> None:
        try:
            settings.output.parent.mkdir(parents=True, exist_ok=True)
            args = build_scrape_namespace(settings)
            offers = scrape(args)
            write_output(offers, "csv", str(settings.output))
        except Exception as exc:  # GUI needs to show a friendly error instead of crashing the window.
            self.result_queue.put(("error", exc))
            return
        self.result_queue.put(("done", (len(offers), settings.output)))

    def _poll_result_queue(self) -> None:
        try:
            status, payload = self.result_queue.get_nowait()
        except queue.Empty:
            self.after(200, self._poll_result_queue)
            return

        self.start_button.config(state=tk.NORMAL)
        if status == "done":
            count, output = payload
            self.status_var.set(f"Hotovo: staženo {count} nabídek. CSV je uložené tady: {output}")
            messagebox.showinfo(APP_TITLE, f"Hotovo!\n\nStaženo nabídek: {count}\nCSV soubor:\n{output}")
        else:
            self.status_var.set(f"Nepovedlo se stáhnout nabídky: {payload}")
            messagebox.showerror(APP_TITLE, f"Nepovedlo se stáhnout nabídky.\n\n{payload}")


def main() -> int:
    app = JobsScraperApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
