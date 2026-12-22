"""Live cross-border FX rate service (CNY / RUB / USD) with 1-hour in-memory cache.

Primary source: Central Bank of Russia (CBR) daily JSON feed.
Secondary source: open.er-api.com free exchange rate feed.
Offline fallback: static reference rates so procurement flows never break.
"""
from __future__ import annotations

import json
import time
import urllib.request
from datetime import datetime, timezone
from typing import Any

_CACHE_TTL_SECONDS = 3600
_cache_payload: dict[str, Any] | None = None
_cache_expires_at: float = 0.0

_FALLBACK_RATES: dict[str, Any] = {
    "base": "CNY",
    "cny_to_rub": 13.20,
    "usd_to_cny": 7.20,
    "usd_to_rub": 95.04,
    "source": "FALLBACK",
    "is_live": False,
}

_HTTP_HEADERS = {
    "User-Agent": "SinoRusTradeLite/1.0 (+https://sinorus-tradelite)",
    "Accept": "application/json",
}


def _fetch_json(url: str, timeout: float = 4.0) -> dict[str, Any]:
    req = urllib.request.Request(url, headers=_HTTP_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw)


def _fetch_from_cbr() -> dict[str, Any] | None:
    try:
        data = _fetch_json("https://www.cbr-xml-daily.ru/daily_json.js", timeout=4.0)
        valute = data.get("Valute") or {}
        cny = valute.get("CNY") or {}
        usd = valute.get("USD") or {}
        cny_nom = float(cny.get("Nominal") or 1.0)
        usd_nom = float(usd.get("Nominal") or 1.0)
        cny_to_rub = float(cny["Value"]) / cny_nom
        usd_to_rub = float(usd["Value"]) / usd_nom
        if cny_to_rub <= 0 or usd_to_rub <= 0:
            return None
        return {
            "base": "CNY",
            "cny_to_rub": round(cny_to_rub, 4),
            "usd_to_cny": round(usd_to_rub / cny_to_rub, 4),
            "usd_to_rub": round(usd_to_rub, 4),
            "source": "CBR",
            "is_live": True,
            "updated_at": data.get("Date") or datetime.now(timezone.utc).isoformat(),
        }
    except Exception:
        return None


def _fetch_from_er_api() -> dict[str, Any] | None:
    try:
        data = _fetch_json("https://open.er-api.com/v6/latest/CNY", timeout=4.0)
        rates = data.get("rates") or {}
        cny_to_rub = float(rates["RUB"])
        cny_to_usd = float(rates["USD"])
        if cny_to_rub <= 0 or cny_to_usd <= 0:
            return None
        usd_to_cny = 1.0 / cny_to_usd
        usd_to_rub = cny_to_rub / cny_to_usd
        return {
            "base": "CNY",
            "cny_to_rub": round(cny_to_rub, 4),
            "usd_to_cny": round(usd_to_cny, 4),
            "usd_to_rub": round(usd_to_rub, 4),
            "source": "ER-API",
            "is_live": True,
            "updated_at": data.get("time_last_update_utc") or datetime.now(timezone.utc).isoformat(),
        }
    except Exception:
        return None


def get_live_fx_rates(force_refresh: bool = False) -> dict[str, Any]:
    global _cache_payload, _cache_expires_at
    now = time.time()
    if not force_refresh and _cache_payload is not None and now < _cache_expires_at:
        return _cache_payload

    payload = _fetch_from_cbr() or _fetch_from_er_api()
    if payload is not None:
        _cache_payload = payload
        _cache_expires_at = now + _CACHE_TTL_SECONDS
        return payload

    if _cache_payload is not None:
        return _cache_payload

    fallback = dict(_FALLBACK_RATES)
    fallback["updated_at"] = datetime.now(timezone.utc).isoformat()
    return fallback
