"""Python 3.12+: local business search and CSV exports."""

from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


MAX_RESULTS = 25
FIELDS = ("name", "phone", "website", "address", "rating", "reviews")
CONFIG_PATH = Path(__file__).resolve().parent / "apify_config.local.json"
API_BASE = "https://api.apify.com/v2/"
RUN_TIMEOUT_SECONDS = 120
POLL_SECONDS = 2
MAX_RESPONSE_BYTES = 2 * 1024 * 1024


def _text(value, maximum=500):
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return ""
    return " ".join(str(value).split())[:maximum]


def validate_search(payload):
    """Validate the query, city, result count, and data source."""
    if not isinstance(payload, dict):
        raise ValueError("Search must be a JSON object.")
    result = {}
    for field in ("query", "city"):
        value = payload.get(field)
        if not isinstance(value, str) or any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise ValueError(f"{field.capitalize()} must be plain text.")
        value = " ".join(value.split())
        if not 2 <= len(value) <= 120:
            raise ValueError(f"{field.capitalize()} must be 2–120 characters.")
        result[field] = value
    limit = payload.get("limit", MAX_RESULTS)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_RESULTS:
        raise ValueError(f"Lead count must be a whole number from 1 to {MAX_RESULTS}.")
    mode = payload.get("mode", "demo")
    if mode not in ("demo", "live"):
        raise ValueError("Choose demo or live mode.")
    result.update(limit=limit, mode=mode)
    return result


def preview_search(clean):
    clean = validate_search(clean)
    return {**clean, "search_text": f"{clean['query']} in {clean['city']}"}
