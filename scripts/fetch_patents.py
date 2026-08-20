#!/usr/bin/env python3
"""Download utility-patent full text (FreePatentsOnline) for field-corn inbreds/hybrids.

Prioritizes lines with the most disclosed commercial hybrids, then remaining
inbred patents, then hybrid patents. Caches HTML under data/public/patents/.
Respectful: small concurrency, retry, skip existing files.
"""

from __future__ import annotations

import argparse
import random
import re
import sys
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import PATENT_CACHE, SEED_XLSX  # noqa: E402
from cornpedia.names import is_missing  # noqa: E402

UA = (
    "Cornpedia/0.1 (open-source maize pedigree project; "
    "research use; +https://github.com/cornpedia)"
)
FPO = "https://www.freepatentsonline.com/{}.html"


def _digits(value) -> str:
    return re.sub(r"\D", "", str(value or ""))


def priority_patent_numbers(limit: int) -> list:
    df = pd.read_excel(SEED_XLSX, sheet_name="Combined PVP-Patent Inbreds")
    hcols = [c for c in df.columns if str(c).startswith("Hybrid_") and str(c)[7:].isdigit()]

    def miss(s):
        return s.isna() | s.astype(str).str.strip().isin([".", "", "nan"])

    df["_nh"] = 0
    for c in hcols:
        df["_nh"] += (~miss(df[c])).astype(int)
    df = df.sort_values(["_nh", "Inbred_Variety"], ascending=[False, True])
    ordered = []
    seen = set()
    for rec in df.to_dict("records"):
        num = _digits(rec.get("Patent_No"))
        if not num or num in seen:
            continue
        seen.add(num)
        ordered.append(num)
    hy = pd.read_excel(SEED_XLSX, sheet_name="Patent Hybrids")
    for rec in hy.to_dict("records"):
        num = _digits(rec.get("Patent_No"))
        if not num or num in seen:
            continue
        seen.add(num)
        ordered.append(num)
    if limit:
        ordered = ordered[:limit]
    return ordered


def fetch_one(session: requests.Session, number: str, dest: Path) -> bool:
    url = FPO.format(number)
    try:
        r = session.get(url, timeout=40)
    except requests.RequestException as exc:
        print("  fail", number, exc)
        return False
    if r.status_code != 200 or len(r.content) < 2000:
        print("  skip", number, "http", r.status_code, "bytes", len(r.content))
        return False
    dest.write_bytes(r.content)
    return True


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=250, help="Max new patents to fetch")
    p.add_argument("--sleep", type=float, default=0.35)
    p.add_argument("--total-pool", type=int, default=800)
    args = p.parse_args()
    PATENT_CACHE.mkdir(parents=True, exist_ok=True)
    pool = priority_patent_numbers(args.total_pool)
    todo = [n for n in pool if not (PATENT_CACHE / "{}.html".format(n)).exists()]
    todo = todo[: args.limit]
    print("cache", PATENT_CACHE, "todo", len(todo), "already", len(pool) - len(todo))
    sess = requests.Session()
    sess.headers.update({"User-Agent": UA, "Accept": "text/html"})
    ok = 0
    for i, num in enumerate(todo, 1):
        dest = PATENT_CACHE / "{}.html".format(num)
        if fetch_one(sess, num, dest):
            ok += 1
            print("[{}/{}] {} ok".format(i, len(todo), num))
        time.sleep(args.sleep + random.random() * 0.15)
    print("fetched", ok, "/", len(todo))


if __name__ == "__main__":
    main()
