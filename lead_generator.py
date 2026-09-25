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


def _load_config():
    config = {}
    if CONFIG_PATH.exists():
        try:
            if CONFIG_PATH.stat().st_size > 65536:
                raise ValueError
            config = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            raise ValueError("The local provider configuration is not valid JSON.") from None
        if not isinstance(config, dict):
            raise ValueError("The local provider configuration must be a JSON object.")
    token = os.environ.get("APIFY_API_TOKEN") or config.get("api_token", "")
    actor_id = os.environ.get("APIFY_ACTOR_ID") or config.get("actor_id", "")
    if not isinstance(token, str) or not token.strip() or any(char.isspace() for char in token):
        raise ValueError("Set your own APIFY_API_TOKEN or api_token in the local configuration.")
    if (not isinstance(actor_id, str) or len(actor_id) > 120
            or not re.fullmatch(r"[A-Za-z0-9_-]+(?:[~/][A-Za-z0-9_-]+)?", actor_id)):
        raise ValueError("Set your own valid APIFY_ACTOR_ID or actor_id in the local configuration.")
    template = config.get("input_template")
    if not isinstance(template, dict) or not template:
        raise ValueError("Add your selected provider's input_template to the local configuration.")
    return token, actor_id.replace("/", "~"), template


def _render_input(template, clean):
    replacements = {"query": clean["query"], "city": clean["city"],
                    "search": preview_search(clean)["search_text"], "limit": clean["limit"]}
    used = set()

    def render(value, depth=0):
        if depth > 12:
            raise ValueError("The provider input template is too deeply nested.")
        if isinstance(value, dict):
            return {key: render(item, depth + 1) for key, item in value.items()}
        if isinstance(value, list):
            return [render(item, depth + 1) for item in value]
        if not isinstance(value, str):
            return value
        tokens = re.findall(r"\{\{(.*?)\}\}", value)
        if any(token not in replacements for token in tokens):
            raise ValueError("The input template contains an unsupported placeholder.")
        used.update(tokens)
        if value == "{{limit}}":
            return clean["limit"]
        return re.sub(r"\{\{(.*?)\}\}", lambda match: str(replacements[match.group(1)]), value)

    result = render(template)
    if "limit" not in used or not ("search" in used or {"query", "city"}.issubset(used)):
        raise ValueError("The input template must include {{limit}} and either {{search}} or both {{query}} and {{city}}.")
    return result


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request(token, endpoint, *, body=None, query=None):
    """Send credentials only to the fixed HTTPS API; never echo upstream error bodies."""
    url = API_BASE + endpoint
    if query:
        url += "?" + urlencode(query)
    request = Request(url, data=json.dumps(body).encode("utf-8") if body is not None else None,
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                               "User-Agent": "LeadDesk/1.0"})
    try:
        with build_opener(_NoRedirect()).open(request, timeout=15) as response:
            content = response.read(MAX_RESPONSE_BYTES + 1)
        if len(content) > MAX_RESPONSE_BYTES:
            raise RuntimeError("The provider response was too large.")
        return json.loads(content)
    except HTTPError as error:
        code = error.code
        error.close()
        raise RuntimeError(f"Provider request failed (HTTP {code}). Check your provider console.") from None
    except (URLError, OSError, TimeoutError):
        extra = " A run may have started; check your provider console before retrying." if body is not None else ""
        raise RuntimeError("Could not reach the provider." + extra) from None
    except (ValueError, UnicodeDecodeError):
        raise RuntimeError("The provider returned an invalid response.") from None


def _remote_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", value):
        raise RuntimeError("The provider returned an invalid run or dataset reference.")
    return value


def _run_data(value):
    if not isinstance(value, dict) or not isinstance(value.get("data"), dict):
        raise RuntimeError("The provider returned an invalid run response.")
    return value["data"]


