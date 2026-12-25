"""Second round of checks on trait rows read from patent text.

The first round (trait_repair) mends single readings. These rules look at a whole patent at a
time, because most of what was still wrong only shows beside its neighbours:

* DeKalb and Monsanto patents print the line in one table and a hybrid made with it in the next,
  with the same labels. Certificates settle which is which: the first number agrees with the
  certificate in about 7 lines of 10, the second in none for plant height.
* Mycogen patents compare hybrids in inches a page after the line's own height in centimetres.
* Some patents describe up to thirteen lines, and every line had been given every value.

A misread number is removed. A number that is printed but belongs to a hybrid is moved there. A
number nobody could settle stays on file, marked in ``environment``, and is not ranked.

    python -m cornpedia.ingest.trait_checks
"""

from __future__ import annotations

import csv
import re
import sqlite3
from collections import Counter, defaultdict
from typing import Dict, List, Tuple

from cornpedia.config import DB_PATH, ROOT
from cornpedia.ingest.inches import CM, UNIT_UNCLEAR
from cornpedia.ingest.marks import DOUBTFUL, FROM_PLANTING, IN_HYBRIDS, SEVERAL_LINES

SETTLED = ROOT / "data" / "curated" / "trait_checks.csv"

# The label belongs to something else, or the number is part of the label.
MISREAD = (
    ("root_lodging dropped_ears", r"^(?:root lodging|dropped ears) 65\b", "days after flowering read as a percentage"),
    ("root_lodging stalk_lodging", r"% NOT ABS", "share of plants NOT lodged read as lodging"),
    ("husk_extension", r"(?!.*\bin cm\b)(?=.*(?:short|exposed|at harvest))", "husk code read as centimetres"),
    ("moisture", r"^(?:Yield/Moisture|Tons ?/ ?Moisture|Tons @)", "a ratio read as moisture"),
    ("moisture", r"From \d+% silk to harvest", "days to harvest read as moisture"),
    ("yield", r"^(?:Yield \+|Starch Yield)|yield 75 100 125|YIELD bu/a 56 #ABS Mean", "not a yield"),
    ("tassel_branches", r"(?i)secondary tassel branches|^tassel branches \(number\) 0\s*$", "a range or the side branches read as a count"),
    ("tassel_branches", r"Number of primary tassel branches 25|Branch Number--Number of primary", "definition read as a value"),
    ("tillers_per_plant", r"^Tillers \(Rating\)", "a rating read as a count"),
    ("leaf_length", r"^Flag Leaf", "flag leaf read as the ear leaf"),
    ("ear_length", r"EAR LENGTH \d+-\d+ in\.", "a range read as one length"),
    ("stay_green", r"^HYBRID N ESTAND", "a hybrid table's header row"),
)
_MISREAD = [(codes.split(), re.compile(pattern), why) for codes, pattern, why in MISREAD]

# Patents whose only table describes other lines, read page by page: the Bt11 field corn lines sit
# in patents that tabulate the sweet corn line R327H and its sisters, and 366C beside 291B.
NOT_THEIRS = {
    ("US6573438", "2044BT"), ("US6437223", "2070BT"), ("US6329575", "2227BT"), ("US6399860", "2184Bt"),
    ("US6222104", "NP948"), ("US7041884", "366C"),
}

HYBRID_ROWS = ("moisture", "test_weight", "root_lodging", "stalk_lodging", "dropped_ears")
TWO_TABLES = re.compile(r"^(?:Internode Length|Peduncle Length|Shank Length|Cob Diameter)")
SAME_LABEL = ("plant_height", "ear_height", "internode_length", "cob_diameter", "shank_length", "tassel_peduncle_length",
              "kernel_rows", "kernels_per_row", "tassel_length", "leaf_length", "leaf_width", "ear_length", "ear_diameter")
