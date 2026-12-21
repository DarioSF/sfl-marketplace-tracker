#!/usr/bin/env python3
"""
Historical Backfill Script for Sunflower Land Marketplace Tracker.

Recovers deep historical daily snapshots from `marketplaceActivity&date=YYYY-MM-DD`,
aligns every point with historical daily FLOWER/USD rates (CoinGecko + GeckoTerminal),
merges chronologically without duplicates into `public/data/history/<cat>/<id>.json`,
applies long-term compaction (hourly <=30d, daily 31..365d), and refreshes `market.json`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

# Import shared helpers from fetch_market.py
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import fetch_market as fm  # noqa: E402

CACHE_DIR = fm.ROOT_DIR / "tmp" / "backfill_cache"


def build_target_dates(
    latest_date: dt.date,
    total_days: int,
    daily_days: int,
    step_mid: int,
    step_old: int,
) -> list[str]:
    """
    Build a balanced schedule of past UTC dates:
      - 1..daily_days ago: every day (full daily resolution)
      - daily_days+1..90 ago: every `step_mid` days
      - 91..total_days ago: every `step_old` days
    """
    dates: list[str] = []
    for offset in range(1, total_days + 1):
        if offset <= daily_days:
            include = True
        elif offset <= 90:
            include = (offset - daily_days) % max(1, step_mid) == 0
        else:
            include = (offset - 90) % max(1, step_old) == 0
        if include:
            dates.append((latest_date - dt.timedelta(days=offset)).isoformat())
    return sorted(set(dates))


def load_cached_report(day_str: str) -> dict[str, Any] | None:
    p = CACHE_DIR / f"{day_str}.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def save_cached_report(day_str: str, report: dict[str, Any]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    p = CACHE_DIR / f"{day_str}.json"
    p.write_text(json.dumps(report, separators=(",", ":")), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill historical Sunflower Land marketplace prices.")
    parser.add_argument("--days", type=int, default=205, help="Total historical span in days (default: 205).")
    parser.add_argument("--daily-days", type=int, default=30, help="Recent days fetched daily (default: 30).")
    parser.add_argument("--step-mid", type=int, default=2, help="Day step for 31..90d ago (default: 2).")
    parser.add_argument("--step-old", type=int, default=5, help="Day step for 91..days ago (default: 5).")
    parser.add_argument(
        "--skip-existing-dates",
        action="store_true",
        default=True,
        help="Skip dates already present in Wood's history file (default: True).",
    )
    args = parser.parse_args()

    load_dotenv(fm.ROOT_DIR / ".env")
    api_key = os.environ.get("SFL_API_KEY", "").strip()
    if not api_key:
        print("[error] SFL_API_KEY not found in .env or environment.", file=sys.stderr)
        return 1

    now_dt = dt.datetime.now(dt.timezone.utc)
    now_unix = int(now_dt.timestamp())
    latest_date = now_dt.date()

    # 1. Fetch/refresh full 365-day historical FLOWER/USD curve
    print("[fx] Refreshing 365-day historical FLOWER/USD exchange curve...", flush=True)
    daily_fx = fm.refresh_flower_usd_history(fetch_external=True)
    sorted_fx_dates = sorted(daily_fx.keys())
    print(
        f"[fx] Loaded {len(daily_fx)} daily FLOWER/USD rates "
        f"({sorted_fx_dates[0] if sorted_fx_dates else 'n/a'} -> {sorted_fx_dates[-1] if sorted_fx_dates else 'n/a'})",
        flush=True,
    )
    latest_fx = daily_fx.get(sorted_fx_dates[-1]) if sorted_fx_dates else None

    # 2. Check which UTC dates already exist in Wood's history (reference anchor)
    existing_dates: set[str] = set()
    wood_hist_path = fm.HISTORY_DIR / "resources" / "601.json"
    if args.skip_existing_dates and wood_hist_path.exists():
        for pt in fm.load_history(wood_hist_path):
            d_str = dt.datetime.fromtimestamp(int(pt["t"]), dt.timezone.utc).strftime("%Y-%m-%d")
            existing_dates.add(d_str)

    target_dates = build_target_dates(
        latest_date=latest_date,
        total_days=args.days,
        daily_days=args.daily_days,
        step_mid=args.step_mid,
        step_old=args.step_old,
    )
    dates_to_fetch = [d for d in target_dates if d not in existing_dates]
    print(
        f"[backfill] Target schedule: {len(target_dates)} dates "
        f"({target_dates[0]} -> {target_dates[-1]}), already present: {len(target_dates) - len(dates_to_fetch)}, "
        f"to fetch: {len(dates_to_fetch)}",
        flush=True,
    )

    # 3. Fetch missing historical reports respecting rate limits (10.6s pacing after first call)
    client = fm.SflApiClient(api_key, min_interval=10.5)
    fetched_reports: dict[str, dict[str, Any]] = {}
    earliest_ok_date: str | None = None
    consecutive_empty = 0

    # Iterate newest -> oldest so if we hit the start of API reporting history we stop cleanly
    for idx, day_str in enumerate(reversed(dates_to_fetch), start=1):
        cached = load_cached_report(day_str)
        if cached is not None:
            if cached.get("items"):
                fetched_reports[day_str] = cached
                earliest_ok_date = day_str
                consecutive_empty = 0
            continue

        print(f"[backfill] ({idx}/{len(dates_to_fetch)}) Fetching {day_str}...", flush=True)
        data = client.get_marketplace_activity(date_str=day_str)
        reps = data.get("reports") or {} if isinstance(data, dict) else {}
        rep = reps.get(day_str) or (next(iter(reps.values())) if reps else None)

        if rep and rep.get("items"):
            save_cached_report(day_str, rep)
            fetched_reports[day_str] = rep
            earliest_ok_date = day_str
            consecutive_empty = 0
            items_cnt = len(rep.get("items", {}))
            print(f"   -> OK ({items_cnt} items)", flush=True)
        else:
            save_cached_report(day_str, {"items": {}})
            consecutive_empty += 1
            print("   -> No report available for this date", flush=True)
            if consecutive_empty >= 3:
                print("[backfill] Reached start of API reporting window; stopping older probes.", flush=True)
                break

    # 4. Merge all backfilled points + re-price ALL existing history files with real historical FLOWER/USD
    catalog = fm.load_catalog(refresh=False)
    points_by_file: dict[Path, list[dict[str, Any]]] = {}

    for day_str, rep in sorted(fetched_reports.items()):
        day_end_unix = int(dt.datetime.fromisoformat(f"{day_str}T23:59:59+00:00").timestamp())
        day_fx = fm.lookup_flower_usd_for_ts(day_end_unix, daily_fx, latest_fx)
        for raw_key, stats in (rep.get("items") or {}).items():
            price, _ = fm.extract_primary_price(stats)
            if price is None or price <= 0:
                continue
            meta = fm.resolve_item_metadata(raw_key, catalog)
            path = fm.HISTORY_DIR / meta["category"] / f"{meta['file_id']}.json"
            pt: dict[str, Any] = {"t": day_end_unix, "p": price}
            if day_fx is not None:
                pt["u"] = fm.clean_num(price * day_fx)
            points_by_file.setdefault(path, []).append(pt)

    # Also walk every existing history file to ensure historical `u` uses historical FLOWER/USD
    all_history_files = set(points_by_file.keys())
    if fm.HISTORY_DIR.exists():
        for p in fm.HISTORY_DIR.rglob("*.json"):
            all_history_files.add(p)

    updated_files = 0
    for path in sorted(all_history_files):
        existing = fm.load_history(path)
        # Re-price existing historical points using date-accurate FLOWER/USD rate
        repriced_existing: list[dict[str, Any]] = []
        for pt in existing:
            t = int(pt["t"])
            p_val = fm.clean_num(pt["p"])
            if p_val is None or p_val <= 0:
                continue
            fx = fm.lookup_flower_usd_for_ts(t, daily_fx, latest_fx)
            entry: dict[str, Any] = {"t": t, "p": p_val}
            if fx is not None:
                entry["u"] = fm.clean_num(p_val * fx)
            elif pt.get("u") is not None:
                entry["u"] = fm.clean_num(pt["u"])
            repriced_existing.append(entry)

        merged = fm.merge_history_points(
            repriced_existing,
            points_by_file.get(path, []),
            now_unix=now_unix,
            compact_live=False,
        )
        if merged and fm.write_json_if_changed(path, merged):
            updated_files += 1

    print(
        f"[backfill] Complete! Earliest recovered date: {earliest_ok_date or 'unchanged'}, "
        f"reports merged: {len(fetched_reports)}, history files updated: {updated_files}.",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
