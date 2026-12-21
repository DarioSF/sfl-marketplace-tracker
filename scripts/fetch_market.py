#!/usr/bin/env python3
"""
Sunflower Land Marketplace Data Collector.

Fetches live marketplace snapshots from the official Sunflower Land Community API,
resolves item names/categories/images/buffs from public Sunflower Land assets,
maintains historical FLOWER/USD exchange rates, preserves long-term history
(hourly for last 30 days, compacted to daily up to 365 days), and computes
statistical Buy/Sell/Neutral Radar signals per item.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

API_BASE = "https://api.sunflower-land.com"
ACTIVITY_URL = f"{API_BASE}/community/data"
GH_RAW_BASE = "https://raw.githubusercontent.com/sunflower-land/sunflower-land/main"
COINGECKO_FLOWER_CHART_URL = (
    "https://api.coingecko.com/api/v3/coins/flower-2/market_chart?vs_currency=usd&days=365"
)
GECKOTERMINAL_FLOWER_OHLCV_URL = (
    "https://api.geckoterminal.com/api/v2/networks/base/pools/"
    "0xafe30319a948f322585fafc1cab1671a47eb3786/ohlcv/day?aggregate=1&limit=1000"
)
SFL_WORLD_EXCHANGE_URL = "https://sfl.world/api/v1.1/exchange"

CATALOG_SOURCES = {
    "known_ids": f"{GH_RAW_BASE}/src/features/game/types/index.ts",
    "rarecrows": f"{GH_RAW_BASE}/src/features/game/types/rarecrows.ts",
    "bumpkin": f"{GH_RAW_BASE}/src/features/game/types/bumpkin.ts",
    "trade_limits": f"{GH_RAW_BASE}/src/features/game/actions/tradeLimits.ts",
}

ROOT_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DATA_DIR = ROOT_DIR / "public" / "data"
HISTORY_DIR = PUBLIC_DATA_DIR / "history"
MARKET_JSON_PATH = PUBLIC_DATA_DIR / "market.json"
BASELINE_JSON_PATH = PUBLIC_DATA_DIR / "daily_baseline.json"
BUFFS_JSON_PATH = PUBLIC_DATA_DIR / "buffs.json"
FLOWER_USD_HISTORY_PATH = PUBLIC_DATA_DIR / "flower_usd_history.json"
CATALOG_CACHE_PATH = ROOT_DIR / "scripts" / "catalog_cache.json"

RETENTION_DAYS = 365
HOURLY_DETAIL_DAYS = 30
MIN_REQUEST_INTERVAL_SEC = 6.2
HEARTBEAT_INTERVAL_SEC = 6 * 3600


def clean_num(val: Any) -> float | None:
    """Round floats cleanly without losing precision on tiny crop/resource prices."""
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    if num == 0:
        return 0.0
    abs_n = abs(num)
    if abs_n >= 100:
        return round(num, 4)
    if abs_n >= 1:
        return round(num, 6)
    if abs_n >= 0.0001:
        return round(num, 8)
    return float(f"{num:.6g}")


def safe_slug(text: str) -> str:
    """Return a clean filesystem- and URL-safe ASCII slug."""
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip().lower()).strip("-")
    return s or "item"


class SflApiClient:
    """Rate-limit aware client for the Sunflower Land Community API."""

    def __init__(self, api_key: str, min_interval: float = MIN_REQUEST_INTERVAL_SEC) -> None:
        self._session = requests.Session()
        self._session.headers.update(
            {
                "x-api-key": api_key,
                "Accept": "application/json",
                "User-Agent": "sfl-marketplace-tracker/1.0",
            }
        )
        self._last_request_ts = 0.0
        self._interval = min_interval

    def get_marketplace_activity(self, date_str: str | None = None) -> dict[str, Any]:
        params: dict[str, str] = {"type": "marketplaceActivity"}
        if date_str:
            params["date"] = date_str

        backoff = 11.0
        for attempt in range(1, 6):
            elapsed = time.monotonic() - self._last_request_ts
            if self._last_request_ts > 0 and elapsed < self._interval:
                time.sleep(self._interval - elapsed)

            self._last_request_ts = time.monotonic()
            try:
                resp = self._session.get(ACTIVITY_URL, params=params, timeout=30)
            except requests.RequestException as exc:
                if attempt == 5:
                    raise RuntimeError(f"Network error fetching marketplaceActivity: {exc}") from exc
                print(f"[warn] Network error (attempt {attempt}/5), retrying in {backoff:.0f}s...", flush=True)
                time.sleep(backoff)
                backoff = min(backoff * 2, 60.0)
                continue

            if resp.status_code == 200:
                payload = resp.json()
                return payload.get("data", payload)

            if resp.status_code == 429:
                # Adaptively pace subsequent requests so we don't keep triggering 429s
                self._interval = max(self._interval, 10.6)
                retry_after = resp.headers.get("Retry-After")
                wait_sec = float(retry_after) if retry_after and retry_after.isdigit() else backoff
                print(f"[rate-limit] HTTP 429 (attempt {attempt}/5), backing off {wait_sec:.0f}s...", flush=True)
                time.sleep(wait_sec)
                backoff = min(backoff * 2, 90.0)
                continue

            if resp.status_code == 404 and date_str:
                return {}

            if resp.status_code >= 500:
                if attempt == 5:
                    raise RuntimeError(f"API server error HTTP {resp.status_code}")
                print(f"[warn] HTTP {resp.status_code} (attempt {attempt}/5), retrying in {backoff:.0f}s...", flush=True)
                time.sleep(backoff)
                backoff = min(backoff * 2, 60.0)
                continue

            raise RuntimeError(f"Unexpected API response HTTP {resp.status_code}: {resp.text[:200]}")

        raise RuntimeError("Exceeded max retries for marketplaceActivity")


def load_flower_usd_history() -> dict[str, float]:
    """Load cached daily FLOWER/USD rates `{ 'YYYY-MM-DD': price }`."""
    if not FLOWER_USD_HISTORY_PATH.exists():
        return {}
    try:
        raw = json.loads(FLOWER_USD_HISTORY_PATH.read_text(encoding="utf-8"))
        rates = raw.get("daily", raw) if isinstance(raw, dict) else {}
        return {
            str(k): float(v)
            for k, v in rates.items()
            if re.match(r"^\d{4}-\d{2}-\d{2}$", str(k)) and isinstance(v, (int, float)) and v > 0
        }
    except Exception:
        return {}


def save_flower_usd_history(daily: dict[str, float], source: str) -> None:
    payload = {
        "updatedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": source,
        "count": len(daily),
        "daily": dict(sorted(daily.items())),
    }
    write_json_if_changed(FLOWER_USD_HISTORY_PATH, payload)


def refresh_flower_usd_history(
    live_flower_usd: float | None = None,
    today_str: str | None = None,
    fetch_external: bool = True,
) -> dict[str, float]:
    """Refresh daily historical FLOWER/USD curve via CoinGecko, GeckoTerminal, and live API."""
    daily = load_flower_usd_history()
    sources_used: list[str] = []

    if fetch_external:
        session = requests.Session()
        session.headers.update({"User-Agent": "sfl-marketplace-tracker/1.0", "Accept": "application/json"})

        # 1. CoinGecko flower-2 (up to 365 daily historical points)
        try:
            r = session.get(COINGECKO_FLOWER_CHART_URL, timeout=20)
            if r.status_code == 200:
                pts = r.json().get("prices", [])
                added = 0
                for ts_ms, price in pts:
                    if isinstance(price, (int, float)) and price > 0:
                        d_str = dt.datetime.fromtimestamp(ts_ms / 1000.0, dt.timezone.utc).strftime("%Y-%m-%d")
                        daily[d_str] = clean_num(price) or float(price)
                        added += 1
                if added > 0:
                    sources_used.append("coingecko:flower-2")
        except Exception as exc:
            print(f"[warn] CoinGecko FLOWER/USD refresh skipped: {exc}", flush=True)

        # 2. GeckoTerminal Base FLOWER/USDC pool candles (fills any gaps)
        try:
            r = session.get(GECKOTERMINAL_FLOWER_OHLCV_URL, timeout=20)
            if r.status_code == 200:
                candles = r.json().get("data", {}).get("attributes", {}).get("ohlcv_list", [])
                added = 0
                for candle in candles:
                    if len(candle) >= 5 and isinstance(candle[4], (int, float)) and candle[4] > 0:
                        d_str = dt.datetime.fromtimestamp(candle[0], dt.timezone.utc).strftime("%Y-%m-%d")
                        if d_str not in daily:
                            daily[d_str] = clean_num(candle[4]) or float(candle[4])
                            added += 1
                if added > 0 or not sources_used:
                    sources_used.append("geckoterminal:base-flower-usdc")
        except Exception as exc:
            print(f"[warn] GeckoTerminal FLOWER/USD refresh skipped: {exc}", flush=True)

        # 3. Fallback current rate from sfl.world if live_flower_usd missing
        if live_flower_usd is None:
            try:
                r = session.get(SFL_WORLD_EXCHANGE_URL, timeout=15)
                if r.status_code == 200:
                    sfl_usd = r.json().get("sfl", {}).get("usd")
                    if isinstance(sfl_usd, (int, float)) and sfl_usd > 0:
                        live_flower_usd = clean_num(sfl_usd)
                        sources_used.append("sfl.world")
            except Exception:
                pass

    if live_flower_usd is not None and live_flower_usd > 0:
        d_key = today_str or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
        daily[d_key] = clean_num(live_flower_usd) or live_flower_usd
        sources_used.append("sfl-api-live")

    if daily:
        save_flower_usd_history(daily, ", ".join(sources_used) if sources_used else "cache")
    return daily


def lookup_flower_usd_for_ts(
    ts_unix: int,
    daily_rates: dict[str, float],
    fallback_rate: float | None,
) -> float | None:
    """Resolve the historical FLOWER/USD rate for a unix timestamp's UTC date (or nearest date)."""
    if not daily_rates:
        return fallback_rate
    target_date = dt.datetime.fromtimestamp(ts_unix, dt.timezone.utc).date()
    d_str = target_date.isoformat()
    if d_str in daily_rates:
        return daily_rates[d_str]
    # Search nearest date within +/- 7 days
    for delta in range(1, 8):
        prev_s = (target_date - dt.timedelta(days=delta)).isoformat()
        if prev_s in daily_rates:
            return daily_rates[prev_s]
        next_s = (target_date + dt.timedelta(days=delta)).isoformat()
        if next_s in daily_rates:
            return daily_rates[next_s]
    # Fallback to earliest or latest known rate
    sorted_dates = sorted(daily_rates.keys())
    if d_str < sorted_dates[0]:
        return daily_rates[sorted_dates[0]]
    if d_str > sorted_dates[-1]:
        return daily_rates[sorted_dates[-1]]
    return fallback_rate


