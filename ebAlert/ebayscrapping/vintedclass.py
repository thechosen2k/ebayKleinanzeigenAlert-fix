import re
from typing import List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit

import requests

from ebAlert.ebayscrapping.ebayclass import USER_AGENT

URL_BASE = "https://www.vinted.de"
API_URL = "https://api.vinted.de/svc-catalogue/items"

# The API silently ignores the web-URL spellings (catalog[], status_ids[], ...) and returns
# HTTP 200 with unfiltered results, so these have to be translated, not passed through.
ATTRIBUTE_PARAMS = {"catalog": "catalog", "catalog_ids": "catalog", "status_ids": "status"}
PASSTHROUGH_PARAMS = {"search_text", "price_from", "price_to"}
DROPPED_PARAMS = {"order", "page", "per_page", "time"}


def translate_url(web_url: str) -> Tuple[str, List[str]]:
    """Turn a vinted.de browser search URL into an API URL. Returns (api_url, ignored_param_names)."""
    parts = urlsplit(web_url)
    params = {"order": "newest_first", "per_page": "20"}
    attributes = {}
    ignored = []

    path_category = re.match(r"/catalog/(\d+)", parts.path)
    if path_category:
        attributes.setdefault("catalog", []).append(path_category.group(1))

    for key, value in parse_qsl(parts.query):
        name = key.removesuffix("[]")
        if name in PASSTHROUGH_PARAMS:
            params[name] = value
        elif name in ATTRIBUTE_PARAMS:
            attributes.setdefault(ATTRIBUTE_PARAMS[name], []).append(value)
        elif name not in DROPPED_PARAMS:
            ignored.append(name)

    for attribute, values in attributes.items():
        params[f"attribute_ids[{attribute}]"] = ",".join(values)
    return f"{API_URL}?{urlencode(params)}", ignored


def _format_amount(amount: str) -> str:
    return f"{float(amount):.2f}".replace(".", ",") + " €"


class VintedItem:
    def __init__(self, raw: dict):
        self.raw = raw

    @property
    def id(self) -> int:
        # ponytail: shares ebay_post.post_id with Kleinanzeigen (disjoint ranges today, ~3.5e9 vs ~1e10);
        # add a source column if the ranges ever collide.
        return int(self.raw["id"])

    @property
    def title(self) -> str:
        return self.raw.get("title") or "No Title"

    @property
    def price(self) -> str:
        # Item price first: parse_price() (price-drop detection) reads the first amount in the string.
        price = _format_amount(self.raw["price"]["amount"])
        total = self.raw.get("total_item_price")
        if total:
            price += f" ({_format_amount(total['amount'])} inkl. Käuferschutz)"
        return price

    @property
    def link(self) -> str:
        url = self.raw.get("url", "")
        return URL_BASE + url if url.startswith("/") else url

    @property
    def city(self) -> str:
        # Reuses the "location" slot of the shared Telegram message format.
        # Condition text (second_line) is left out on purpose: the API returns it in French.
        brand = (self.raw.get("item_box") or {}).get("first_line")
        return " · ".join(part for part in ("Vinted", brand) if part)

    def __repr__(self):
        return f"{self.title}; {self.city}"


class VintedItemFactory:
    source = "vinted"

    def __init__(self, link, session: requests.Session = None):
        self.link = link
        self.session = session or requests.Session()
        self.api_url, self.ignored_params = translate_url(link)
        self.total_entries = None
        raw_items = self.get_items()
        self.page_fetched = raw_items is not None
        self.item_list = [VintedItem(raw) for raw in raw_items or []]
        self.raw_item_count = len(self.item_list)

    def _get(self, url: str) -> requests.Response:
        return self.session.get(url, headers={"user-agent": USER_AGENT}, timeout=15)

    def _has_cookie(self) -> bool:
        return any(cookie.name == "access_token_web" for cookie in self.session.cookies)

    def get_items(self) -> Optional[list]:
        try:
            if not self._has_cookie():
                self._get(URL_BASE + "/")
            response = self._get(self.api_url)
            if response.status_code in (401, 403):
                self._get(URL_BASE + "/")
                response = self._get(self.api_url)
        except requests.RequestException as exc:
            print(f"<< webpage fetching error for url: {self.link} ({exc})")
            return None
        if response.status_code != 200:
            print(f"<< webpage fetching error for url: {self.link} (status {response.status_code})")
            return None
        try:
            data = response.json()
        except ValueError:
            print(f"<< webpage fetching error for url: {self.link} (no JSON)")
            return None
        self.total_entries = (data.get("pagination") or {}).get("total_entries")
        return data.get("items", [])
