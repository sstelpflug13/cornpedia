"""Correct trait rows that the patent-text reader stored wrongly.

Each rule below comes from reading the stored excerpts. The rules only look at
the excerpt kept beside each value, so they are safe to run again.

    python -m cornpedia.ingest.trait_repair
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter
from typing import Optional

from cornpedia.config import DB_PATH
from cornpedia.ingest.form_order import undo_form_slip
from cornpedia.ingest.inches import convert_inches
from cornpedia.ingest.sample_sizes import undo_sample_sizes

IN_HYBRIDS = "test hybrids"
FROM_PLANTING = "counted from planting"  # days and heat units, where most sources count from emergence

RATINGS = (
    "goss_wilt", "cln", "eyespot", "southern_rust", "common_rust", "slb", "mdmv", "nlb", "gls",
    "common_smut", "fusarium_ear_rot", "gibberella_ear_rot", "aspergillus_ear_rot", "diplodia",
    "anthracnose", "stewarts_wilt", "ear_rot", "ecb",
)
_LABEL = {
    "eyespot": "eyespot", "gls": "gr[ae]y leaf spot", "slb": "southern leaf blight",
    "nlb": "northern leaf blight", "common_rust": "common rust", "southern_rust": "southern rust",
    "goss_wilt": "go?ss", "anthracnose": "anthracnose", "stewarts_wilt": "stewart",
    "diplodia": "diplodia", "fusarium_ear_rot": "fusarium", "common_smut": "common smut",
}
_EAR_ROTS = (
    ("aspergillus", "aspergillus_ear_rot", "Aspergillus ear rot"),
    ("diplodia", "diplodia", "Diplodia ear rot"),
    ("fusarium", "fusarium_ear_rot", "Fusarium ear rot"),
    ("gibberella", "gibberella_ear_rot", "Gibberella ear rot"),
)
# One capital code and one number: Pioneer's tables of a line's average in test hybrids.
_HYBRID_CELL = re.compile(r"^(YIELD|MST|TSTWTN?|PLTHT|EARHT|GOSWLT|HDSMT|SLFBLT|[A-Z]?RTLPN|STL[LP][PC]N) \| [\d.]+$")
_NOT_LODGED = re.compile(r"^(?:[A-Z]?RTLPN|STLLPN|STLPCN) \|")
_INCHES = re.compile(r"^(?:PLTHT \||EARHT \||PHT INCH|EHT INCH)")
_VALUE_FIRST = re.compile(r"most resistant\)\s*[\])!]\s+\d", re.I)


def _rating_before_label(code: str, excerpt: str) -> Optional[float]:
    """'5 Eyespot (Kabatiella zeae)  4 Gray Leaf Spot': the rating stands before its disease."""
    found = re.search(r"(?<![\d.])([1-9])\s+" + _LABEL.get(code, r"\0"), excerpt, re.I)
    return float(found.group(1)) if found else None


def _repair(row: sqlite3.Row, value_first: set) -> dict:
    """Columns to change, or {'delete': reason}."""
    code, value, text = row["trait_code"], row["value_num"], row["excerpt"] or ""
    if code == "ecb" and "|" not in text:
        return {"delete": "corn borer generation number read as a rating"}
    if code == "stay_green" and (value == 65 or "STGRP" in text):
        return {"delete": "days after flowering read as a stay-green score"}
    if code in ("days_to_pollen", "days_to_silk") and text.upper().startswith("GDU"):
        return {"delete": "heat units read as days"}
    if _NOT_LODGED.match(text):
        return {"delete": "share of plants NOT lodged read as lodging"}
    if code == "yield" and re.search(r"Yield\s+75\s+100\s+125", text):
        return {"delete": "axis labels read as a yield"}
    if code == "mdmv" and "MCMV" in text:
        return {"delete": "second copy of the lethal necrosis rating"}

    change = {}
    if code == "fusarium_ear_rot" and text.lower().startswith("gibber"):
        if "stalk" in text.lower():
            return {"delete": "stalk rot read as an ear rot"}
        code = "gibberella_ear_rot"
        change.update(trait_code=code, trait_name="Gibberella ear rot")
    if code == "ear_rot":
        # The label read is the last ear rot named before the value.
        before = re.split(r"ear\s*(?:and kernel\s*)?rot[^)]*\)?\s+%s\b" % re.escape("%g" % value), text, flags=re.I)[0]
        named = [(before.lower().rfind(key), new, name) for key, new, name in _EAR_ROTS]
        tail = re.search(r"(\w+)\s*$", before)
        if tail and len(before) < 12 and "gillus".startswith(tail.group(1).lower()[-6:]):
            named.append((len(before), _EAR_ROTS[0][1], _EAR_ROTS[0][2]))
        at, new, name = max(named)
        if at < 0:
            return {"delete": "ear rot with no disease named"}
        code = new
        change.update(trait_code=new, trait_name=name, unit="score")
    if row["source_ref"] in value_first and code in _LABEL and not re.search(r"\):\s*\d", text):
        rating = _rating_before_label(code, text)
        if rating is None:
            return {"delete": "rating printed before its disease, original not kept"}
        if rating != value:
            change.update(value_num=rating, value_text="%g" % rating)
            value = rating
    if code in RATINGS and not 1 <= value <= 9:
        return {"delete": "outside the 1 to 9 scale"}
    if _INCHES.match(text):
        printed = float(re.search(r"\|\s*([\d.]+)", text).group(1))
        if value == printed:
            change.update(value_num=round(value * 2.54, 1), unit="cm")
    if code in ("kernel_rows", "kernel_width", "kernel_thickness") and row["unit"] == "%":
        change["unit"] = "count" if code == "kernel_rows" else "mm"
    if code == "head_smut" and row["trait_name"] == "Head smut" and value > 9:
        change["trait_name"] = "Plants free of head smut"
    hybrid_yield = code == "yield" and value > 125 and "ABS" not in text
    if (_HYBRID_CELL.match(text) or hybrid_yield) and row["environment"] != IN_HYBRIDS:
        change["environment"] = IN_HYBRIDS
    return change


def repair_traits(conn: sqlite3.Connection) -> Counter:
    """Apply every rule once. Returns how many rows each kind of fix touched."""
    done = undo_form_slip(conn) + undo_sample_sizes(conn)
    rows = conn.execute(
        """SELECT t.*, i.germplasm_origin FROM traits t JOIN inbreds i ON i.id = t.inbred_id
           WHERE t.source_kind='utility_patent'"""
    ).fetchall()
    # Holden's patents print each rating before its disease. Pioneer's do too, where they copy
    # USDA's form: undo_form_slip has already dealt with those.
    value_first = {
        r["source_ref"] for r in rows
        if r["germplasm_origin"] == "Holden" or _VALUE_FIRST.search(r["excerpt"] or "")
    }
    for row in rows:
        change = _repair(row, value_first)
        reason = change.pop("delete", None)
        if reason:
            conn.execute("DELETE FROM traits WHERE id=?", (row["id"],))
            done["removed: " + reason] += 1
        elif change:
            conn.execute(
                "UPDATE traits SET {} WHERE id=?".format(", ".join(k + "=?" for k in change)),
                (*change.values(), row["id"]),
            )
            done["changed: " + ", ".join(sorted(change))] += 1
    done += convert_inches(conn)
    conn.commit()
    return done


if __name__ == "__main__":
    connection = sqlite3.connect(str(DB_PATH))
    for what, count in repair_traits(connection).most_common():
        print("{:6,}  {}".format(count, what))