_SPREAD_LAST = re.compile(r"^([\d.]+) \| (?:([\d.]+) )?(cm|mm) \D+\| ([\d.]+) \| \d+$")
_SPREAD_TEXT = re.compile(r"(?<![\d.])([\d.]+) (cm|mm|gm|g) [A-Z][^\d|]{5,45} ([\d.]+) (\d+)\b")
_FROM_PLANTING = re.compile(r"(?i)from planting|^planting to|^number of days to (?:shedding|silking)(?: from)?\b(?!.*emerg)")
_LOST_MEAN = re.compile(r"\| (\d+)\. \| ([\d.]+) \| \d+$")  # "106." was skipped and its spread taken
_COUNT_FIRST = re.compile(r"\| (?:(Avg|[1-3]) \| )?(\d+) \| ([\d.]+) \| [\d.]+ \| \2 \| [\d.]+ \| [\d.]+ \|")
_TRIAL_CODES = re.compile(r"\b(EARHT|PLTHT|MST|TSTWTN?)(?: \|)? ([\d.]+)(?= [A-Z]{4,}| \||$)")
_TRIAL_CODE = {"ear_height": "EARHT", "plant_height": "PLTHT", "moisture": "MST", "test_weight": "TSTWT"}
# What a corn line can measure, with room to spare.
POSSIBLE = {
    "plant_height": (90, 330), "ear_height": (15, 170), "ear_length": (7, 28), "ear_diameter": (2.4, 6.2),
    "cob_diameter": (1.4, 4.2), "kernel_weight_100": (10, 55), "ear_weight": (25, 310), "kernel_rows": (8, 28),
    "kernels_per_row": (8, 50), "leaf_length": (35, 125), "leaf_width": (4, 14), "tassel_branches": (0, 36),
    "dropped_ears": (0, 100), "shank_length": (1.5, 40),
}


class Row:
    """One trait row as it stands, with the edits made to it."""

    def __init__(self, record: sqlite3.Row):
        self.id, self.line, self.ref, self.code = (record[k] for k in ("id", "inbred_id", "source_ref", "trait_code"))
        self.kind = record["source_kind"]
        self.value, self.unit, self.environment = record["value_num"], record["unit"], record["environment"]
        self.text = re.sub(r"\s+", " ", record["excerpt"] or "").strip()
        self.label = self.text.split(" | ")[0]
        self.numbers = len(re.findall(r"\| *[\d.]+", self.text))
        self.changes: Dict[str, object] = {}
        self.why = ""

    @property
    def open(self) -> bool:
        return self.environment is None and not self.why

    def set(self, why: str, **changes) -> None:
        self.why = why
        self.changes.update(changes)
        self.environment = changes.get("environment", self.environment)
        self.value = changes.get("value_num", self.value)

    def to_cm(self) -> dict:
        """The printed inches as centimetres. Safe to repeat: a value already converted is left."""
        printed = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", self.text)]
        if self.unit == "in" or self.value in printed or self.environment == UNIT_UNCLEAR:
            return {"value_num": round(self.value * CM, 1), "value_text": f"{self.value * CM:.1f}", "unit": "cm"}
        return {}


def count_start(row: Row) -> None:
    if row.code.startswith(("days_to_", "gdu_")) and row.open and _FROM_PLANTING.search(row.text):
        row.set("days counted from planting marked", environment=FROM_PLANTING)


