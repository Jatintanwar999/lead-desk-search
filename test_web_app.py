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
