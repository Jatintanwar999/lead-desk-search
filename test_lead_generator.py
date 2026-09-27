"""Offline checks for business searches; no real provider requests."""

import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

import lead_generator as app


class SearchTests(unittest.TestCase):
    def clean(self, **overrides):
        return app.validate_search({"query": "dentist", "city": "Example City", "limit": 3, **overrides})

    def test_preview_and_demo_never_read_credentials_or_call_network(self):
        with patch.object(app, "_load_config", side_effect=AssertionError("No configuration access")), \
                patch.object(app, "_request", side_effect=AssertionError("No network")):
            self.assertEqual(app.preview_search(self.clean())["search_text"], "dentist in Example City")
            leads = app.search_leads(self.clean())
        self.assertEqual(len(leads), 3)
        self.assertTrue(all(item["website"].endswith(".example") for item in leads))
        self.assertTrue(all(item["phone"] == "" for item in leads))

    def test_invalid_inputs_fail_before_provider_access(self):
        for payload in ([], {"query": "x", "city": "City"}, {"query": "dentist", "city": ""}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                app.validate_search(payload)
        for change in ({"limit": 26}, {"limit": True}, {"limit": "3"}, {"limit": 0},
                       {"mode": "bulk"}, {"query": "a\nb"}, {"query": "a\ud800b"}, {"city": "x" * 121}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.clean(**change)

    def test_recursive_template_preserves_integer_limit_and_json_text(self):
        clean = self.clean(query='Book "repair"')
        result = app._render_input({"terms": ["{{search}}"], "options": {"count": "{{limit}}"}}, clean)
        self.assertEqual(result, {"terms": ['Book "repair" in Example City'], "options": {"count": 3}})
        self.assertIsInstance(result["options"]["count"], int)
        for template in ({"search": "{{search}}"}, {"count": "{{limit}}"},
                         {"search": "{{query}}", "count": "{{limit}}"},
                         {"search": "{{search}}", "count": "{{limit}}", "bad": "{{secret}}"}):
            with self.subTest(template=template), self.assertRaises(ValueError):
                app._render_input(template, clean)

    def test_basic_mapping_deduplication_and_limit(self):
        items = [{"title": "Fixture", "phoneUnformatted": "+100", "website": "fixture.example",
                  "address": "Somewhere", "totalScore": 4.5, "reviewsCount": 12},
                 {"name": "fixture", "phone": "+1 00", "address": "Somewhere"},
                 {"name": "Other", "website": "javascript:alert(1)", "rating": "NaN", "reviews": -1},
                 {"name": "Closed", "permanentlyClosed": True},
                 {"name": "Third"}]
        leads = app._normalize(items, 2)
        self.assertEqual([row["name"] for row in leads], ["Fixture", "Other"])
        self.assertEqual(leads[0]["website"], "https://fixture.example")
        self.assertEqual(leads[1]["rating"], "")
        self.assertEqual(leads[1]["website"], "")
        self.assertEqual(leads[1]["reviews"], "")
        self.assertEqual(set(leads[0]), set(app.FIELDS))

    def test_csv_preserves_unicode_and_neutralizes_formulas(self):
        content = app.csv_bytes([{"name": " =SUM(1,2)", "phone": "+123", "address": "Café",
                                  "website": "@link", "rating": 4, "reviews": 10}])
        self.assertTrue(content.startswith(b"\xef\xbb\xbf"))
        row = next(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
        self.assertEqual(row["name"], "' =SUM(1,2)")
        self.assertEqual(row["phone"], "'+123")
        self.assertEqual(row["address"], "Café")
        self.assertEqual(row["website"], "'@link")