def one_row(row: Row) -> None:
    for codes, pattern, why in _MISREAD:
        if row.code in codes and pattern.search(row.text):
            row.set("removed: " + why, delete=True)
            return
    spread = _SPREAD_LAST.match(row.text)
    if spread and row.open:
        mean = float(spread.group(2) or spread.group(1))
        value = round(mean / 10, 2) if spread.group(3) == "mm" and row.unit == "cm" else mean
        if value != row.value:
            row.set("standard deviation read as the value", value_num=value, value_text="%g" % value)
    for mean, unit, spread, _count in _SPREAD_TEXT.findall(row.text) if row.open and row.code == "shank_length" else ():
        shrink = 10 if unit == "mm" and row.unit == "cm" else 1
        if row.label == row.text and abs(float(spread) / shrink - row.value) < 0.006 and float(mean) > float(spread):
            value = round(float(mean) / shrink, 2)
            row.set("standard deviation read as the value", value_num=value, value_text="%g" % value)
    lost = _LOST_MEAN.search(row.text)
    if lost and row.open and float(lost.group(2)) == row.value and float(lost.group(1)) > row.value:
        row.set("standard deviation read as the value", value_num=float(lost.group(1)), value_text=lost.group(1))
    counted = _COUNT_FIRST.search(row.text)
    if counted and row.open and row.value in (float(counted.group(2)), float(counted.group(1) or 0) if counted.group(1) != "Avg" else -1):
        if counted.group(1) in ("1", "2", "3"):
            row.set("removed: a single year's row, its average is on file", delete=True)
            return
        value = float(counted.group(3))
        row.set("number of plants read as the value", value_num=value, value_text="%g" % value)
    trial = [v for code, v in _TRIAL_CODES.findall(row.text) if code.startswith(_TRIAL_CODE.get(row.code, "-"))]
    if row.open and len(trial) == 1 and float(trial[0]) in (row.value, round(row.value / CM, 1), round(row.value / CM, 2)):
        inches = row.code in ("plant_height", "ear_height") and float(trial[0]) == row.value and row.value < 135
        row.set("average of test hybrids moved there", environment=IN_HYBRIDS, **(row.to_cm() if inches else {}))
    if row.open and row.text.startswith("PHTD"):
        row.set("a trial column nobody explains, marked", environment=DOUBTFUL)
    count_start(row)
    if row.unit == "in" and row.code in ("plant_height", "ear_height", "ear_length"):
        row.set("inches converted to cm", **row.to_cm())
    if row.open and re.search(r"\bABS \| Mean\b", row.text) and row.code in (*HYBRID_ROWS, "plant_height", "ear_height"):
        row.set("average of test hybrids moved there", environment=IN_HYBRIDS)


def garst_inches(rows: List[Row]) -> None:
    """Checked in the patents of G1505 (85 and 50 in.) and G1105 (62 and 21 in.): the form is in inches."""
    marked = [r for r in rows if r.environment == UNIT_UNCLEAR]
    if not marked:
        return
    for row in marked:
        row.set("inches converted to cm", environment=None, **row.to_cm())
    for row in rows:
        if row.code == "ear_length" and row.open and row.value < 9:
            row.set("inches converted to cm", **row.to_cm())


def two_tables(rows: List[Row]) -> None:
    """The line's table, then its hybrid's, under one set of labels."""
    if not any(TWO_TABLES.match(r.text) for r in rows):
        return
    by_trait = defaultdict(list)
    for row in rows:
        if row.code in SAME_LABEL and row.environment in (None, IN_HYBRIDS):
            by_trait[row.code].append(row)
    for code, found in by_trait.items():
        first, last = found[0], found[-1]
        beside_checks = first.numbers >= 2
        if len(found) == 2 and last.numbers < 2 and last.open and first.environment is None:
            last.set("second table is a hybrid's", environment=IN_HYBRIDS)
        elif len(found) == 3 and beside_checks and found[1].numbers == found[2].numbers == 1:
            for row in found[1:]:
                if row.open:
                    row.set("second table is a hybrid's", environment=IN_HYBRIDS)
        elif len(found) == 1 and first.open and first.numbers < 2 and (
                code == "plant_height" and first.value >= 245 and "Plant Height cm." in first.label
                or code == "ear_height" and first.value >= 95 and "Ear Height cm." in first.label
                or code == "kernels_per_row" and "KERNEL Number Per Row" in first.text):
            first.set("second table is a hybrid's", environment=IN_HYBRIDS)


