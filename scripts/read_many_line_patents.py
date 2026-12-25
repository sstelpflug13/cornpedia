#!/usr/bin/env python3
"""Read the patents that describe several lines, and give each line only its own table.

    python scripts/read_many_line_patents.py FOLDER [--write]

FOLDER holds the patents' web pages, named by number (9867344.html). A table counts only when its
own heading names the line, and only the first column of figures is taken, after checking that the
column is headed with the same name; the others are lines it is compared with. With --write the
values replace those patents' rows in data/curated/patent_traits.csv, which
scripts/ingest_patent_tables.py loads.
"""

from __future__ import annotations

import csv
import re
import sqlite3
import sys
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional

from lxml import html

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornpedia.config import DB_PATH  # noqa: E402
from cornpedia.ingest.marks import FROM_PLANTING  # noqa: E402
from cornpedia.ingest.trait_checks import believable  # noqa: E402
from scripts.ingest_patent_tables import CSV_PATH, FIELDS  # noqa: E402

TABLE = re.compile(r"\W*TABLE\s?\d", re.I)
SECTION = re.compile(r"^(?:[\dA-G]+\.? ?\|? ?)?(PLANT|STALK|LEAF|TASSEL|EAR|KERNEL|COB|AGRONOMIC|MATURITY)S?\b(?! (?:height|length|width|diam|weight|row))", re.I)
OWNER = (
    re.compile(r"MORPHOLOGICAL TRAITS\s+FOR\s+THE\s+(\S+)\s+P\w*NOTYPE\b", re.I),
    re.compile(r"Traits for Corn Variety (\S+)", re.I),
    re.compile(r"characteristics (?:of )?inbred (\S+?):", re.I),
    re.compile(r"Characteristics of (?:Sweet )?Corn Line (\S+)", re.I),
    re.compile(r"Type: (\S+) is an? .{0,40}?inbred", re.I),
)
# (section or "", label, trait). The first that fits a row wins.
LABELS = [(s, re.compile(r"(?:[\da-z]{1,2}[.)] ?\|? ?)?" + p + r"(?![a-z])", re.I), t) for s, p, t in (
    ("", r"plant height(?: to tassel tip)?", "plant_height"), ("", r"ear height(?: to base of top ear)?", "ear_height"),
    ("", r"(?:average )?length of top ear internode", "internode_length"), ("STALK", r"internode length", "internode_length"),
    ("", r"(?:average )?number of tillers", "tillers_per_plant"),
    ("", r"(?:average )?number of ears(?: per|/)(?: ?stalk)?", "ears_per_stalk"), ("EAR", r"number per stalk", "ears_per_stalk"),
    ("", r"width of ear node leaf", "leaf_width"), ("", r"length of ear node leaf(?: in)?", "leaf_length"),
    ("LEAF", r"length", "leaf_length"), ("LEAF", r"width", "leaf_width"),
    ("", r"number of (?:primary )?lateral(?: branches)?", "tassel_branches"), ("TASSEL", r"branch number", "tassel_branches"),
    ("TASSEL", r"spike length", "tassel_spike_length"), ("TASSEL", r"peduncle length", "tassel_peduncle_length"),
    ("TASSEL", r"(?:tassel )?length", "tassel_length"),
    ("", r"shank length", "shank_length"), ("", r"cob diameter", "cob_diameter"), ("COB", r"diameter", "cob_diameter"),
    ("", r"ear length", "ear_length"), ("", r"ear diameter", "ear_diameter"), ("", r"ear weight", "ear_weight"),
    ("EAR", r"length", "ear_length"), ("EAR", r"(?:midpoint )?diameter", "ear_diameter"), ("EAR", r"weight", "ear_weight"),
    ("", r"number of kernel rows", "kernel_rows"), ("", r"kernel row number", "kernel_rows"), ("KERNEL", r"row number", "kernel_rows"),
    ("KERNEL", r"number per row", "kernels_per_row"),
    ("", r"weight per 100 kernels", "kernel_weight_100"), ("KERNEL", r"gm wt/100 seeds", "kernel_weight_100"),
    ("KERNEL", r"(?:kernel )?length", "kernel_length"), ("KERNEL", r"(?:kernel )?width", "kernel_width"),
    ("KERNEL", r"(?:kernel )?thick(?:ness)?", "kernel_thickness"),
    ("", r"from planting to 50% of plants in silk", "gdu_silk"), ("", r"from planting to 50% of plants in pollen", "gdu_pollen"),
)]
_NUMBER = r"(\d+(?:\.\d+)?)(?![\d.]*\s?[-–]\s?\d|[\d%°]|\s?in\b)"
_ASIDE = r"\s*(?:\([^)|]*\)?)?"  # "(to tassel tip)", also when the row breaks inside it
VALUE = re.compile(_ASIDE + r"\s*(?:at mid-?point)?" + _ASIDE + r"\s*(?:(cm|mm|gm?|gdd)\b)?\.?[\s:|]*" + _NUMBER + r"\s*(?:(cm|mm|gm?|gdd)\b)?", re.I)
MM = ("kernel_length", "kernel_width", "kernel_thickness")
CM = ("plant_height", "ear_height", "internode_length", "leaf_width", "leaf_length", "tassel_length", "tassel_spike_length",
      "tassel_peduncle_length", "shank_length", "cob_diameter", "ear_length", "ear_diameter")


