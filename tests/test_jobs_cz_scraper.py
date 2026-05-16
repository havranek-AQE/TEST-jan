from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import unittest

from jobs_cz_app import ScrapeSettings, build_scrape_namespace
from jobs_cz_scraper import build_search_url, parse_args, parse_jobs
from jobs_cz_web_app import settings_from_form, build_scrape_namespace as build_web_namespace


class JobsCzScraperTest(unittest.TestCase):
    def test_parse_sample_jobs(self) -> None:
        html = Path("tests/fixtures/jobs_sample.html").read_text(encoding="utf-8")

        offers = parse_jobs(html)

        self.assertEqual(len(offers), 2)
        self.assertEqual(offers[0].title, "Python Developer")
        self.assertEqual(offers[0].company, "Acme s.r.o.")
        self.assertEqual(offers[0].location, "Praha – Karlín")
        self.assertEqual(offers[0].salary, "80 000 – 120 000 Kč")
        self.assertEqual(offers[0].url, "https://www.jobs.cz/rpd/123")
        self.assertEqual(offers[1].title, "Data Engineer")

    def test_build_search_url_with_keyword_and_page(self) -> None:
        self.assertEqual(
            build_search_url("python", 2),
            "https://www.jobs.cz/prace/?q%5B%5D=python&page=2",
        )

    def test_build_search_url_preserves_custom_url_filters(self) -> None:
        self.assertEqual(
            build_search_url("", 3, "https://www.jobs.cz/prace/?q%5B%5D=python&foo=bar"),
            "https://www.jobs.cz/prace/?q%5B%5D=python&foo=bar&page=3",
        )

    def test_web_form_builds_csv_namespace(self) -> None:
        settings = settings_from_form({"keyword": ["python"], "pages": ["2"], "output": ["out"]})
        args = build_web_namespace(settings)

        self.assertEqual(settings.output, Path("out.csv"))
        self.assertEqual(args.keyword, "python")
        self.assertEqual(args.pages, 2)
        self.assertEqual(args.format, "csv")
        self.assertEqual(args.output, "out.csv")

    def test_web_form_rejects_invalid_pages(self) -> None:
        with self.assertRaises(ValueError):
            settings_from_form({"pages": ["0"]})

    def test_app_settings_build_csv_namespace(self) -> None:
        args = build_scrape_namespace(ScrapeSettings(keyword="python", pages=2, output=Path("out.csv")))

        self.assertEqual(args.keyword, "python")
        self.assertEqual(args.pages, 2)
        self.assertEqual(args.format, "csv")
        self.assertEqual(args.output, "out.csv")

    def test_parse_args_defaults_to_csv_file(self) -> None:
        args = parse_args([])

        self.assertEqual(args.format, "csv")
        self.assertEqual(args.output, "jobs.csv")

    def test_parse_args_rejects_invalid_pages(self) -> None:
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            parse_args(["python", "--pages", "0"])


if __name__ == "__main__":
    unittest.main()
