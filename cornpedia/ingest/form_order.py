"""Undo a one-row slip in numbers read from USDA's description form.

Pioneer copies the form into its patents. It prints a number before the thing it measures:
"8 Common Rust (Puccinia sorghi) 6 Common Smut (Ustilago maydis)", "15 cm Shank Length 3.19 30".
The first reader took the number after the name, which is the next line's rating or the
standard deviation. The PVP certificates of PH3PR and PHR1J confirm the order.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from typing import Dict, Optional, Union

# The form's lines in order: what is printed, our trait code, its name. No code: not kept.
_FORM = (
    ("anthracnose leaf blight", None, None),
    ("common rust", "common_rust", "Common rust (Puccinia sorghi)"),
    ("common smut", "common_smut", "Common smut (Ustilago maydis)"),
    ("eyespot", "eyespot", "Eyespot (Kabatiella / Aureobasidium)"),
    (r"gr?os+(?:&#39;|['’])?s? wilt", "goss_wilt", "Goss's wilt"),
    ("gr[ae]y leaf spot", "gls", "Gray leaf spot (Cercospora zeae-maydis)"),
    ("helminthosporium leaf spot", None, None),
    ("northern leaf blight", "nlb", "Northern leaf blight (Exserohilum turcicum)"),
    ("southern leaf blight", "slb", "Southern leaf blight (Bipolaris maydis)"),
    ("southern rust", "southern_rust", "Southern rust (Puccinia polysora)"),
    (r"stewart(?:&#39;|['’])?s wilt", "stewarts_wilt", "Stewart's wilt"),
    ("corn lethal necrosis", "cln", "Corn lethal necrosis"),
    ("head smut", "head_smut", "Head smut"),
    ("maize chlorotic dwarf", None, None),
    ("maize dwarf mosaic", "mdmv", "Maize dwarf mosaic virus"),
    ("sorghum downy mildew", None, None),
    ("anthracnose stalk rot", "anthracnose", "Anthracnose stalk rot (Colletotrichum graminicola)"),
    ("diplodia stalk rot", None, None),
    ("aspergillus ear", "aspergillus_ear_rot", "Aspergillus ear rot"),
    ("diplodia ear", "diplodia", "Diplodia ear rot"),
    ("fusarium ea[rt]", "fusarium_ear_rot", "Fusarium ear rot"),
    ("gibberella ear", "gibberella_ear_rot", "Gibberella ear rot"),
)
_NAMES = {code: name for _, code, name in _FORM if code}
_LINE = re.compile("|".join("(?P<l{}>{})".format(i, printed) for i, (printed, _, _) in enumerate(_FORM)), re.I)
_NAME_THEN_NUMBER = re.compile(
    r"(?:sorghi|maydis|zeae|nebraskens[ei]s?|turcicum|polysora|stewartii|flavus|forme|MCMV and MDMV)"
    r"\s*\)?\s*[1-9](?![\d.])", re.I)

_MEASURES = {
    "plant_height": "plant height", "ear_height": "ear height",
    "internode_length": "length of top ear int", "leaf_width": "width of ear node",
    "leaf_length": "length of ear node", "tassel_length": "tassel length",
    "tassel_peduncle_length": "peduncle length", "ear_length": "ear length",
    "ear_diameter": "ear diameter", "ear_weight": "ear weight", "shank_length": "shank length",
    "kernel_length": "kernel length", "kernel_width": "kernel width",
    "kernel_thickness": "kernel thickness", "kernel_weight_100": "weight per 100",
    "cob_diameter": "cob diameter", "tillers_per_plant": "average number of tillers",
    "ears_per_stalk": "average number of ears",
    "root_lodging": "(?:pre|post)-anthesis root lodging",
    "stalk_lodging": "post-anthesis stalk lodging",
}
_COUNTS = {"tillers_per_plant", "ears_per_stalk", "tassel_peduncle_length"}


def _plain(text: Optional[str]) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def ratings_stated(excerpt: str) -> Dict[str, float]:
    """Each rating the excerpt states, read the way the form prints it."""
    text = _plain(excerpt)
    if re.search(r"\(\s*\w+ Race \w+", text):  # columns run together, so the order is unknown
        return {}
    lines = [(int(m.lastgroup[1:]), m.start(), m.end()) for m in _LINE.finditer(text)]
    found = {}
    for at, start, _ in lines:
        code = _FORM[at][1]
        before = re.search(r"(?<!Race )(?<![\w.,])([1-9]) $", text[:start])
        if code and before:
            found[code] = float(before.group(1))
    if lines:
        last, _, end = lines[-1]
        tail = _NAME_THEN_NUMBER.search(text[end - 1:])
        ending = re.search(r"(?<![\d.])([1-9])$", text)
        if tail and ending and last + 1 < len(_FORM) and _FORM[last + 1][1]:
            found.setdefault(_FORM[last + 1][1], float(ending.group(1)))
    return found


def measure_stated(code: str, value: float, excerpt: str) -> Union[float, str, None]:
    """The number printed before a measurement, 'lost' if it was cut off, None if all is well."""
    text = _plain(excerpt)
    if code == "days_to_pollen" and re.search(r"90%% pollen shed\s+0?%g\b" % value, text):
        return "lost"
    if code == "plant_height" and re.search(r"plant height \(to tassel tip\) [\d.]+(?: \d+)?$", text, re.I):
        return "lost"  # a table row kept alone: the number is the next line's ear height
    label = _MEASURES.get(code)
    where = label and re.search(label, text, re.I)
    if not where or re.match(r"[^\d]*[:=]", text[where.end():]):
        return None
    before = re.search(r"(?:(?<![\w.,-])(\d[\d,]*(?:\.\d+)?) ?)?(cm|mm|gm|g|%)?\.? ?$", text[:where.start()])
    number, unit = before.groups()
    if number and code in ("tillers_per_plant", "ears_per_stalk") and "." not in number:
        return None  # the sample size of the line above, in tables that print the name first
    if number and (unit or code in _COUNTS):
        right = float(number.replace(",", ""))
        if code in ("ear_diameter", "cob_diameter") and right > 12:
            right /= 10
        return None if abs(right - value) < 0.006 else right
    return "lost" if unit else None


def _rebuild_ratings(conn: sqlite3.Connection, done: Counter) -> None:
    patents = defaultdict(list)
    codes = (*_NAMES, "ear_rot")
    for row in conn.execute(
        """SELECT t.* FROM traits t JOIN inbreds i ON i.id = t.inbred_id
           WHERE t.source_kind='utility_patent' AND i.germplasm_origin='Pioneer'
             AND t.excerpt NOT LIKE '%|%' AND t.trait_code IN ({}) ORDER BY t.id""".format(",".join("?" * len(codes))),
        codes,
    ).fetchall():
        patents[row["inbred_id"], row["source_ref"]].append(row)
    for rows in patents.values():
        if not any(_NAME_THEN_NUMBER.search(_plain(r["excerpt"])) for r in rows):
            continue
        stated = {}
        for row in rows:
            for code, value in ratings_stated(row["excerpt"]).items():
                stated.setdefault((code, value), row)
        if {(r["trait_code"], r["value_num"]) for r in rows} == set(stated) and len(rows) == len(stated):
            continue
        for (code, value), row in stated.items():
            new = {k: row[k] for k in row.keys() if k != "id"}
            new.update(trait_code=code, trait_name=_NAMES[code], value_num=value, value_text="%g" % value,
                       unit="score")
            conn.execute(
                "INSERT INTO traits ({}) VALUES ({})".format(", ".join(new), ", ".join("?" * len(new))),
                tuple(new.values()),
            )
        conn.executemany("DELETE FROM traits WHERE id=?", [(r["id"],) for r in rows])
        done["ratings removed: number belonged to another line"] += len(rows)
        done["ratings added: number printed before the disease"] += len(stated)


def _correct_measures(conn: sqlite3.Connection, done: Counter) -> None:
    for row in conn.execute(
        """SELECT t.* FROM traits t JOIN inbreds i ON i.id = t.inbred_id
           WHERE t.source_kind='utility_patent' AND i.germplasm_origin='Pioneer'
             AND t.excerpt NOT LIKE '%|%'"""
    ).fetchall():
        right = measure_stated(row["trait_code"], row["value_num"], row["excerpt"])
        if right == "lost":
            conn.execute("DELETE FROM traits WHERE id=?", (row["id"],))
            done["measure removed: spread or next line read as the value"] += 1
        elif right is not None:
            conn.execute("UPDATE traits SET value_num=?, value_text=? WHERE id=?",
                         (right, "%g" % right, row["id"]))
            done["measure corrected: " + row["trait_code"]] += 1


def undo_form_slip(conn: sqlite3.Connection) -> Counter:
    """Correct every affected row. Safe to run again."""
    conn.row_factory = sqlite3.Row
    done = Counter()
    _rebuild_ratings(conn, done)
    _correct_measures(conn, done)
    conn.commit()
    return done
