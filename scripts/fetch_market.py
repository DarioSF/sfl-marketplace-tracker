#!/usr/bin/env python3
"""
Sunflower Land Marketplace Data Collector.

Fetches live marketplace snapshots from the official Sunflower Land Community API,
resolves item names/categories/images from public Sunflower Land assets, computes
24h stats, and maintains compact per-item price history files (up to 90 days).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

API_BASE = "https://api.sunflower-land.com"
ACTIVITY_URL = f"{API_BASE}/community/data"
GH_RAW_BASE = "https://raw.githubusercontent.com/sunflower-land/sunflower-land/main"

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
CATALOG_CACHE_PATH = ROOT_DIR / "scripts" / "catalog_cache.json"

RETENTION_DAYS = 90
MIN_REQUEST_INTERVAL_SEC = 5.8  # Official throttle: ~1 req / 5s per endpoint
HEARTBEAT_INTERVAL_SEC = 6 * 3600  # Record heartbeat every 6h even if price unchanged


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

    def __init__(self, api_key: str) -> None:
        self._session = requests.Session()
        self._session.headers.update(
            {
                "x-api-key": api_key,
                "Accept": "application/json",
                "User-Agent": "sfl-marketplace-tracker/1.0",
            }
        )
        self._last_request_ts = 0.0

    def get_marketplace_activity(self, date_str: str | None = None) -> dict[str, Any]:
        params: dict[str, str] = {"type": "marketplaceActivity"}
        if date_str:
            params["date"] = date_str

        backoff = 10.0
        for attempt in range(1, 6):
            elapsed = time.monotonic() - self._last_request_ts
            if self._last_request_ts > 0 and elapsed < MIN_REQUEST_INTERVAL_SEC:
                time.sleep(MIN_REQUEST_INTERVAL_SEC - elapsed)

            self._last_request_ts = time.monotonic()
            try:
                resp = self._session.get(ACTIVITY_URL, params=params, timeout=30)
            except requests.RequestException as exc:
                if attempt == 5:
                    raise RuntimeError(f"Network error fetching marketplaceActivity: {exc}") from exc
                print(f"[warn] Network error (attempt {attempt}/5), retrying in {backoff:.0f}s...")
                time.sleep(backoff)
                backoff = min(backoff * 2, 60.0)
                continue

            if resp.status_code == 200:
                payload = resp.json()
                return payload.get("data", payload)

            if resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After")
                wait_sec = float(retry_after) if retry_after and retry_after.isdigit() else backoff
                print(f"[rate-limit] HTTP 429 (attempt {attempt}/5), backing off {wait_sec:.0f}s...")
                time.sleep(wait_sec)
                backoff = min(backoff * 2, 90.0)
                continue

            if resp.status_code == 404 and date_str:
                return {}

            if resp.status_code >= 500:
                if attempt == 5:
                    raise RuntimeError(f"API server error HTTP {resp.status_code}")
                print(f"[warn] HTTP {resp.status_code} (attempt {attempt}/5), retrying in {backoff:.0f}s...")
                time.sleep(backoff)
                backoff = min(backoff * 2, 60.0)
                continue

            raise RuntimeError(f"Unexpected API response HTTP {resp.status_code}: {resp.text[:200]}")

        raise RuntimeError("Exceeded max retries for marketplaceActivity")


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
                f"{len(wearables)} wearables, {len(resources)} resource names"
            )
            return catalog
    except Exception as exc:
        print(f"[warn] Could not refresh catalog from GitHub ({exc}); using cache.")

    if cached:
        return cached
    return {"collectibles": {}, "wearables": {}, "resources": []}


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
        # Format: economies-<slug>-<itemId>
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


def merge_history_points(
    existing: list[dict[str, Any]],
    new_points: list[dict[str, Any]],
    cutoff_unix: int,
    compact_live: bool = True,
) -> list[dict[str, Any]]:
    """Merge, deduplicate, prune (>90d), and optionally compact unchanged flat intervals."""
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

        # If this is a live append strictly newer than the last point, avoid flooding flat data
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

    return sorted(by_ts.values(), key=lambda x: x["t"])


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
        # Look for the point closest to 24h ago within [18h, 48h] ago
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
                print(f"[baseline] Using cached daily baseline for {yesterday_str}")
                return existing
        except Exception:
            pass

    print(f"[baseline] Fetching yesterday's report ({yesterday_str}) for 24h metrics...")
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch Sunflower Land marketplace prices & history.")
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
    args = parser.parse_args()

    load_dotenv(ROOT_DIR / ".env")
    api_key = os.environ.get("SFL_API_KEY", "").strip()
    if not api_key:
        print("[error] SFL_API_KEY is not set in environment or .env", file=sys.stderr)
        return 1

    catalog = load_catalog(refresh=not args.no_catalog_refresh)
    client = SflApiClient(api_key)

    now_dt = dt.datetime.now(dt.timezone.utc)
    now_unix = int(now_dt.timestamp())
    cutoff_unix = now_unix - (RETENTION_DAYS * 86400)

    print("[api] Fetching live marketplaceActivity report...")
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

    print(
        f"[api] Report {report_date}: {len(live_items)} items, "
        f"FLOWER=${flower_price_usd}, total trades={live_totals.get('trades')}"
    )

    # Optional backfill of past daily snapshots
    historical_reports: dict[str, dict[str, Any]] = {}
    if args.backfill_days > 0:
        base_day = dt.date.fromisoformat(report_date)
        print(f"[backfill] Fetching {args.backfill_days} past daily snapshots (1 req / ~6s)...")
        for offset in range(args.backfill_days, 0, -1):
            day = base_day - dt.timedelta(days=offset)
            day_str = day.isoformat()
            print(f"[backfill] Requesting {day_str} ({args.backfill_days - offset + 1}/{args.backfill_days})...")
            past_data = client.get_marketplace_activity(date_str=day_str)
            past_reports = past_data.get("reports") or {}
            if day_str in past_reports:
                historical_reports[day_str] = past_reports[day_str]

    yesterday_str = (dt.date.fromisoformat(report_date) - dt.timedelta(days=1)).isoformat()
    baseline = load_or_fetch_baseline(client, yesterday_str, historical_reports)
    baseline_items: dict[str, dict[str, Any]] = baseline.get("items") or {}
    baseline_totals = baseline.get("totals") or {}

    # Prepare backfilled points per raw_key (timestamped at 23:59:59 UTC of each past day)
    backfill_points_by_key: dict[str, list[dict[str, Any]]] = {}
    for day_str, rep in sorted(historical_reports.items()):
        day_end_unix = int(
            dt.datetime.fromisoformat(f"{day_str}T23:59:59+00:00").timestamp()
        )
        for k, v in (rep.get("items") or {}).items():
            p, _ = extract_primary_price(v)
            if p is not None and p > 0:
                pt: dict[str, Any] = {"t": day_end_unix, "p": p}
                if flower_price_usd is not None:
                    pt["u"] = clean_num(p * flower_price_usd)
                backfill_points_by_key.setdefault(k, []).append(pt)

    # Also ensure yesterday's baseline price is included as a point if no backfill ran
    if not historical_reports and baseline_items:
        yday_end_unix = int(
            dt.datetime.fromisoformat(f"{yesterday_str}T23:59:59+00:00").timestamp()
        )
        for k, bv in baseline_items.items():
            bp = clean_num(bv.get("p"))
            if bp is not None and bp > 0:
                pt = {"t": yday_end_unix, "p": bp}
                if flower_price_usd is not None:
                    pt["u"] = clean_num(bp * flower_price_usd)
                backfill_points_by_key.setdefault(k, []).append(pt)

    # Process every item and update per-item history JSON
    market_items: list[dict[str, Any]] = []
    category_counts: dict[str, int] = {}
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

        # Update per-item history series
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
            cutoff_unix=cutoff_unix,
            compact_live=(args.backfill_days == 0),
        )
        if merged_hist:
            if write_json_if_changed(abs_history_path, merged_hist):
                history_files_written += 1

        # 24h metrics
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
            }
        )

    # Default order: most active (24h volume desc), then lifetime volume desc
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
        f"({len(market_items)} items, {history_files_written} history files updated)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
