import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import facet_url_audit as f  # noqa: E402

FIX = os.path.join(ROOT, "fixtures")


class ClassifyTests(unittest.TestCase):
    def test_shopify_facets(self):
        self.assertEqual(f.classify_param("filter.v.option.size"), "facet")
        self.assertEqual(f.classify_param("filter.p.vendor"), "facet")
        self.assertEqual(f.classify_param("constraint"), "facet")

    def test_woo_facets(self):
        self.assertEqual(f.classify_param("filter_color"), "facet")
        self.assertEqual(f.classify_param("query_type_color"), "facet")
        self.assertEqual(f.classify_param("min_price"), "facet")

    def test_sort_tracking_benign(self):
        self.assertEqual(f.classify_param("sort_by"), "sort")
        self.assertEqual(f.classify_param("orderby"), "sort")
        self.assertEqual(f.classify_param("utm_source"), "tracking")
        self.assertEqual(f.classify_param("fbclid"), "tracking")
        self.assertEqual(f.classify_param("srsltid"), "tracking")
        self.assertEqual(f.classify_param("page"), "benign")
        self.assertEqual(f.classify_param("variant"), "benign")
        self.assertEqual(f.classify_param("PHPSESSID"), "session")
        self.assertEqual(f.classify_param("add-to-cart"), "unknown")

    def test_platform_hint(self):
        self.assertEqual(f.platform_hint(["filter.v.option.Size", "sort_by"]), "shopify")
        self.assertEqual(f.platform_hint(["filter_color", "orderby"]), "woocommerce")


class ReaderTests(unittest.TestCase):
    def test_plain_list(self):
        rows = f.read_urls(os.path.join(FIX, "urls.txt"))
        self.assertEqual(len(rows), 21)

    def test_log_googlebot_only(self):
        rows = dict(f.read_urls(os.path.join(FIX, "access.log"), googlebot_only=True,
                                base="https://www.example.ae"))
        self.assertEqual(rows["https://www.example.ae/collections/oud-perfume?sort_by=price-ascending"], 2)
        self.assertNotIn("https://www.example.ae/collections/oud-perfume?sort_by=best-selling", rows)

    def test_csv(self):
        rows = dict(f.read_urls(os.path.join(FIX, "search-console-pages.csv")))
        self.assertEqual(rows["https://www.example.ae/collections/bakhoor"], 120)


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = f.audit(f.read_urls(os.path.join(FIX, "urls.txt")))

    def pattern(self, path, params):
        for p in self.report["patterns"]:
            if p["path"] == path and p["params"] == params:
                return p
        self.fail(f"pattern not found: {path} {params}")

    def test_multi_facet(self):
        p = self.pattern("/collections/oud-perfume", ["filter.v.option.size", "filter.v.price.lte"])
        self.assertIn("MULTI_FACET_COMBINATION", p["issues"])
        self.assertTrue(p["waste"])
        self.assertEqual(p["unique_urls"], 2)  # same filters in two orders

    def test_sort_is_waste(self):
        p = self.pattern("/collections/oud-perfume", ["sort_by"])
        self.assertIn("SORT_OR_LIMIT_PARAM", p["issues"])
        self.assertEqual(p["unique_urls"], 3)

    def test_pagination_not_waste(self):
        p = self.pattern("/collections/oud-perfume", ["page"])
        self.assertFalse(p["waste"])

    def test_variant_not_waste(self):
        p = self.pattern("/products/royal-oud", ["variant"])
        self.assertFalse(p["waste"])

    def test_order_duplicates(self):
        self.assertEqual(self.report["summary"]["parameter_order_duplicates"], 1)

    def test_arabic_path_grouped_separately(self):
        paths = {p["path"] for p in self.report["paths_with_waste"]}
        self.assertIn("/ar/collections/oud-perfume", paths)

    def test_robots_suggestions(self):
        lines = self.report["robots_suggestions"]
        self.assertIn("Disallow: /*?*sort_by=", lines)
        self.assertIn("Disallow: /*?*filter.", lines)
        self.assertNotIn("Disallow: /*?*utm_source=", lines)


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, os.path.join(ROOT, "facet_url_audit.py"), *args],
                              capture_output=True, text=True)

    def test_cli_exit_zero_and_exports(self):
        with tempfile.TemporaryDirectory() as d:
            j = os.path.join(d, "report.json")
            c = os.path.join(d, "report.csv")
            r = self.run_cli(os.path.join(FIX, "urls.txt"), "--json", j, "--csv", c)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Crawl-waste URLs", r.stdout)
            with open(j, encoding="utf-8") as fh:
                data = json.load(fh)
            self.assertGreater(data["summary"]["waste_urls"], 0)
            with open(c, encoding="utf-8") as fh:
                self.assertTrue(fh.readline().startswith("path,params"))

    def test_cli_log(self):
        r = self.run_cli(os.path.join(FIX, "access.log"), "--googlebot-only",
                         "--base", "https://www.example.ae")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_cli_missing_file(self):
        r = self.run_cli(os.path.join(FIX, "does-not-exist.txt"))
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