def _abort(token, run_id):
    try:
        _request(token, f"actor-runs/{run_id}/abort", body={})
    except RuntimeError:
        return False
    return True


def _live_items(clean):
    token, actor_id, template = _load_config()
    body = _render_input(template, clean)
    run = _run_data(_request(token, f"acts/{actor_id}/runs", body=body,
                            query={"timeout": RUN_TIMEOUT_SECONDS, "maxTotalChargeUsd": "1"}))
    run_id = _remote_id(run.get("id"))
    deadline = time.monotonic() + RUN_TIMEOUT_SECONDS
    finished = False
    try:
        while run.get("status") != "SUCCEEDED":
            status = run.get("status")
            if status in {"FAILED", "TIMED-OUT", "ABORTED"}:
                finished = True
                raise RuntimeError("The provider run did not complete. Check your provider console.")
            if status not in {"READY", "RUNNING", "TIMING-OUT", "ABORTING"}:
                raise RuntimeError("The provider returned an unexpected run status.")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError("The search timed out. Check your provider console before retrying.")
            time.sleep(min(POLL_SECONDS, remaining))
            run = _run_data(_request(token, f"actor-runs/{run_id}"))
        finished = True
        dataset_id = _remote_id(run.get("defaultDatasetId"))
        items = _request(token, f"datasets/{dataset_id}/items",
                         query={"format": "json", "clean": "true", "limit": clean["limit"]})
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise RuntimeError("The provider dataset must contain a JSON list of business records.")
        return items[:clean["limit"]]
    finally:
        if not finished:
            _abort(token, run_id)


def _website(value):
    value = _text(value, 1000)
    if not value:
        return ""
    if "://" not in value:
        value = "https://" + value
    try:
        parsed = urlsplit(value)
        _ = parsed.port
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password
                or any(char.isspace() for char in value)):
            return ""
        return value
    except ValueError:
        return ""


def _number(value, *, integer=False):
    try:
        number = float(value)
        if isinstance(value, bool) or not math.isfinite(number) or number < 0:
            return ""
        if integer:
            return int(number) if number.is_integer() else ""
        return number if number <= 5 else ""
    except (ValueError, TypeError, OverflowError):
        return ""


def _normalize(items, limit):
    leads, seen = [], set()
    for item in items:
        name = _text(item.get("name") or item.get("title"), 200)
        if not name or item.get("permanentlyClosed") or item.get("temporarilyClosed"):
            continue
        lead = {"name": name, "phone": _text(item.get("phone") or item.get("phoneUnformatted"), 80),
                "website": _website(item.get("website")), "address": _text(item.get("address")),
                "rating": _number(item.get("rating", item.get("totalScore"))),
                "reviews": _number(item.get("reviews", item.get("reviewsCount")), integer=True)}
        identity = (lead["name"].casefold(), lead["address"].casefold(), re.sub(r"\W", "", lead["phone"]))
        if identity in seen:
            continue
        seen.add(identity)
        leads.append(lead)
        if len(leads) >= limit:
            break
    return leads


def search_leads(clean):
    clean = validate_search(clean)
    if clean["mode"] == "demo":
        items = [{"name": f"Example {clean['query']} {index:02}", "phone": "",
                  "website": f"https://business-{index:02}.example",
                  "address": f"{index} Fictional Lane, {clean['city']}",
                  "rating": 4 + (index % 6) / 10, "reviews": index * 7}
                 for index in range(1, clean["limit"] + 1)]
    else:
        items = _live_items(clean)
    return _normalize(items, clean["limit"])


def csv_bytes(leads):
    """Escape CSV cells so spreadsheet formulas stay literal text."""
    def cell(value):
        text = str(value if value is not None else "")
        return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")) else text

    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=FIELDS)
    writer.writeheader()
    for lead in leads[:MAX_RESULTS]:
        writer.writerow({field: cell(lead.get(field, "")) for field in FIELDS})
    return output.getvalue().encode("utf-8-sig")