def hybrid_trials(rows: List[Row]) -> None:
    """Mycogen and Dow: the tables that give yield are trials of hybrids, often in inches."""
    trials = any(r.code == "yield" and r.environment == IN_HYBRIDS for r in rows)
    for row in rows:
        if trials and row.code in HYBRID_ROWS and row.open and row.numbers >= 2:
            row.set("hybrid trial moved to test hybrids", environment=IN_HYBRIDS)
    height = {c: [r for r in rows if r.code == c and r.open] for c in ("plant_height", "ear_height")}
    own = {c: [r.value for r in found if r.numbers < 2] for c, found in height.items()}
    tall = [r for r in height["plant_height"] if r.numbers >= 2]
    ears = [r for r in height["ear_height"] if r.numbers >= 2]
    inches = bool(tall) and all(r.value < 135 and "cm" not in r.label.lower() for r in tall)
    for row in tall + ears:
        beside = own[row.code]
        if inches and "cm" not in row.label.lower():
            if not trials and max(r.value for r in tall) * CM < 215:  # the line itself beside another line
                row.set("inches converted to cm", **row.to_cm())
                continue
            row.set("hybrid height in inches moved to test hybrids, in cm", environment=IN_HYBRIDS, **row.to_cm())
        elif row.value > (1.1 if row.code == "plant_height" else 1.2) * max(beside, default=1000):
            row.set("hybrid trial moved to test hybrids", environment=IN_HYBRIDS)
        elif not beside and row.value > (245 if row.code == "plant_height" else 100):
            row.set("hybrid trial moved to test hybrids", environment=IN_HYBRIDS)


def many_lines(patents: Dict[str, List[Row]]) -> None:
    """Patents on several lines, where nothing kept says which value is whose."""
    for rows in patents.values():
        owners, values = defaultdict(set), Counter()
        for row in rows:
            if row.text:
                owners[row.code, row.text].add(row.line)
            values[row.line, row.code] += row.numbers < 2 and row.environment in (None, IN_HYBRIDS)
        shared = any(len(lines) > 1 for lines in owners.values())
        crowded = max((n for (_, code), n in values.items() if code in ("kernel_rows", "internode_length", "ear_length")), default=0)
        if shared or crowded >= 4:
            for row in rows:
                if row.environment in (None, IN_HYBRIDS):
                    row.set("patent on several lines, value marked", environment=SEVERAL_LINES)


def spread_rows(rows: List[Row]) -> None:
    """Pioneer's 2014-18 patents print a row for the mean and one of the same name for its standard deviation, or for 20 plants."""
    branches = [r for r in rows if r.code == "tassel_branches" and r.open and re.match(r"Number of Primary Tassel Branches \| [\d.]+$", r.text)]
    for row in branches[1:]:
        if row.value < branches[0].value or row.value <= 1:
            row.set("removed: standard deviation read as a second value", delete=True)
    if len(branches) == 1 and branches[0].value == 20:
        branches[0].set("removed: number of plants read as the value", delete=True)


def certificate_row(row: Row) -> None:
    """Rows from the first certificate reader, which took loose "number, label" pairs from anywhere in the text."""
    if row.code == "husk_extension" and re.match(r"(?i)0?\d husk ?extension$|0\.0\d+ husk ?extension", row.text):
        row.set("removed: husk code or P-value read as centimetres", delete=True)
    elif row.open and re.match(r"\d+\.\d{3,} [A-Z]", row.text):
        row.set("a test statistic's decimals, marked", environment=DOUBTFUL)
    elif row.open and re.match(r"\d{1,2} (?:Ear|Shank|Cob) [a-z]+$", row.text):
        row.set("a number from a running sentence, marked", environment=DOUBTFUL)


def believable(code: str, value: float) -> bool:
    low, high = POSSIBLE.get(code, (value, value))
    return low <= value <= high


def settled() -> Dict[Tuple[str, str, str], dict]:
    """(source, line, trait) to what a look at the page said: a corrected value, or a mark. Reasons are in the list."""
    with open(SETTLED, newline="") as f:
        return {(r["source_ref"], r["line"], r["trait"]): r for r in csv.DictReader(f)}


