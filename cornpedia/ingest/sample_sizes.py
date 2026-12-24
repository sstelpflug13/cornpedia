"""Undo rows where the number of plants measured was stored as the measurement.

Two families of patents print the sample size beside the average:

* Zeneca and Garst, 1996 to 2002: "EAR HEIGHT (CM) 15 46.40 8.36", sample size first. The
  average is still in the excerpt, so it is put back.
* Pioneer, 2013 to 2018: "Ear Height (Average in cm) | 71.5" and, on another row,
  "Ear Height (No Sampled) | 20". The average is on file already, so the other row goes.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict

_LABEL = {
    "plant_height": r"plant height", "ear_height": r"ear height", "ear_length": r"ear length",
    "internode_length": r"ear internode", "tassel_length": r"tassel length",
    "tassel_branches": r"tassel branches", "kernel_rows": r"kernel rows", "shank_length": r"shank length",
    "kernel_length": r"kernel length", "kernel_width": r"kernel width", "kernel_thickness": r"kernel thickness",
    "kernel_weight_100": r"100 kernels", "ear_diameter": r"ear diameter", "cob_diameter": r"cob diameter",
    "ear_weight": r"ear weight", "leaf_length": r"leaf", "leaf_width": r"leaf",
    "tillers_per_plant": r"tillers? per plants?", "kernels_per_row": r"kernels per row",
    "tassel_spike_length": r"spike length", "tassel_peduncle_length": r"peduncle length", "husk_extension": r"husk ext",
}
_COUNTED = re.compile(r"\((?:No\.? Sampled|Number)\b", re.I)
_PLAIN_COUNT = re.compile(r"[A-Z][a-z][^|\d]*[\s|]+(\d{1,2})\s*")
# "PHTD5 | 99 | 100 | 100 | 101": hybrids of the line as a percentage of a check, not centimetres
_PERCENT_ROW = re.compile(r"\s*[A-Z0-9]{4,8}(?:\s*\|\s*\d{2,3}){5,}")


def average_after(code: str, value: float, excerpt: str):
    """The average that follows a sample size of ``value`` right behind the trait's label, or None."""
    if value != int(value) or code not in _LABEL:
        return None
    found = re.search(
        _LABEL[code] + r"[^\d|]{0,14}[\s|]*(?:Avg[\s|]+)?" + str(int(value)) + r"[\s|]+(\d+\.\d+)", excerpt, re.I)
    return float(found.group(1)) if found else None


def undo_sample_sizes(conn: sqlite3.Connection) -> Counter:
    done: Counter = Counter()
    rows = conn.execute(
        """SELECT id, inbred_id, trait_code, value_num, excerpt, source_ref FROM traits
           WHERE source_kind = 'utility_patent' AND value_num IS NOT NULL AND excerpt IS NOT NULL""").fetchall()
    sizes, together = defaultdict(set), defaultdict(list)
    for row_id, iid, code, value, text, ref in rows:
        together[iid, ref, code].append((row_id, value, text))
        if average_after(code, value, text) is not None:
            sizes[ref, value].add(code)
    averaged = {ref for *_, text, ref in rows if "(Average" in text}
    drop = []
    for row_id, iid, code, value, text, ref in rows:
        if len(sizes.get((ref, value), ())) >= 3 and average_after(code, value, text) is not None:
            average = average_after(code, value, text)
            conn.execute("UPDATE traits SET value_num = ?, value_text = ? WHERE id = ?", (average, f"{average:g}", row_id))
            done["changed: sample size to the average beside it"] += 1
        elif code == "plant_height" and _PERCENT_ROW.match(text):
            drop.append((row_id, "percentage of a check read as a height"))
        elif ref in averaged and code in _LABEL and "(Average" not in text:
            others = [t for i, _, t in together[iid, ref, code] if i != row_id]
            plain = _PLAIN_COUNT.fullmatch(text)
            if _COUNTED.search(text) or plain and float(plain.group(1)) == value and others:
                drop.append((row_id, "sample size read as a measurement"))
            elif code == "tassel_branches" and "Primary" not in text and any("Primary" in t for t in others):
                drop.append((row_id, "secondary tassel branches"))
        elif ref in averaged and code == "tassel_branches" and "Primary" not in text and any(
                "Primary" in t for i, _, t in together[iid, ref, code] if i != row_id):
            drop.append((row_id, "secondary tassel branches"))
    for row_id, reason in drop:
        conn.execute("DELETE FROM traits WHERE id = ?", (row_id,))
        done["removed: " + reason] += 1
    return done
