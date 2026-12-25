"""Rebuild ``data/curated/product_names.csv`` from saved public lists.

    python scripts/build_product_names.py FOLDER

FOLDER holds three tab-separated files saved from the public search pages:

    usda_x.tsv  record, variety, synonyms (space separated), maintainer: synonyms starting with X
    oecd.tsv    record, name, V (variety) or S (synonym): every maize name
    cpvo.tsv    application, denomination, breeder's reference, ...: every maize record
"""

from __future__ import annotations

import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import DB_PATH
from cornpedia.db import connect
from cornpedia.product_names import NAMES_CSV

# A Pioneer code, then letters for traits: X08D492YHR is hybrid X08D492 with traits.
CODE = re.compile(r"^(X\d{1,2}[A-Z]\d{3}|X\d{4}[A-Z])([A-Z0-9]{0,7})$")
# Typing errors in the OECD list, each contradicted by the USDA entry:
# P9037 is a 90-day name on a 108-day hybrid (P0937), and X00C2028 is X00C208.
WRONG = {("P9037", "X08D453"), ("P0023", "X00C2028")}


def key(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", value.upper())


def read_pairs(folder: Path):
    def lines(name):
        text = (folder / name).read_text(encoding="utf-8")
        return [line.split("\t") for line in text.split("\n") if line.strip()]

    for record, variety, synonyms, *_ in lines("usda_x.tsv"):
        for synonym in synonyms.split():
            yield variety, synonym, "usda", record
    groups = defaultdict(lambda: {"V": [], "S": []})
    for record, name, kind in lines("oecd.tsv"):
        groups[record][kind].append(name)
    for record, group in groups.items():
        for synonym in group["S"]:
            yield group["V"][0], synonym, "oecd", record
    for record, name, reference, *_ in lines("cpvo.tsv"):
        if name.strip() and key(name) != key(reference):
            yield name, reference, "cpvo", record


def match(pairs, patented):
    """Rows for the file. ``patented`` maps a key to the hybrid's name on file."""
    rows = set()
    for first, second, source, record in pairs:
        for code, product in ((second, first), (first, second)):
            code_key = key(code)
            parsed = CODE.match(code_key)
            base = code_key if code_key in patented else parsed.group(1) if parsed else None
            if not base or CODE.match(key(product)) or (product.upper(), code.upper()) in WRONG:
                continue
            shown = product.upper() if re.search(r"\d", product) else product
            rows.add((shown, code.upper(), patented.get(base, ""), source, record))
            if base in patented:
                break
    return sorted(rows)


def main() -> None:
    conn = connect(DB_PATH)
    patented = {key(r["name"]): r["name"] for r in conn.execute("SELECT name FROM hybrids WHERE patent_no IS NOT NULL")}
    conn.close()
    rows = match(read_pairs(Path(sys.argv[1])), patented)
    with open(NAMES_CSV, "w", newline="", encoding="utf-8") as handle:
        out = csv.writer(handle, lineterminator="\n")
        out.writerow(["product", "code", "hybrid", "source", "record"])
        out.writerows(rows)
    print(len(rows), "rows,", len({r[2] for r in rows if r[2]}), "patented hybrids")


if __name__ == "__main__":
    main()
