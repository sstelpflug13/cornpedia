#!/usr/bin/env python3
"""Read the combining ability tables that Pioneer prints in its inbred patents.

    python scripts/read_combining_ability.py FOLDER [FOLDER ...]

Folders as for scripts/read_hybrid_trials.py. Writes data/curated/combining_ability.csv (one value
per line and trait) and data/curated/tester_pairs.csv (two lines over the same testers).
"""

from __future__ import annotations

import csv
import gzip
import json
import re
import sqlite3
import sys
from functools import partial
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornpedia.config import DB_PATH, ROOT  # noqa: E402
from cornpedia.ingest.gca_tables import abilities, tester_pairs  # noqa: E402
from cornpedia.ingest.hybrid_tables import _sides  # noqa: E402
from cornpedia.ingest.testcross import _parent  # noqa: E402

ABILITY_CSV, PAIRS_CSV = ROOT / "data" / "curated" / "combining_ability.csv", ROOT / "data" / "curated" / "tester_pairs.csv"


def readings(path: Path) -> list:
    """Every reading of every page, as lines of text."""
    if path.is_dir():
        return [f.read_text(errors="replace").split("\n") for f in sorted(path.glob("*.txt"))]
    pages = json.loads(gzip.open(path).read())
    return [[" ".join(str(w[4]) for w in sorted(words)) for words in lines]
            for sheets in _sides(pages).values() for _, lines in sheets]


def read(path: Path, of: dict, lines: frozenset) -> tuple:
    number = path.name.split(".")[0]
    line = of.get(number)
    if not line:
        return number, "", [], []
    pages = readings(path)
    return number, line, abilities(pages), tester_pairs(
        pages, line, lambda token: _parent(token, line, lines) if token.upper().startswith("PH") else "")


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    of = {re.sub(r"\D", "", n): name for n, name in conn.execute(
        "SELECT p.number, i.display_name FROM protection p JOIN inbreds i ON i.id = p.inbred_id "
        "WHERE p.kind LIKE '%patent%' AND p.number IS NOT NULL AND i.display_name LIKE 'PH%'")}
    lines = frozenset(re.sub(r"[^A-Z0-9]", "", n.upper()) for n, in conn.execute("SELECT display_name FROM inbreds"))
    paths = sorted((p for folder in sys.argv[1:] for p in Path(folder).iterdir()), key=lambda p: p.name)
    with Pool() as pool:
        found = sorted(pool.map(partial(read, of=of, lines=lines), paths, chunksize=8), key=lambda r: int(re.sub(r"\D", "", r[0]) or 0))
    with open(ABILITY_CSV, "w", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(("patent", "line", "form", "trait", "value", "plots"))
        out.writerows((n, line, a.form, a.trait, "%g" % a.value, a.reps or "") for n, line, abs_, _ in found for a in abs_)
    with open(PAIRS_CSV, "w", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(("patent", "one", "two", "yield_one", "yield_two", "plots"))
        out.writerows((n, p.one, p.two, "%g" % p.yield_one, "%g" % p.yield_two, p.reps or "") for n, _, _, pairs in found for p in pairs)
    print("{} lines with printed combining ability, {} pairs of lines".format(
        sum(1 for r in found if r[2]), sum(len(r[3]) for r in found)))


if __name__ == "__main__":
    main()