class Reading(NamedTuple):
    line: str
    trait: str
    value: float
    text: str


def page_lines(page: bytes) -> List[str]:
    """The page's text with one table row, or one line of plain text, to a line."""
    tree = html.fromstring(page.decode("utf8", "replace"))
    for part in tree.xpath("//script|//style|//head"):
        part.getparent().remove(part)
    for row in tree.xpath("//tr"):
        cells = [" ".join(cell.text_content().split()) for cell in row.xpath("./td|./th")]
        for cell in list(row):
            row.remove(cell)
        row.text = "\n" + " | ".join(c for c in cells if c) + "\n"
    for part in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "caption"):
        part.text, part.tail = "\n" + (part.text or ""), "\n" + (part.tail or "")
    cleaned = (re.sub(r"[\s\u2000-\u200b]+", " ", line).strip() for line in tree.text_content().split("\n"))
    return [line for line in cleaned if line]


def plain(name: str) -> str:
    """Letters often misread in names count as one: O1CSI2 is 01CSI2."""
    return re.sub(r"[^A-Z0-9]", "", name.upper()).replace("O", "0")


def tables(lines: List[str]) -> Iterator[List[str]]:
    starts = [i for i, line in enumerate(lines) if TABLE.match(line)] + [len(lines)]
    for start, end in zip(starts, starts[1:]):
        yield lines[start:min(end, start + 110)]


def owner(table: List[str], known: Dict[str, str]) -> Optional[str]:
    head = " ".join(table[:9])
    named = next((m.group(1) for m in (p.search(head) for p in OWNER) if m), None)
    if named is None:
        return None
    line = known.get(plain(named))
    for i, row in enumerate(table[1:14], 1):
        columns = re.match(r"(?:CHARACT?ERISTICS?|ACTERISTIC)\b[\s|:]*(.*)", row, re.I)
        if columns:
            first = re.split(r" \| | ", columns.group(1) or table[i + 1])[0]
            if first.upper().startswith("VALUE"):
                return line
            joined = plain(columns.group(1) or table[i + 1])
            if line and joined.startswith(plain(line)):
                return line
            # the heading itself can be misread (PBPN over a column FBPN): the column then has to be on file
            other = known.get(plain(first))
            return other if other and sum(a != b for a, b in zip(plain(first), plain(named))) <= 1 else None
    return line


def unwrapped(table: List[str]) -> List[str]:
    """Narrow tables break a row in two or three: "Spike 25.8 20.1" over "Length cm."."""
    figures, words = re.compile(r"(?:\d+(?:\.\d+)?|--) "), re.compile(r"[A-Za-z(][A-Za-z() -]*(?:\b(cm|mm|gm)\.?)?$")
    out, i = [], 0
    while i < len(table):
        row, after = table[i], table[i + 1:i + 4] + ["", "", ""]
        started = re.match(r"([A-Z][a-z]+(?: \([A-Za-z]+\))?) (" + figures.pattern + r".*)", row)
        label = words.match(row)
        if label and label.group(1) and figures.match(after[0]):
            out.append(row + " " + after[0])
            i += 2
        elif label and figures.match(after[0]) and (tail := words.match(after[1])) and tail.group(1) and not figures.match(after[2]):
            out.append(f"{row} {after[1]} {after[0]}")
            i += 3
        elif started and (tail := words.match(after[0])) and tail.group(1) and not figures.match(after[1]):
            out.append(f"{started.group(1)} {after[0]} {started.group(2)}")
            i += 2
        else:
            out.append(row)
            i += 1
    return out