def settled_marks() -> Dict[Tuple[str, str, str], str]:
    return {key: r["mark"] for key, r in settled().items() if r["mark"]}


def check_traits(conn: sqlite3.Connection) -> Counter:
    """Apply every check. Returns how many rows each one touched; a second run touches none."""
    total: Counter = Counter()
    while touched := _one_pass(conn):  # moving one row to the test hybrids can reveal what its neighbours are
        total += touched
    return total


def _one_pass(conn: sqlite3.Connection) -> Counter:
    conn.row_factory = sqlite3.Row
    origin = dict(conn.execute("SELECT id, germplasm_origin FROM inbreds").fetchall())
    patents = defaultdict(list)
    for record in conn.execute("SELECT * FROM traits WHERE source_kind = 'utility_patent' AND value_num IS NOT NULL ORDER BY id"):
        patents[record["source_ref"]].append(Row(record))
    many_lines(patents)
    for rows in patents.values():
        for row in rows:
            if row.environment != SEVERAL_LINES or row.unit == "in":
                one_row(row)
        by_line = defaultdict(list)
        for row in rows:
            if not row.changes.get("delete"):
                by_line[row.line].append(row)
        for line, found in by_line.items():
            company = origin.get(line) or ""
            if "Garst" in company or "Syngenta" in company:
                garst_inches(found)
            if any(name in company for name in ("Mycogen", "Dow")):
                hybrid_trials(found)
            two_tables(found)
            spread_rows(found)
    others = [Row(r) for r in conn.execute("SELECT * FROM traits WHERE source_kind != 'utility_patent' AND value_num IS NOT NULL")]
    names = dict(conn.execute("SELECT id, display_name FROM inbreds").fetchall())
    for row in others:
        if row.kind == "utility_patent_table" and row.open:
            count_start(row)
        elif row.kind == "pvp" and not row.text.startswith("PVP certificate"):
            certificate_row(row)
    looked_up = settled()
    told_apart = {(r.line, r.code) for r in others if r.kind == "utility_patent_table"}
    every = [r for rows in patents.values() for r in rows] + others
    for row in every:
        if row.kind == "utility_patent" and (row.ref, names.get(row.line)) in NOT_THEIRS:
            row.set("removed: the table describes another line", delete=True)
        elif row.environment == SEVERAL_LINES and (row.line, row.code) in told_apart:
            row.set("removed: the line's own table has since been read", delete=True)
    for row in every:
        found = looked_up.get((row.ref, names.get(row.line), row.code), {})
        if found.get("value") and not row.changes.get("delete"):
            value = float(found["value"])
            if (row.value, row.environment) != (value, None) or row.why:
                row.set("looked up and corrected", value_num=value, value_text=found["value"], environment=None)
                row.changes["excerpt"] = f"{found['reason']} [first read as {row.text}]" if "first read as" not in row.text else row.text
            continue
        mark = found.get("mark")
        if row.environment is None and not row.changes.get("delete") and (mark or not believable(row.code, row.value)):
            row.set("looked up, not settled, marked" if mark else "out of any believable range, marked", environment=mark or DOUBTFUL)
    done: Counter = Counter()
    for row in every:
        if not row.why:
            continue
        done[row.why] += 1
        if row.changes.pop("delete", False):
            conn.execute("DELETE FROM traits WHERE id = ?", (row.id,))
        elif row.changes:
            columns = ", ".join(f"{k} = ?" for k in row.changes)
            conn.execute(f"UPDATE traits SET {columns} WHERE id = ?", (*row.changes.values(), row.id))
    conn.commit()
    return done


if __name__ == "__main__":
    connection = sqlite3.connect(str(DB_PATH))
    for what, count in check_traits(connection).most_common():
        print("{:6,}  {}".format(count, what))
