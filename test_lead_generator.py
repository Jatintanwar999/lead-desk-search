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


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config_path = Path(self.temp.name) / "apify_config.local.json"
        config_patch = patch.object(app, "CONFIG_PATH", self.config_path)
        config_patch.start()
        self.addCleanup(config_patch.stop)
        env_patch = patch.dict(app.os.environ, {}, clear=True)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.clean = app.validate_search({"query": "dentist", "city": "Example City", "mode": "live", "limit": 2})

    def config(self):
        self.config_path.write_text(json.dumps({"api_token": "fixture-token", "actor_id": "fixture-actor",
                                               "input_template": {"search": "{{search}}", "count": "{{limit}}"}}))

    def test_missing_config_is_actionable_and_environment_overrides_local_values(self):
        with self.assertRaisesRegex(ValueError, "APIFY_API_TOKEN"):
            app.search_leads(self.clean)
        self.config()
        with patch.dict(app.os.environ, {"APIFY_API_TOKEN": "environment-token", "APIFY_ACTOR_ID": "owner/custom"}):
            token, actor, _ = app._load_config()
        self.assertEqual(token, "environment-token")
        self.assertEqual(actor, "owner~custom")
        with patch.dict(app.os.environ, {"APIFY_ACTOR_ID": "https://invalid.example/actor"}):
            with self.assertRaisesRegex(ValueError, "valid APIFY_ACTOR_ID"):
                app._load_config()

    def test_live_search_polls_and_limits_dataset_and_output(self):
        self.config()
        replies = [{"data": {"id": "run-test", "status": "RUNNING"}},
                   {"data": {"id": "run-test", "status": "SUCCEEDED", "defaultDatasetId": "dataset-test"}},
                   [{"name": "One"}, {"name": "Two"}, {"name": "Three"}]]
        with patch.object(app, "_request", side_effect=replies) as request, patch.object(app.time, "sleep"):
            leads = app.search_leads(self.clean)
        self.assertEqual(len(leads), 2)
        self.assertEqual(request.call_args_list[0].kwargs["body"]["count"], 2)
        self.assertEqual(request.call_args_list[0].kwargs["query"]["maxTotalChargeUsd"], "1")
        self.assertEqual(request.call_args_list[-1].kwargs["query"]["limit"], 2)
        self.assertEqual(len(request.call_args_list), 3)

    def test_timeout_requests_abort_without_starting_another_run(self):
        self.config()
        with patch.object(app, "_request", side_effect=[{"data": {"id": "run-test", "status": "RUNNING"}}, {}]) as request, \
                patch.object(app.time, "monotonic", side_effect=[0, 121]):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                app.search_leads(self.clean)
        self.assertEqual(request.call_args_list[-1].args[1], "actor-runs/run-test/abort")
        self.assertEqual(len(request.call_args_list), 2)

    def test_failed_run_and_invalid_remote_reference_are_safe_errors(self):
        self.config()
        for run in ({"id": "run-test", "status": "FAILED"}, {"id": "../private", "status": "RUNNING"}):
            with self.subTest(run=run), patch.object(app, "_request", return_value={"data": run}):
                with self.assertRaises(RuntimeError) as raised:
                    app.search_leads(self.clean)
                self.assertNotIn("fixture-token", str(raised.exception))
                self.assertNotIn("../private", str(raised.exception))

    def test_http_uses_header_credentials_and_does_not_echo_error_content(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b'{"data": {}}'
        opener = Mock()
        opener.open.return_value = response
        with patch.object(app, "build_opener", return_value=opener):
            app._request("fixture-token", "acts/fixture-actor/runs", body={})
        request = opener.open.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer fixture-token")
        self.assertNotIn("fixture-token", request.full_url)
        error = HTTPError("https://api.apify.com/private", 401, "fixture-token", {}, io.BytesIO(b"private actor and key"))
        opener.open.side_effect = error
        with patch.object(app, "build_opener", return_value=opener), self.assertRaisesRegex(RuntimeError, "HTTP 401") as raised:
            app._request("fixture-token", "anything")
        self.assertNotIn("fixture-token", str(raised.exception))
        self.assertNotIn("private", str(raised.exception))
        opener.open.side_effect = URLError("fixture-token private URL")
        with patch.object(app, "build_opener", return_value=opener), self.assertRaisesRegex(RuntimeError, "run may have started"):
            app._request("fixture-token", "anything", body={})


if __name__ == "__main__":
    unittest.main()
