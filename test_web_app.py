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
