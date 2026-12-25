"""Plant and ear heights that a patent gives in inches but that were stored as centimetres.

Found by the PVP certificates: PH12W5 stands 89.0 tall in its patent and 227.4 cm on its
certificate, 2.54 times as much. An adult corn inbred under 105 cm is almost always one of these.

* Pioneer's forms ("Plant Height (to tassel tip)"), patents that say "inches", and any patent
  whose height is confirmed by a certificate are converted, ear height along with plant height.
* For the rest nothing proves the unit, so the numbers stay but are marked and left out of
  rankings.
* "PLTHT" in a table of trials is a hybrid's height, in inches as well.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict

from cornpedia.ingest.marks import UNIT_UNCLEAR

CM = 2.54
_LABEL = re.compile(r"(plant|ear) (?:height|ht)", re.I)
_TRIAL = re.compile(r"\bPLTHT\s+[\d.]+\s+S", re.I)


def convert_inches(conn: sqlite3.Connection) -> Counter:
    done: Counter = Counter()
    certified = defaultdict(list)
    patents = defaultdict(list)
    for row_id, iid, code, value, unit, env, kind, ref, text in conn.execute(
            """SELECT id, inbred_id, trait_code, value_num, unit, environment, source_kind, source_ref, excerpt FROM traits
               WHERE trait_code IN ('plant_height', 'ear_height') AND value_num IS NOT NULL""").fetchall():
        if kind == "pvp" and env is None:
            certified[iid, code].append(value)
        elif kind == "utility_patent" and env in (None, UNIT_UNCLEAR) and unit == "cm":
            patents[iid, ref].append((row_id, code, value, text or "", env))
    pioneer = {i for (i,) in conn.execute("SELECT id FROM inbreds WHERE germplasm_origin = 'Pioneer'")}

    for (iid, _ref), rows in patents.items():
        for row_id, code, value, text, _env in rows:
            if code == "plant_height" and value < 135 and _TRIAL.search(text):
                conn.execute("UPDATE traits SET value_num = ?, value_text = ?, environment = 'test hybrids' WHERE id = ?",
                             (round(value * CM, 1), f"{value * CM:.1f}", row_id))
                done["hybrid height in inches moved to test hybrids, in cm"] += 1
        rows = [r for r in rows if _LABEL.search(r[3]) and not _TRIAL.search(r[3])]
        plants = [r for r in rows if r[1] == "plant_height"]
        if not plants or max(r[2] for r in plants) >= 105:
            continue
        said = any(re.search(r"\binch(?:es)?\b|\(in\.?\)", r[3], re.I) for r in plants)
        proven = any(2.3 < c / r[2] < 2.8 for r in plants for c in certified[iid, "plant_height"])
        form = iid in pioneer and any("to tassel tip" in r[3] for r in plants)
        for row_id, _code, value, text, env in rows:
            if said or proven or form:
                conn.execute("UPDATE traits SET value_num = ?, value_text = ?, environment = NULL WHERE id = ?",
                             (round(value * CM, 1), f"{value * CM:.1f}", row_id))
                done["height in inches converted to cm"] += 1
            elif env is None and "%g" % value in text:  # else it was converted already
                conn.execute("UPDATE traits SET environment = ? WHERE id = ?", (UNIT_UNCLEAR, row_id))
                done["height with an unclear unit marked"] += 1
    return done