def read_table(table: List[str], line: str) -> List[Reading]:
    found: Dict[str, Optional[Reading]] = {}
    section = ""
    for row in unwrapped(table[1:]):
        heading = SECTION.match(row)
        if heading:
            section = heading.group(1).upper()
        for where, label, trait in LABELS:
            hit = label.match(row) if where in ("", section) else None
            if not hit:
                continue
            number = VALUE.match(row, hit.end())
            if number:
                value, unit = float(number.group(2)), (number.group(3) or number.group(1) or "").lower()
                if trait in CM:
                    # DeKalb heads cob diameters "cm" but often prints millimetres; no cob is 14 cm wide
                    slip = trait == "cob_diameter" and unit == "cm" and 14 <= value <= 42
                    value = value / 10 if unit == "mm" or slip else value if unit == "cm" else -1
                if trait in MM and unit != "mm":
                    value = -1
                reading = Reading(line, trait, round(value, 2), row[:160])
                # two different figures under one label: the row belongs to something else, keep neither
                found[trait] = reading if trait not in found or found[trait] and found[trait].value == value else None
            break
    return [r for r in found.values() if r and r.value >= 0 and believable(r.trait, r.value)]


def read_patent(page: bytes, known: Dict[str, str]) -> List[Reading]:
    out: Dict[tuple, Optional[Reading]] = {}
    for table in tables(page_lines(page)):
        line = owner(table, known)
        for r in read_table(table, line) if line else ():
            key = r.line, r.trait
            out[key] = r if key not in out or out[key] and out[key].value == r.value else None
    return [r for r in out.values() if r]


def main() -> None:
    folder = Path(sys.argv[1])
    conn = sqlite3.connect(DB_PATH)
    known = {}
    for (name,) in conn.execute("SELECT display_name FROM inbreds WHERE is_stub = 0"):
        known[plain(name)] = name if plain(name) not in known else None
    known = {k: v for k, v in known.items() if v}
    owned = set(conn.execute(
        "SELECT i.display_name, p.number FROM protection p JOIN inbreds i ON i.id = p.inbred_id").fetchall())
    owned = {(name, re.sub(r"\D", "", str(number))) for name, number in owned}
    read = [(path.stem, r) for path in sorted(folder.glob("*.html")) for r in read_patent(path.read_bytes(), known)]
    # One table is often reprinted in several patents. It counts once, from the line's own patent if that has it.
    read.sort(key=lambda found: (found[1].line, found[0]) not in owned)
    rows, seen, counts = [], set(), {}
    for patent, r in read:
        if (r.line, r.trait) not in seen:
            seen.add((r.line, r.trait))
            per_line = counts.setdefault(patent, {})
            per_line[r.line] = per_line.get(r.line, 0) + 1
            rows.append(dict(zip(FIELDS, (patent, r.line, r.trait, "%g" % r.value,
                                          FROM_PLANTING if r.trait.startswith("gdu_") else "", "", r.text))))
    for patent, per_line in counts.items():
        print(patent, per_line)
    if "--write" in sys.argv:
        with open(CSV_PATH, newline="") as f:
            text = f.read()
        done = {patent for patent, _ in read}
        kept = [r for r in csv.DictReader(text.splitlines()) if r["patent"] not in done]
        with open(CSV_PATH, "w", newline="") as f:
            writer = csv.DictWriter(f, FIELDS, lineterminator="\r\n" if "\r\n" in text else "\n")
            writer.writeheader()
            writer.writerows(sorted(kept + rows, key=lambda r: r["patent"]))


if __name__ == "__main__":
    main()
