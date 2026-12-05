"""Offline HTTP boundary and demo workflow tests."""
import csv
import http.client
import io
import json
import threading
import unittest
from unittest.mock import patch

import web_app


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = web_app.LeadDeskServer(0)
        cls.port = cls.server.server_port
        cls.origin = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        defaults = {"Origin": self.origin, "Content-Type": "application/json"}
        defaults.update(headers or {})
        connection.request(method, path, body, defaults)
        response = connection.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return result

    def search_body(self, **kwargs):
        payload = {"query": "Bakeries", "city": "Example City", "limit": 3, "mode": "demo"}
        payload.update(kwargs)
        return json.dumps(payload)

    def test_preview_and_demo_csv_without_network(self):
        with patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("Network used")):
            status, _, body = self.request("POST", "/api/preview", self.search_body())
            self.assertEqual(status, 200)
            self.assertIn("Bakeries", json.loads(body)["search_text"])
            status, _, body = self.request("POST", "/api/search", self.search_body())
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertEqual(result["mode"], "demo")
        self.assertEqual(result["count"], 3)
        status, headers, csv_content = self.request("GET", result["download_url"])
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers["Content-Disposition"])
        rows = list(csv.DictReader(io.StringIO(csv_content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["name"], result["leads"][0]["name"])

    def test_invalid_host_and_origin_cannot_start_provider(self):
        with patch("lead_generator.search_leads") as search:
            for headers in [{"Host": f"attacker.example:{self.port}"},
                            {"Host": "127.0.0.1:1"},
                            {"Origin": "https://attacker.example"},
                            {"Origin": "null"}, {"Origin": ""},
                            {"Origin": self.origin + "/unexpected"}]:
                with self.subTest(headers=headers):
                    self.assertEqual(self.request("POST", "/api/search", self.search_body(mode="live"), headers)[0], 403)
            search.assert_not_called()

    def test_invalid_inputs_and_content_types(self):
        for body in ["null", "[]", "{", self.search_body(limit=26), self.search_body(limit=True)]:
            self.assertEqual(self.request("POST", "/api/search", body)[0], 400)
        self.assertEqual(self.request("POST", "/api/search", self.search_body(),
                                     {"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("POST", "/api/search", "x" * 4097)[0], 400)

    def test_static_allowlist_and_no_private_config_route(self):
        for path in ["/../README.md", "/apify_config.local.json", "/api/admin", "/api/history"]:
            self.assertEqual(self.request("GET", path)[0], 404)
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"Lead desk", body)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        status, _, body = self.request("GET", "/api/config")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"max_results": 25})

    def test_export_requires_current_result_token(self):
        _, _, body = self.request("POST", "/api/search", self.search_body())
        old_url = json.loads(body)["download_url"]
        self.request("POST", "/api/search", self.search_body())
        self.assertEqual(self.request("GET", old_url)[0], 404)
        self.assertEqual(self.request("GET", "/api/export.csv?result=wrong")[0], 404)
        self.assertEqual(self.request("GET", "/api/export.csv?result=%C3%A9")[0], 404)

    def test_parallel_search_rejected(self):
        with self.server.search_lock:
            with patch("lead_generator.search_leads") as search:
                self.assertEqual(self.request("POST", "/api/search", self.search_body())[0], 409)
                search.assert_not_called()

    def test_malformed_request_path_is_rejected(self):
        self.assertEqual(self.request("GET", "http://[", headers={"Host": f"127.0.0.1:{self.port}"})[0], 400)

    def test_provider_errors_never_expose_unexpected_details(self):
        with patch("lead_generator.search_leads", side_effect=OSError("sensitive-provider-detail")):
            status, _, body = self.request("POST", "/api/search", self.search_body())
        self.assertEqual(status, 500)
        self.assertNotIn(b"sensitive-provider-detail", body)


if __name__ == "__main__":
    unittest.main()