def parse_ts_id_map(text: str, block_name: str) -> dict[str, str]:
    """Parse TypeScript `{ "Name": 123, ... }` maps into `{ "123": "Name" }`."""
    match = re.search(rf"export const {block_name}[^=]*=\s*\{{([\s\S]*?)\n\}};", text)
    if not match:
        return {}
    body = match.group(1)
    result: dict[str, str] = {}
    for raw_line in body.splitlines():
        line = re.sub(r"//.*$", "", raw_line).strip()
        if not line or line.startswith("..."):
            continue
        m = (
            re.match(r'^"([^"]+)"\s*:\s*(\d+)\s*,?$', line)
            or re.match(r"^'([^']+)'\s*:\s*(\d+)\s*,?$", line)
            or re.match(r"^([A-Za-z0-9_]+)\s*:\s*(\d+)\s*,?$", line)
        )
        if m:
            result[m.group(2)] = m.group(1)
    return result


def parse_trade_limit_names(text: str) -> list[str]:
    """Extract tradeable resource names from TRADE_LIMITS in tradeLimits.ts."""
    match = re.search(r"export const TRADE_LIMITS[^=]*=\s*\{([\s\S]*?)\n\};", text)
    if not match:
        return []
    names: list[str] = []
    for raw_line in match.group(1).splitlines():
        line = re.sub(r"//.*$", "", raw_line).strip()
        m = (
            re.match(r'^"([^"]+)"\s*:\s*\d', line)
            or re.match(r"^'([^']+)'\s*:\s*\d", line)
            or re.match(r"^([A-Za-z0-9_]+)\s*:\s*\d", line)
        )
        if m:
            names.append(m.group(1).strip())
    return sorted(set(names))


