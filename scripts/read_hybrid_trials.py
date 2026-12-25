#!/usr/bin/env python3
"""Turn page readings of hybrid and inbred patents into data/curated/hybrid_trials.csv.

A folder holds one PATENT.json.gz per patent (words with their places, from the
half pages and the whole page), or one folder of page texts per patent as
scripts/read_patent_tables.py uses them.

    python scripts/read_hybrid_trials.py --hybrids FOLDER --inbreds FOLDER [FOLDER ...]
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import sqlite3
import sys
from collections import Counter
from functools import partial
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornpedia.config import DB_PATH, ROOT  # noqa: E402
from cornpedia.ingest.hybrid_tables import _sides, agreed, read_patent  # noqa: E402
from cornpedia.ingest.testcross import laid_out, pioneer_pairs, testcross  # noqa: E402
from cornpedia.ingest.trial_rows import FIELDS, family, from_hybrid_patent, from_inbred_patent  # noqa: E402

CSV_PATH = ROOT / "data" / "curated" / "hybrid_trials.csv"


def hybrid_rows(path: Path, known: dict) -> list:
    pages = json.loads(gzip.open(path).read())
    if pages["n"] not in known:
        return []
    name, company = known[pages["n"]]
    return from_hybrid_patent(pages["n"], name, family(company), agreed(read_patent(pages, name), name))


def inbred_rows(path: Path, known: dict, lines: frozenset = frozenset()) -> list:
    number = path.name.split(".")[0]
    if number not in known:
        return []
    words = None
    if path.is_dir():
        texts = [f.read_text(errors="replace") for f in sorted(path.glob("*.txt"))]
    else:
        pages = json.loads(gzip.open(path).read())
        if family(known[number][1]) == "Pioneer":
            return from_inbred_patent(number, known[number][0], "Pioneer", pioneer_pairs(pages, known[number][0], lines))
        texts = ["\n".join(laid_out(lines) for _, lines in sheets) for sheets in _sides(pages).values()]
        words = [[line for _, lines in sheets for line in lines] for sheets in _sides(pages).values()]
    name, company = known[number]
    return from_inbred_patent(number, name, family(company), testcross(texts, name, words))


def main() -> None:
    ask = argparse.ArgumentParser()
    ask.add_argument("--hybrids", type=Path, nargs="*", default=[])
    ask.add_argument("--inbreds", type=Path, nargs="*", default=[])
    args = ask.parse_args()
    conn = sqlite3.connect(DB_PATH)
    hybrids = {n: (name, co) for n, name, co in conn.execute("SELECT patent_no, name, coalesce(origin, assignee) FROM hybrids")}
    inbreds = {re.sub(r"\D", "", n): (name, co) for n, name, co in conn.execute(
        "SELECT p.number, i.display_name, coalesce(i.germplasm_origin, p.assignee) FROM protection p "
        "JOIN inbreds i ON i.id = p.inbred_id WHERE p.kind LIKE '%patent%' AND p.number IS NOT NULL")}
    lines = frozenset(re.sub(r"[^A-Z0-9]", "", n.upper()) for n, in conn.execute("SELECT display_name FROM inbreds"))
    rows = []
    with Pool() as pool:
        for reader, folders, known in ((hybrid_rows, args.hybrids, hybrids), (partial(inbred_rows, lines=lines), args.inbreds, inbreds)):
            paths = [p for folder in folders for p in sorted(folder.iterdir())]
            for found in pool.imap(partial(reader, known=known), paths, chunksize=8):
                rows += found
    rows.sort(key=lambda r: (r["source"], int(r["patent"]), r["comparison"], -r["own"], r["hybrid"]))
    with open(CSV_PATH, "w", newline="") as f:
        out = csv.DictWriter(f, FIELDS, restval="", lineterminator="\n")
        out.writeheader()
        out.writerows(rows)
    values = sum(1 for r in rows for k in FIELDS[8:] if r.get(k, "") != "")
    print(f"{values} values, {len(rows)} rows, patents: {Counter(s for s, _ in {(r['source'], r['patent']) for r in rows})}")


if __name__ == "__main__":
    main()
