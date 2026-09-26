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