def load_catalog(refresh: bool = True) -> dict[str, Any]:
    """Load official item name & resource mappings, with local JSON cache fallback."""
    cached: dict[str, Any] = {}
    if CATALOG_CACHE_PATH.exists():
        try:
            cached = json.loads(CATALOG_CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:
            cached = {}

    if not refresh and cached:
        return cached

    try:
        session = requests.Session()
        session.headers.update({"User-Agent": "sfl-marketplace-tracker/1.0"})
        known_ts = session.get(CATALOG_SOURCES["known_ids"], timeout=20).text
        rarecrows_ts = session.get(CATALOG_SOURCES["rarecrows"], timeout=20).text
        bumpkin_ts = session.get(CATALOG_SOURCES["bumpkin"], timeout=20).text
        trade_ts = session.get(CATALOG_SOURCES["trade_limits"], timeout=20).text

        collectibles = parse_ts_id_map(known_ts, "KNOWN_IDS")
        collectibles.update(parse_ts_id_map(rarecrows_ts, "RARECROW_IDS"))
        wearables = parse_ts_id_map(bumpkin_ts, "ITEM_IDS")
        resources = parse_trade_limit_names(trade_ts)

        if len(collectibles) > 500 and len(wearables) > 200:
            catalog = {
                "collectibles": collectibles,
                "wearables": wearables,
                "resources": resources,
            }
            serialized = json.dumps(catalog, ensure_ascii=False, indent=2, sort_keys=True)
            if not CATALOG_CACHE_PATH.exists() or CATALOG_CACHE_PATH.read_text(encoding="utf-8") != serialized:
                CATALOG_CACHE_PATH.write_text(serialized, encoding="utf-8")
            print(
                f"[catalog] Loaded {len(collectibles)} collectibles/resources, "
                f"{len(wearables)} wearables, {len(resources)} resource names",
                flush=True,
            )
            return catalog
    except Exception as exc:
        print(f"[warn] Could not refresh catalog from GitHub ({exc}); using cache.", flush=True)

    if cached:
        return cached
    return {"collectibles": {}, "wearables": {}, "resources": []}


def load_buffs_catalog() -> dict[str, Any]:
    if not BUFFS_JSON_PATH.exists():
        return {"byKey": {}, "byName": {}}
    try:
        return json.loads(BUFFS_JSON_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"byKey": {}, "byName": {}}


def resolve_item_metadata(raw_key: str, catalog: dict[str, Any]) -> dict[str, str]:
    """Map an API key like `collectibles-601` to category, name, file id, and official image URLs."""
    col_map: dict[str, str] = catalog.get("collectibles", {})
    wear_map: dict[str, str] = catalog.get("wearables", {})
    resource_set: set[str] = set(catalog.get("resources", []))

    collection, _, rest = raw_key.partition("-")

    if collection == "collectibles":
        name = col_map.get(rest) or f"Collectible #{rest}"
        category = "resources" if name in resource_set else "collectibles"
        return {
            "id": rest,
            "collection": "collectibles",
            "category": category,
            "file_id": safe_slug(rest),
            "name": name,
            "image": f"https://sunflower-land.com/play/erc1155/images/{rest}.webp",
            "fallbackImage": f"https://sunflower-land.com/play/erc1155/images/{rest}.png",
        }

    if collection == "wearables":
        name = wear_map.get(rest) or f"Wearable #{rest}"
        return {
            "id": rest,
            "collection": "wearables",
            "category": "wearables",
            "file_id": safe_slug(rest),
            "name": name,
            "image": f"https://sunflower-land.com/play/wearables/images/{rest}.png",
            "fallbackImage": f"https://sunflower-land.com/play/wearables/images/{rest}.webp",
        }

    if collection == "buds":
        return {
            "id": rest,
            "collection": "buds",
            "category": "buds",
            "file_id": safe_slug(rest),
            "name": f"Bud #{rest}",
            "image": f"https://buds.sunflower-land.com/images/{rest}.webp",
            "fallbackImage": "",
        }

    if collection == "pets":
        return {
            "id": rest,
            "collection": "pets",
            "category": "pets",
            "file_id": safe_slug(rest),
            "name": f"Pet #{rest}",
            "image": f"https://pets.sunflower-land.com/opensea/{rest}.webp",
            "fallbackImage": "",
        }

    if collection == "economies":
        if "-" in rest:
            econ_slug, item_id = rest.rsplit("-", 1)
            pretty_econ = " ".join(w.capitalize() for w in re.split(r"[-_\s]+", econ_slug) if w)
            name = f"{pretty_econ} #{item_id}"
        else:
            name = rest
        return {
            "id": rest,
            "collection": "economies",
            "category": "economies",
            "file_id": safe_slug(rest),
            "name": name,
            "image": "",
            "fallbackImage": "",
        }

    return {
        "id": rest or raw_key,
        "collection": collection or "other",
        "category": "other",
        "file_id": safe_slug(raw_key),
        "name": raw_key,
        "image": "",
        "fallbackImage": "",
    }


def extract_primary_price(item_stats: dict[str, Any]) -> tuple[float | None, str | None]:
    """Choose the primary representative price for an item: floor > latestSale > bestOffer."""
    floor = clean_num(item_stats.get("floor"))
    if floor is not None and floor > 0:
        return floor, "floor"
    latest = clean_num(item_stats.get("latestSale"))
    if latest is not None and latest > 0:
        return latest, "lastSale"
    offer = clean_num(item_stats.get("bestOffer"))
    if offer is not None and offer > 0:
        return offer, "offer"
    return None, None


def load_history(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
    except Exception:
        pass
    return []


def write_json_if_changed(path: Path, payload: Any) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if path.exists():
        try:
            if path.read_text(encoding="utf-8") == serialized:
                return False
        except Exception:
            pass
    path.write_text(serialized, encoding="utf-8")
    return True


def compact_history_long_term(
    points: list[dict[str, Any]],
    now_unix: int,
) -> list[dict[str, Any]]:
    """
    Long-term compaction policy:
      - Retain up to RETENTION_DAYS (365 days).
      - Keep full hourly/sub-daily points within the last HOURLY_DETAIL_DAYS (30 days).
      - Compact points older than 30 days to 1 point per UTC day (latest point of each day).
    """
    cutoff_365 = now_unix - (RETENTION_DAYS * 86400)
    cutoff_30 = now_unix - (HOURLY_DETAIL_DAYS * 86400)

    older_by_day: dict[str, dict[str, Any]] = {}
    recent: dict[int, dict[str, Any]] = {}

    for pt in sorted(points, key=lambda x: x["t"]):
        t = int(pt["t"])
        if t < cutoff_365:
            continue
        if t < cutoff_30:
            day_key = dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")
            # Keep the latest point recorded on that UTC day
            if day_key not in older_by_day or t >= older_by_day[day_key]["t"]:
                older_by_day[day_key] = pt
        else:
            recent[t] = pt

    combined = list(older_by_day.values()) + list(recent.values())
    combined.sort(key=lambda x: x["t"])
    return combined


def merge_history_points(
    existing: list[dict[str, Any]],
    new_points: list[dict[str, Any]],
    now_unix: int,
    compact_live: bool = True,
) -> list[dict[str, Any]]:
    """Merge, deduplicate, apply long-term compaction (30d hourly + 365d daily), and avoid flat spam."""
    cutoff_unix = now_unix - (RETENTION_DAYS * 86400)
    by_ts: dict[int, dict[str, Any]] = {}
    for pt in existing:
        t = pt.get("t")
        p = pt.get("p")
        if isinstance(t, (int, float)) and isinstance(p, (int, float)) and t >= cutoff_unix and p > 0:
            entry: dict[str, Any] = {"t": int(t), "p": clean_num(p)}
            if pt.get("u") is not None:
                entry["u"] = clean_num(pt["u"])
            by_ts[int(t)] = entry

    sorted_existing = sorted(by_ts.values(), key=lambda x: x["t"])

    for pt in sorted(new_points, key=lambda x: x["t"]):
        t = int(pt["t"])
        p = clean_num(pt["p"])
        if p is None or p <= 0 or t < cutoff_unix:
            continue
        entry = {"t": t, "p": p}
        if pt.get("u") is not None:
            entry["u"] = clean_num(pt["u"])

        if t in by_ts:
            # Never overwrite an already-recorded historical timestamp
            continue

        if compact_live and sorted_existing and t > sorted_existing[-1]["t"]:
            last = sorted_existing[-1]
            same_day = (
                dt.datetime.fromtimestamp(t, dt.timezone.utc).date()
                == dt.datetime.fromtimestamp(last["t"], dt.timezone.utc).date()
            )
            if last["p"] == p and same_day and (t - last["t"]) < HEARTBEAT_INTERVAL_SEC:
                continue

        by_ts[t] = entry
        sorted_existing = sorted(by_ts.values(), key=lambda x: x["t"])

    return compact_history_long_term(list(by_ts.values()), now_unix)


def compute_change_24h(
    current_price: float | None,
    now_unix: int,
    history: list[dict[str, Any]],
    baseline_price: float | None,
) -> float | None:
    """Compute 24h percentage change using history (~24h ago) or yesterday's baseline."""
    if current_price is None or current_price <= 0:
        return None

    target_ts = now_unix - 86400
    ref_price: float | None = None

    if history:
        candidates = [
            pt for pt in history
            if (now_unix - 48 * 3600) <= pt["t"] <= (now_unix - 12 * 3600)
        ]
        if candidates:
            closest = min(candidates, key=lambda pt: abs(pt["t"] - target_ts))
            ref_price = closest.get("p")

    if (ref_price is None or ref_price <= 0) and baseline_price is not None and baseline_price > 0:
        ref_price = baseline_price

    if ref_price is None or ref_price <= 0:
        return None

    pct = ((current_price - ref_price) / ref_price) * 100.0
    if not math.isfinite(pct):
        return None
    return round(pct, 2)


def compute_market_signal(
    current_price: float | None,
    floor: float | None,
    category: str,
    listing_count: int,
    offer_count: int,
    trades: int,
    volume: float,
    volume24h: float,
    now_unix: int,
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute SMA7, SMA30, % vs SMA30, percentile, Z-score, confidence, and Buy/Sell/Neutral signal."""
    empty_signal = {
        "signal": "neutral",
        "score": 0.0,
        "confidence": "low",
        "daysOfHistory": 0,
        "sma7": None,
        "sma30": None,
        "vsSma30Pct": None,
        "percentile": None,
        "zScore": None,
        "periodMin": None,
        "periodMax": None,
        "reason": "Sin suficiente histórico",
    }

    if current_price is None or current_price <= 0 or not history:
        return empty_signal

    # Group history into daily closes (latest point per UTC day)
    daily_map: dict[str, tuple[int, float]] = {}
    for pt in history:
        t = int(pt["t"])
        p = float(pt["p"])
        if p <= 0:
            continue
        day_k = dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")
        if day_k not in daily_map or t >= daily_map[day_k][0]:
            daily_map[day_k] = (t, p)

    daily_series = [v for _, v in sorted(daily_map.items())]
    days_count = len(daily_series)
    if days_count == 0:
        return empty_signal

    # Windows
    cutoff_7d = now_unix - 7 * 86400
    cutoff_30d = now_unix - 30 * 86400
    cutoff_90d = now_unix - 90 * 86400

    prices_7d = [p for t, p in daily_series if t >= cutoff_7d] or [p for _, p in daily_series[-7:]]
    prices_30d = [p for t, p in daily_series if t >= cutoff_30d] or [p for _, p in daily_series[-30:]]
    prices_eval = [p for t, p in daily_series if t >= cutoff_90d] or [p for _, p in daily_series]

    sma7 = clean_num(statistics.fmean(prices_7d)) if prices_7d else None
    sma30 = clean_num(statistics.fmean(prices_30d)) if prices_30d else None

    vs_sma30 = None
    if sma30 is not None and sma30 > 0:
        vs_sma30 = round(((current_price - sma30) / sma30) * 100.0, 2)

    p_min = clean_num(min(prices_eval))
    p_max = clean_num(max(prices_eval))
    if p_min is not None and p_max is not None and p_max > p_min:
        raw_pct = ((current_price - p_min) / (p_max - p_min)) * 100.0
        percentile = round(max(0.0, min(100.0, raw_pct)), 1)
    else:
        percentile = 50.0

    z_score = 0.0
    if len(prices_eval) >= 4:
        mean_eval = statistics.fmean(prices_eval)
        stdev = statistics.pstdev(prices_eval)
        if stdev > 1e-12:
            z_score = round((current_price - mean_eval) / stdev, 2)

    if days_count >= 25:
        confidence = "high"
    elif days_count >= 10:
        confidence = "medium"
    else:
        confidence = "low"

    # Liquidity & statistical quality gate
    if category == "resources":
        has_liquidity = days_count >= 7 and (trades >= 20 or volume24h > 0 or listing_count >= 3)
    else:
        has_liquidity = (
            days_count >= 7
            and (listing_count >= 1 or offer_count >= 1)
            and (trades >= 3 or volume >= 5 or volume24h > 0)
        )

    signal = "neutral"
    score = 0.0
    has_range = p_min is not None and p_max is not None and p_max > p_min * 1.02

    if has_liquidity and has_range and vs_sma30 is not None:
        is_buy = (
            floor is not None
            and floor > 0
            and listing_count >= 1
            and (
                (percentile <= 20.0 and vs_sma30 <= -12.0)
                or (z_score <= -1.2 and vs_sma30 <= -8.0)
            )
        )
        is_sell = (
            (percentile >= 80.0 and vs_sma30 >= 15.0)
            or (z_score >= 1.5 and vs_sma30 >= 10.0)
        )
        if is_buy:
            signal = "buy"
            score = round(
                min(99.0, max(1.0, abs(vs_sma30) * 1.1 + (25.0 - percentile) * 0.7 + abs(min(0.0, z_score)) * 10.0)),
                1,
            )
        elif is_sell:
            signal = "sell"
            score = round(
                min(99.0, max(1.0, vs_sma30 * 0.9 + (percentile - 75.0) * 0.7 + max(0.0, z_score) * 10.0)),
                1,
            )

    if vs_sma30 is not None:
        sign = "+" if vs_sma30 > 0 else ""
        reason = f"{sign}{vs_sma30:.1f}% vs media 30d · Percentil {percentile:.0f}%"
    else:
        reason = f"Percentil {percentile:.0f}% ({days_count}d)"

    return {
        "signal": signal,
        "score": score,
        "confidence": confidence,
        "daysOfHistory": days_count,
        "sma7": sma7,
        "sma30": sma30,
        "vsSma30Pct": vs_sma30,
        "percentile": percentile,
        "zScore": z_score,
        "periodMin": p_min,
        "periodMax": p_max,
        "reason": reason,
    }


def build_compact_baseline(date_str: str, report: dict[str, Any]) -> dict[str, Any]:
    compact_items: dict[str, dict[str, Any]] = {}
    for k, v in (report.get("items") or {}).items():
        price, _ = extract_primary_price(v)
        compact_items[k] = {
            "v": clean_num(v.get("volume")) or 0.0,
            "tr": int(v.get("trades") or 0),
            "p": price,
        }
    return {
        "date": date_str,
        "totals": {
            "volume": clean_num((report.get("totals") or {}).get("volume")) or 0.0,
            "trades": int((report.get("totals") or {}).get("trades") or 0),
        },
        "items": compact_items,
    }


def load_or_fetch_baseline(
    client: SflApiClient,
    yesterday_str: str,
    historical_reports: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Return yesterday's report summary for exact 24h volume/trades/price diff."""
    if yesterday_str in historical_reports:
        rep = historical_reports[yesterday_str]
        baseline = build_compact_baseline(yesterday_str, rep)
        write_json_if_changed(BASELINE_JSON_PATH, baseline)
        return baseline

    if BASELINE_JSON_PATH.exists():
        try:
            existing = json.loads(BASELINE_JSON_PATH.read_text(encoding="utf-8"))
            if existing.get("date") == yesterday_str and isinstance(existing.get("items"), dict):
                print(f"[baseline] Using cached daily baseline for {yesterday_str}", flush=True)
                return existing
        except Exception:
            pass

    print(f"[baseline] Fetching yesterday's report ({yesterday_str}) for 24h metrics...", flush=True)
    data = client.get_marketplace_activity(date_str=yesterday_str)
    reports = data.get("reports", {}) if isinstance(data, dict) else {}
    rep = reports.get(yesterday_str)
    if not rep and reports:
        rep = next(iter(reports.values()))

    if rep:
        baseline = build_compact_baseline(yesterday_str, rep)
        write_json_if_changed(BASELINE_JSON_PATH, baseline)
        return baseline

    return {"date": yesterday_str, "totals": {}, "items": {}}


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch Sunflower Land marketplace prices, history & signals.")
    parser.add_argument(
        "--backfill-days",
        type=int,
        default=0,
        help="Optional number of past UTC days to backfill via ?date=YYYY-MM-DD (rate-limited).",
    )
    parser.add_argument(
        "--no-catalog-refresh",
        action="store_true",
        help="Skip fetching latest item names from GitHub and use local cache.",
    )
    parser.add_argument(
        "--no-fx-refresh",
        action="store_true",
        help="Skip refreshing external FLOWER/USD historical rates.",
    )
    args = parser.parse_args()

    load_dotenv(ROOT_DIR / ".env")
    api_key = os.environ.get("SFL_API_KEY", "").strip()
    if not api_key:
        print("[error] SFL_API_KEY is not set in environment or .env", file=sys.stderr)
        return 1

    catalog = load_catalog(refresh=not args.no_catalog_refresh)
    buffs_catalog = load_buffs_catalog()
    buffs_by_key: dict[str, Any] = buffs_catalog.get("byKey") or {}
    buffs_by_name: dict[str, Any] = buffs_catalog.get("byName") or {}

    client = SflApiClient(api_key)

    now_dt = dt.datetime.now(dt.timezone.utc)
    now_unix = int(now_dt.timestamp())

    print("[api] Fetching live marketplaceActivity report...", flush=True)
    live_data = client.get_marketplace_activity()
    flower_price_usd = clean_num(live_data.get("flowerPrice"))
    reports = live_data.get("reports") or {}
    if not reports:
        print("[error] API returned no marketplace reports.", file=sys.stderr)
        return 1

    report_date = sorted(reports.keys())[-1]
    live_report = reports[report_date]
    live_items: dict[str, dict[str, Any]] = live_report.get("items") or {}
    live_totals = live_report.get("totals") or {}

    flower_usd_daily = refresh_flower_usd_history(
        live_flower_usd=flower_price_usd,
        today_str=report_date,
        fetch_external=not args.no_fx_refresh,
    )
    if flower_price_usd is None and report_date in flower_usd_daily:
        flower_price_usd = flower_usd_daily[report_date]

    print(
        f"[api] Report {report_date}: {len(live_items)} items, "
        f"FLOWER=${flower_price_usd}, fx_days={len(flower_usd_daily)}, "
        f"total trades={live_totals.get('trades')}",
        flush=True,
    )

    historical_reports: dict[str, dict[str, Any]] = {}
    if args.backfill_days > 0:
        base_day = dt.date.fromisoformat(report_date)
        print(f"[backfill] Fetching {args.backfill_days} past daily snapshots...", flush=True)
        for offset in range(args.backfill_days, 0, -1):
            day_str = (base_day - dt.timedelta(days=offset)).isoformat()
            print(f"[backfill] Requesting {day_str} ({args.backfill_days - offset + 1}/{args.backfill_days})...", flush=True)
            past_data = client.get_marketplace_activity(date_str=day_str)
            past_reports = past_data.get("reports") or {}
            if day_str in past_reports:
                historical_reports[day_str] = past_reports[day_str]

    yesterday_str = (dt.date.fromisoformat(report_date) - dt.timedelta(days=1)).isoformat()
    baseline = load_or_fetch_baseline(client, yesterday_str, historical_reports)
    baseline_items: dict[str, dict[str, Any]] = baseline.get("items") or {}
    baseline_totals = baseline.get("totals") or {}

    backfill_points_by_key: dict[str, list[dict[str, Any]]] = {}
    for day_str, rep in sorted(historical_reports.items()):
        day_end_unix = int(dt.datetime.fromisoformat(f"{day_str}T23:59:59+00:00").timestamp())
        day_fx = lookup_flower_usd_for_ts(day_end_unix, flower_usd_daily, flower_price_usd)
        for k, v in (rep.get("items") or {}).items():
            p, _ = extract_primary_price(v)
            if p is not None and p > 0:
                pt: dict[str, Any] = {"t": day_end_unix, "p": p}
                if day_fx is not None:
                    pt["u"] = clean_num(p * day_fx)
                backfill_points_by_key.setdefault(k, []).append(pt)

    if not historical_reports and baseline_items:
        yday_end_unix = int(dt.datetime.fromisoformat(f"{yesterday_str}T23:59:59+00:00").timestamp())
        yday_fx = lookup_flower_usd_for_ts(yday_end_unix, flower_usd_daily, flower_price_usd)
        for k, bv in baseline_items.items():
            bp = clean_num(bv.get("p"))
            if bp is not None and bp > 0:
                pt = {"t": yday_end_unix, "p": bp}
                if yday_fx is not None:
                    pt["u"] = clean_num(bp * yday_fx)
                backfill_points_by_key.setdefault(k, []).append(pt)

    market_items: list[dict[str, Any]] = []
    category_counts: dict[str, int] = {}
    signal_counts = {"buy": 0, "sell": 0, "neutral": 0}
    buffed_count = 0
    total_active_listings = 0
    total_active_offers = 0
    history_files_written = 0

    for raw_key, stats in live_items.items():
        meta = resolve_item_metadata(raw_key, catalog)
        category = meta["category"]
        file_id = meta["file_id"]
        rel_history_path = f"data/history/{category}/{file_id}.json"
        abs_history_path = HISTORY_DIR / category / f"{file_id}.json"

        price, price_source = extract_primary_price(stats)
        floor = clean_num(stats.get("floor"))
        best_offer = clean_num(stats.get("bestOffer"))
        latest_sale = clean_num(stats.get("latestSale"))
        low = clean_num(stats.get("low"))
        high = clean_num(stats.get("high"))
        volume = clean_num(stats.get("volume")) or 0.0
        trades = int(stats.get("trades") or 0)
        quantity = clean_num(stats.get("quantity")) or 0.0
        listing_count = int(stats.get("listingCount") or 0)
        offer_count = int(stats.get("offerCount") or 0)

        total_active_listings += listing_count
        total_active_offers += offer_count
        category_counts[category] = category_counts.get(category, 0) + 1

        existing_hist = load_history(abs_history_path)
        new_pts = list(backfill_points_by_key.get(raw_key, []))
        if price is not None and price > 0:
            live_pt: dict[str, Any] = {"t": now_unix, "p": price}
            if flower_price_usd is not None:
                live_pt["u"] = clean_num(price * flower_price_usd)
            new_pts.append(live_pt)

        merged_hist = merge_history_points(
            existing_hist,
            new_pts,
            now_unix=now_unix,
            compact_live=(args.backfill_days == 0),
        )
        if merged_hist:
            if write_json_if_changed(abs_history_path, merged_hist):
                history_files_written += 1

        b_item = baseline_items.get(raw_key)
        if b_item:
            vol_24h = clean_num(max(0.0, volume - (b_item.get("v") or 0.0))) or 0.0
            trades_24h = max(0, trades - int(b_item.get("tr") or 0))
            baseline_price = clean_num(b_item.get("p"))
        else:
            vol_24h = 0.0
            trades_24h = 0
            baseline_price = None

        change_24h = compute_change_24h(price, now_unix, merged_hist, baseline_price)
        price_usd = (
            clean_num(price * flower_price_usd)
            if (price is not None and flower_price_usd is not None)
            else None
        )

        # Resolve buff info
        buff_entry = buffs_by_key.get(raw_key) or buffs_by_name.get(meta["name"])
        has_buff = bool(buff_entry and buff_entry.get("hasBuff"))
        if has_buff:
            buffed_count += 1

        # Compute statistical radar signal
        radar = compute_market_signal(
            current_price=price,
            floor=floor,
            category=category,
            listing_count=listing_count,
            offer_count=offer_count,
            trades=trades,
            volume=volume,
            volume24h=vol_24h,
            now_unix=now_unix,
            history=merged_hist,
        )
        signal_counts[radar["signal"]] = signal_counts.get(radar["signal"], 0) + 1

        market_items.append(
            {
                "key": raw_key,
                "id": meta["id"],
                "collection": meta["collection"],
                "category": category,
                "slug": f"{category}/{file_id}",
                "historyPath": rel_history_path,
                "name": meta["name"],
                "price": price,
                "priceSource": price_source,
                "priceUsd": price_usd,
                "floor": floor,
                "bestOffer": best_offer,
                "latestSale": latest_sale,
                "low": low,
                "high": high,
                "listingCount": listing_count,
                "offerCount": offer_count,
                "volume": volume,
                "trades": trades,
                "quantity": quantity,
                "volume24h": vol_24h,
                "trades24h": trades_24h,
                "change24h": change_24h,
                "pointsCount": len(merged_hist),
                "image": meta["image"],
                "fallbackImage": meta["fallbackImage"],
                "hasBuff": has_buff,
                "buffShort": buff_entry.get("shortLabel") if has_buff else None,
                "buffCategories": buff_entry.get("buffCategories", []) if has_buff else [],
                "radar": radar,
            }
        )

    market_items.sort(
        key=lambda x: (
            1 if x["price"] is not None else 0,
            x["volume24h"],
            x["volume"],
            x["listingCount"],
        ),
        reverse=True,
    )

    total_vol = clean_num(live_totals.get("volume")) or 0.0
    total_trades = int(live_totals.get("trades") or 0)
    base_vol = float(baseline_totals.get("volume") or 0.0)
    base_trades = int(baseline_totals.get("trades") or 0)
    vol_24h_total = clean_num(max(0.0, total_vol - base_vol)) if base_vol > 0 else 0.0
    trades_24h_total = max(0, total_trades - base_trades) if base_trades > 0 else 0

    market_snapshot = {
        "updatedAt": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updatedAtUnix": now_unix,
        "reportDate": report_date,
        "flowerPriceUsd": flower_price_usd,
        "totals": {
            "volume": total_vol,
            "trades": total_trades,
            "volume24h": vol_24h_total,
            "trades24h": trades_24h_total,
            "activeListings": total_active_listings,
            "activeOffers": total_active_offers,
            "itemCount": len(market_items),
            "buffedItemCount": buffed_count,
            "signals": signal_counts,
        },
        "categories": category_counts,
        "items": market_items,
    }

    PUBLIC_DATA_DIR.mkdir(parents=True, exist_ok=True)
    MARKET_JSON_PATH.write_text(
        json.dumps(market_snapshot, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    print(
        f"[done] Wrote {MARKET_JSON_PATH.relative_to(ROOT_DIR)} "
        f"({len(market_items)} items, {buffed_count} with buffs, "
        f"signals={signal_counts}, {history_files_written} history files updated).",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
