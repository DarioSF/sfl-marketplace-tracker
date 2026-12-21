#!/usr/bin/env python3
"""
Sync official Sunflower Land NFT buff definitions from the open-source game repo
(sunflower-land/sunflower-land) and produce `public/data/buffs.json`.

Covers:
  - Collectibles (COLLECTIBLE_BUFF_LABELS in collectibleItemBuffs.ts)
  - Wearables (BUMPKIN_ITEM_BUFF_LABELS + SPECIAL_ITEM_LABELS in bumpkinItemBuffs.ts)
  - Buds (budBuffs.ts + mainnet buds.ts traits: type, stem, aura)
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DATA_DIR = ROOT_DIR / "public" / "data"
BUFFS_JSON_PATH = PUBLIC_DATA_DIR / "buffs.json"
MARKET_JSON_PATH = PUBLIC_DATA_DIR / "market.json"
CATALOG_CACHE_PATH = ROOT_DIR / "scripts" / "catalog_cache.json"

GH_RAW_BASE = "https://raw.githubusercontent.com/sunflower-land/sunflower-land/main"
SOURCES = {
    "collectibles": f"{GH_RAW_BASE}/src/features/game/types/collectibleItemBuffs.ts",
    "wearables": f"{GH_RAW_BASE}/src/features/game/types/bumpkinItemBuffs.ts",
    "bud_buffs": f"{GH_RAW_BASE}/src/features/game/types/budBuffs.ts",
    "buds_data": f"{GH_RAW_BASE}/src/lib/buds/buds.ts",
    "en_dict": f"{GH_RAW_BASE}/src/lib/i18n/dictionaries/en.json",
}

CATEGORY_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "Fishing",
        re.compile(
            r"\b(fish|fishing|rod|bait|chum|cast|crab|whale|lobster|anchovy|marlin|sea|ocean|port)\b",
            re.I,
        ),
    ),
    (
        "Fruits",
        re.compile(
            r"\b(fruit|fruits|apple|orange|blueberry|banana|tomato|lemon|grape|olive|celestine|lunara|duskberry|patch)\b",
            re.I,
        ),
    ),
    (
        "Resources",
        re.compile(
            r"\b(wood|tree|trees|stone|iron|gold|crimstone|sunstone|oil|obsidian|mineral|minerals|ore|rock|axe|pickaxe|drill|salt|dig|treasure|sand|artifact|relic|mushroom)\b",
            re.I,
        ),
    ),
    (
        "Animals",
        re.compile(
            r"\b(animal|animals|chicken|chickens|egg|eggs|cow|cows|milk|sheep|wool|leather|feather|merino|barn|hen|feed|affection|love|bee|bees|honey|hive|flower|flowers|pet)\b",
            re.I,
        ),
    ),
    (
        "Crops",
        re.compile(
            r"\b(crop|crops|seed|seeds|sunflower|potato|pumpkin|carrot|cabbage|beetroot|cauliflower|parsnip|eggplant|corn|radish|wheat|kale|barley|soybean|rice|rhubarb|zucchini|yam|broccoli|pepper|onion|turnip|artichoke|greenhouse|plot|plots|harvest|mutant|giant)\b",
            re.I,
        ),
    ),
    (
        "Cooking / XP",
        re.compile(
            r"\b(xp|exp|experience|cook|cooking|food|cake|kitchen|bakery|deli|smoothie|fire pit|eat|eating|meal|recipe|coin|coins|delivery|deliveries|order|chore|ticket|tickets|mark|marks|craft|crafting|composter)\b",
            re.I,
        ),
    ),
    (
        "Speed / Time",
        re.compile(
            r"\b(time|speed|faster|growth|recovery|replenish|cooldown|instant|duration|-\d+%\s*(growth|crop|fruit|tree|cook|mining|time)|x0\.\d+)\b",
            re.I,
        ),
    ),
]


def fetch_text(session: requests.Session, url: str) -> str:
    resp = session.get(url, timeout=30)
    resp.raise_for_status()
    return resp.text


def extract_object_block(ts_text: str, export_name: str) -> str:
    """Extract the balanced `{ ... }` body of a TypeScript exported const object."""
    m = re.search(rf"export\s+const\s+{re.escape(export_name)}\b", ts_text)
    if not m:
        return ""
    eq_idx = ts_text.find("=", m.end())
    if eq_idx == -1:
        return ""
    start = ts_text.find("{", eq_idx)
    if start == -1:
        return ""

    depth = 0
    in_str: str | None = None
    escape = False
    i = start
    n = len(ts_text)
    while i < n:
        ch = ts_text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == in_str:
                in_str = None
        else:
            if ch == "/" and i + 1 < n and ts_text[i + 1] == "/":
                nl = ts_text.find("\n", i)
                i = n if nl == -1 else nl
                continue
            if ch == "/" and i + 1 < n and ts_text[i + 1] == "*":
                end_c = ts_text.find("*/", i + 2)
                i = n if end_c == -1 else end_c + 2
                continue
            if ch in ('"', "'", "`"):
                in_str = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return ts_text[start + 1 : i]
        i += 1
    return ""


def split_top_level_entries(block: str) -> list[tuple[str, str]]:
    """Split a TS object body into `(key_name, value_expr)` pairs at depth 0."""
    entries: list[tuple[str, str]] = []
    i = 0
    n = len(block)

    def skip_ws_and_comments(pos: int) -> int:
        while pos < n:
            if block[pos].isspace() or block[pos] == ",":
                pos += 1
            elif block[pos : pos + 2] == "//":
                nl = block.find("\n", pos)
                pos = n if nl == -1 else nl + 1
            elif block[pos : pos + 2] == "/*":
                end_c = block.find("*/", pos + 2)
                pos = n if end_c == -1 else end_c + 2
            else:
                break
        return pos

    while i < n:
        i = skip_ws_and_comments(i)
        if i >= n:
            break

        # Skip spread entries like `...SPECIAL_ITEM_LABELS,`
        if block[i : i + 3] == "...":
            while i < n and block[i] not in ",\n":
                i += 1
            continue

        # Read key (quoted or bare identifier)
        key = ""
        if block[i] in ('"', "'"):
            quote = block[i]
            i += 1
            buf = []
            while i < n and block[i] != quote:
                if block[i] == "\\" and i + 1 < n:
                    buf.append(block[i + 1])
                    i += 2
                else:
                    buf.append(block[i])
                    i += 1
            key = "".join(buf)
            i += 1
        else:
            start_k = i
            while i < n and (block[i].isalnum() or block[i] in "_$-"):
                i += 1
            key = block[start_k:i].strip()

        i = skip_ws_and_comments(i)
        if i >= n or block[i] != ":":
            # Skip unexpected token to next line
            nl = block.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        i += 1  # consume ':'

        # Capture value expression until top-level comma or end
        val_start = i
        depth_brace = 0
        depth_brack = 0
        depth_paren = 0
        in_str: str | None = None
        escape = False

        while i < n:
            ch = block[i]
            if in_str:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == in_str:
                    in_str = None
            else:
                if ch == "/" and i + 1 < n and block[i + 1] == "/":
                    nl = block.find("\n", i)
                    i = n if nl == -1 else nl
                    continue
                if ch == "/" and i + 1 < n and block[i + 1] == "*":
                    end_c = block.find("*/", i + 2)
                    i = n if end_c == -1 else end_c + 2
                    continue
                if ch in ('"', "'", "`"):
                    in_str = ch
                elif ch == "{":
                    depth_brace += 1
                elif ch == "}":
                    depth_brace -= 1
                elif ch == "[":
                    depth_brack += 1
                elif ch == "]":
                    depth_brack -= 1
                elif ch == "(":
                    depth_paren += 1
                elif ch == ")":
                    depth_paren -= 1
                elif ch == "," and depth_brace == 0 and depth_brack == 0 and depth_paren == 0:
                    break
            i += 1

        val_expr = block[val_start:i].strip()
        if key and val_expr:
            entries.append((key, val_expr))
        if i < n and block[i] == ",":
            i += 1

    return entries


def interpolate_template(template: str, args_str: str | None) -> str:
    """Resolve simple `{{var}}` placeholders from translate(key, { ... }) args."""
    if "{{" not in template:
        return template
    replacements: dict[str, str] = {}
    if args_str:
        for m in re.finditer(r"(\w+)\s*:\s*([^,}\n]+)", args_str):
            k = m.group(1)
            raw_v = m.group(2).strip().strip('"').strip("'")
            if re.match(r"^[+-]?\d+(\.\d+)?$", raw_v) or len(raw_v) <= 20:
                if not any(sym in raw_v for sym in ["(", ")", "?", ":", "."]):
                    replacements[k] = raw_v
                elif re.match(r"^[+-]?\d+\.\d+$", raw_v):
                    replacements[k] = raw_v

    def repl(match: re.Match[str]) -> str:
        var = match.group(1).strip()
        if var in replacements:
            return replacements[var]
        if var in ("value", "boost", "amount", "count"):
            return "bonus"
        if var in ("chapter", "season"):
            return "Chapter"
        if var in ("ticket", "chapterTicket"):
            return "Chapter Ticket"
        return var

    out = re.sub(r"\{\{\s*([^}]+)\s*\}\}", repl, template)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def extract_buff_texts_from_expr(expr: str, en_dict: dict[str, str]) -> tuple[list[str], list[str]]:
    """Return `(primary_buffs, warning_or_extra_notes)` translated from a TS buff entry."""
    primary: list[str] = []
    notes: list[str] = []

    # Split into `{ shortDescription: ... }` object blocks where possible
    obj_blocks = re.findall(r"\{[^{}]*shortDescription\s*:[^{}]*\}", expr, re.S)
    if not obj_blocks:
        obj_blocks = [expr]

    for blk in obj_blocks:
        is_danger = bool(re.search(r'labelType\s*:\s*["\']danger["\']', blk))

        # Match translate("key") or translate("key", { ... })
        calls = list(
            re.finditer(
                r'translate\(\s*["\']([^"\']+)["\']\s*(?:,\s*(\{[^}]*\}))?\s*\)',
                blk,
                re.S,
            )
        )
        if not calls:
            # Check literal string shortDescription: "..."
            lit = re.search(r'shortDescription\s*:\s*["\']([^"\']+)["\']', blk)
            if lit:
                txt = lit.group(1).strip()
                if txt:
                    (notes if is_danger else primary).append(txt)
            continue

        # If ternary skill upgrade exists (e.g. skill ? translate("...skill") : translate("...")),
        # prefer the base (last) translation first, and keep skill variant as detail if distinct.
        resolved_in_block: list[tuple[str, str]] = []
        for m in calls:
            key = m.group(1)
            args = m.group(2)
            raw_t = en_dict.get(key)
            if raw_t:
                text = interpolate_template(raw_t, args)
                resolved_in_block.append((key, text))

        if not resolved_in_block:
            continue

        if len(resolved_in_block) >= 2 and "?" in blk and ":" in blk:
            # Usually condition ? upgraded : base
            base_key, base_text = resolved_in_block[-1]
            up_key, up_text = resolved_in_block[0]
            if is_danger:
                notes.append(base_text)
            else:
                primary.append(base_text)
                if up_text != base_text and ("skill" in up_key.lower() or "boost" in up_key.lower()):
                    notes.append(f"Con mejora/skill: {up_text}")
        else:
            for _, text in resolved_in_block:
                if is_danger:
                    notes.append(text)
                else:
                    primary.append(text)

    # Deduplicate preserving order
    def dedup(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for x in items:
            cleaned = re.sub(r"\s+", " ", x).strip()
            if cleaned and cleaned.lower() not in seen:
                seen.add(cleaned.lower())
                out.append(cleaned)
        return out

    return dedup(primary), dedup(notes)


def make_short_label(buffs: list[str]) -> str:
    """Create a crisp badge label (<= 32 chars) from the strongest primary buff."""
    if not buffs:
        return ""
    # Prefer a buff with a numeric bonus (+, -, x, %)
    best = next((b for b in buffs if re.search(r"[+\-x%]\s*\d|\d+\s*%", b, re.I)), buffs[0])
    s = best
    s = re.sub(r"\bGrowth Time\b", "Time", s, flags=re.I)
    s = re.sub(r"\bRecovery Time\b", "Recovery", s, flags=re.I)
    s = re.sub(r"\bReplenish Time\b", "Time", s, flags=re.I)
    s = re.sub(r"\bCrop Yield\b", "Crops", s, flags=re.I)
    s = re.sub(r"\bFruit Yield\b", "Fruits", s, flags=re.I)
    s = re.sub(r"\bExperience\b", "XP", s, flags=re.I)
    s = re.sub(r"\bBasic Crops\b", "Basic Crops", s, flags=re.I)
    s = re.sub(r"\bMedium Crops\b", "Med. Crops", s, flags=re.I)
    s = re.sub(r"\bAdvanced Crops\b", "Adv. Crops", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > 30:
        s = s[:29].rstrip(" ,.;:-") + "…"
    return s


def classify_categories(texts: list[str]) -> list[str]:
    blob = " | ".join(texts)
    cats: list[str] = []
    for cat_name, pattern in CATEGORY_RULES:
        if pattern.search(blob):
            cats.append(cat_name)
    return cats or ["Other"]


def parse_bud_trait_maps(bud_buffs_ts: str, en_dict: dict[str, str]) -> dict[str, dict[str, str]]:
    """Extract stem, aura, and type buff descriptions from budBuffs.ts."""
    maps: dict[str, dict[str, str]] = {"stem": {}, "aura": {}, "type": {}}
    pattern = re.compile(
        r'if\s*\(\s*(stem|aura|type)\s*===\s*"([^"]+)"\s*\)\s*\{[\s\S]*?translate\(\s*"([^"]+)"\s*\)',
        re.M,
    )
    for m in pattern.finditer(bud_buffs_ts):
        kind, trait_val, trans_key = m.group(1), m.group(2), m.group(3)
        text = en_dict.get(trans_key)
        if text:
            maps[kind][trait_val] = re.sub(r"\s+", " ", text).strip()
    return maps


def parse_mainnet_buds(buds_ts: str) -> dict[str, dict[str, str]]:
    """Parse `{ 1: { type: "Saphiro", ..., stem: "...", aura: "Basic" }, ... }` from buds.ts."""
    buds: dict[str, dict[str, str]] = {}
    entry_re = re.compile(r"(\d+)\s*:\s*\{([^{}]+)\}", re.S)
    field_re = re.compile(r'(\w+)\s*:\s*"([^"]+)"')
    for m in entry_re.finditer(buds_ts):
        bud_id = m.group(1)
        fields = dict(field_re.findall(m.group(2)))
        if fields:
            buds[bud_id] = fields
    return buds


def build_buff_entry(primary: list[str], notes: list[str]) -> dict[str, Any] | None:
    if not primary:
        return None
    details = list(primary)
    for n in notes:
        if n not in details:
            details.append(n)
    return {
        "hasBuff": True,
        "shortLabel": make_short_label(primary),
        "details": details,
        "buffCategories": classify_categories(primary),
    }


def main() -> int:
    session = requests.Session()
    session.headers.update({"User-Agent": "sfl-marketplace-tracker/1.0"})

    print("[buffs] Fetching official buff definitions from sunflower-land/sunflower-land...")
    col_ts = fetch_text(session, SOURCES["collectibles"])
    wear_ts = fetch_text(session, SOURCES["wearables"])
    bud_buffs_ts = fetch_text(session, SOURCES["bud_buffs"])
    buds_ts = fetch_text(session, SOURCES["buds_data"])
    en_dict: dict[str, str] = json.loads(fetch_text(session, SOURCES["en_dict"]))

    # Load known catalog (ID -> Name) so we can map Name -> marketplace key (`collectibles-415`, etc.)
    catalog = json.loads(CATALOG_CACHE_PATH.read_text(encoding="utf-8")) if CATALOG_CACHE_PATH.exists() else {}
    col_name_to_id = {name: iid for iid, name in (catalog.get("collectibles") or {}).items()}
    wear_name_to_id = {name: iid for iid, name in (catalog.get("wearables") or {}).items()}

    # Active Bud IDs in current marketplace (to avoid bloating buffs.json with unmarketed Buds,
    # while still keeping a full lookup for every Bud in the marketplace)
    active_bud_ids: set[str] = set()
    if MARKET_JSON_PATH.exists():
        market = json.loads(MARKET_JSON_PATH.read_text(encoding="utf-8"))
        for it in market.get("items", []):
            if it.get("collection") == "buds":
                active_bud_ids.add(str(it.get("id")))

    by_key: dict[str, dict[str, Any]] = {}
    by_name: dict[str, dict[str, Any]] = {}
    counts = {"collectibles": 0, "wearables": 0, "buds": 0}

    # 1. Collectibles
    col_block = extract_object_block(col_ts, "COLLECTIBLE_BUFF_LABELS")
    for name, expr in split_top_level_entries(col_block):
        primary, notes = extract_buff_texts_from_expr(expr, en_dict)
        entry = build_buff_entry(primary, notes)
        if not entry:
            continue
        by_name[name] = entry
        iid = col_name_to_id.get(name)
        if iid:
            by_key[f"collectibles-{iid}"] = entry
        counts["collectibles"] += 1

    # 2. Wearables (BUMPKIN_ITEM_BUFF_LABELS + SPECIAL_ITEM_LABELS)
    for block_name in ("BUMPKIN_ITEM_BUFF_LABELS", "SPECIAL_ITEM_LABELS"):
        wear_block = extract_object_block(wear_ts, block_name)
        for name, expr in split_top_level_entries(wear_block):
            primary, notes = extract_buff_texts_from_expr(expr, en_dict)
            entry = build_buff_entry(primary, notes)
            if not entry:
                continue
            by_name[name] = entry
            iid = wear_name_to_id.get(name)
            if iid:
                by_key[f"wearables-{iid}"] = entry
            counts["wearables"] += 1

    # 3. Buds (from mainnet buds.ts + budBuffs.ts trait rules)
    bud_maps = parse_bud_trait_maps(bud_buffs_ts, en_dict)
    all_buds = parse_mainnet_buds(buds_ts)
    for bud_id, traits in all_buds.items():
        if active_bud_ids and bud_id not in active_bud_ids:
            continue
        primary: list[str] = []
        notes: list[str] = []
        b_type = traits.get("type", "")
        b_stem = traits.get("stem", "")
        b_aura = traits.get("aura", "")
        if b_type in bud_maps["type"]:
            primary.append(bud_maps["type"][b_type])
        if b_stem in bud_maps["stem"]:
            primary.append(bud_maps["stem"][b_stem])
        if b_aura in bud_maps["aura"]:
            primary.append(bud_maps["aura"][b_aura])
        trait_summary = f"Traits: {b_type} · Stem: {b_stem} · Aura: {b_aura}"
        notes.append(trait_summary)
        entry = build_buff_entry(primary, notes)
        if entry:
            by_key[f"buds-{bud_id}"] = entry
            counts["buds"] += 1

    category_totals: dict[str, int] = {}
    for entry in by_key.values():
        for cat in entry["buffCategories"]:
            category_totals[cat] = category_totals.get(cat, 0) + 1

    output = {
        "source": "https://github.com/sunflower-land/sunflower-land",
        "counts": {
            "totalMappedKeys": len(by_key),
            "collectibles": counts["collectibles"],
            "wearables": counts["wearables"],
            "buds": counts["buds"],
        },
        "categories": dict(sorted(category_totals.items(), key=lambda kv: kv[1], reverse=True)),
        "byKey": by_key,
        "byName": by_name,
    }

    PUBLIC_DATA_DIR.mkdir(parents=True, exist_ok=True)
    BUFFS_JSON_PATH.write_text(
        json.dumps(output, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    print(
        f"[buffs] Saved {BUFFS_JSON_PATH.relative_to(ROOT_DIR)}: "
        f"{len(by_key)} mapped marketplace keys "
        f"(collectibles={counts['collectibles']}, wearables={counts['wearables']}, buds={counts['buds']})."
    )
    print(f"[buffs] Categories: {output['categories']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
