#!/usr/bin/env python3
"""QC pass: drop scrape junk, fix units, remove bad aliases, fold synonym lines.

Idempotent. Prints a before/after report. Does not invent values.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.db import connect  # noqa: E402
from cornpedia.names import name_key  # noqa: E402
from cornpedia.ingest.trait_checks import check_traits  # noqa: E402
from cornpedia.ingest.trait_repair import repair_traits  # noqa: E402
from cornpedia.traits import _PLAUSIBLE  # noqa: E402

# Excerpt tokens that mean the number is n, SD, or a table axis — not a mean.
_META_EXCERPT = re.compile(
    r"(?i)(stdev|std\.?\s*dev|standard deviation|number sampled|"
    r"location/reps|sample size|reps\)|% mn|pct mn|56#)"
)

# Hard deletes by code after meta-excerpt filter.
_ABSURD = {
    "yield": lambda v: v < 20 or v > 350,
    "moisture": lambda v: v < 8 or v > 45,
    "test_weight": lambda v: v < 40 or v > 70,
    "stalk_lodging": lambda v: v < 0 or v > 100,
    "root_lodging": lambda v: v < 0 or v > 100,
    "plant_height": lambda v: v < 40 or v > 400,
    "ear_height": lambda v: v < 15 or v > 250,
    "ear_length": lambda v: v < 5 or v > 40,
    "ear_diameter": lambda v: v < 2 or v > 12,
    "kernel_rows": lambda v: v < 8 or v > 28,
    "kernels_per_row": lambda v: v < 8 or v > 50,
    "days_to_pollen": lambda v: v < 40 or v > 110,
    "days_to_silk": lambda v: v < 40 or v > 110,
    "cob_diameter": lambda v: v < 1.2 or v > 8,  # after mm→cm
    "relative_maturity": lambda v: v < 70 or v > 130,
    "gls": lambda v: v > 20,
}

# Aliases that attach the wrong public line to a different inbred.
_BAD_ALIASES = (
    ("C123", "PI550473"),
    ("C123", "PI 550473"),
    ("PHB47", "B47"),
)

# Explicit same-line folds requested / proven.
_FORCE_MERGE = (
    ("LH123", "LH123HT"),  # user: treat as the same line
)


def _count(conn, sql, params=()) -> int:
    return int(conn.execute(sql, params).fetchone()[0])


def clean_traits(conn) -> dict:
    stats = {}
    before = _count(conn, "SELECT COUNT(*) FROM traits")

    # 1) Metadata numbers: StDev, n, location/reps, 56# yield headers as moisture.
    n = conn.execute(
        """
        DELETE FROM traits WHERE excerpt IS NOT NULL AND (
            excerpt LIKE '%StDev%'
            OR excerpt LIKE '%Std Dev%'
            OR excerpt LIKE '%Std. Dev%'
            OR excerpt LIKE '%standard deviation%'
            OR excerpt LIKE '%Number Sampled%'
            OR excerpt LIKE '%Location/Reps%'
            OR excerpt LIKE '%sample size%'
            OR excerpt LIKE '%SampleSize%'
            OR excerpt LIKE '%56#%'
        )
        """
    ).rowcount
    stats["deleted_meta_excerpt"] = n

    # 2) mm stored in cm columns (cob / ear diameter).
    n = conn.execute(
        """
        UPDATE traits SET value_num = value_num / 10.0, unit = 'cm',
            excerpt = printf('%s [qc: mm→cm]', IFNULL(excerpt,''))
        WHERE trait_code IN ('cob_diameter','ear_diameter')
          AND value_num > 12
        """
    ).rowcount
    stats["converted_mm_to_cm"] = n

    # 3) GDU scraped as days_to_pollen.
    rows = conn.execute(
        """
        SELECT id, inbred_id, value_num, excerpt, source_kind, source_ref, source_id
        FROM traits
        WHERE trait_code = 'days_to_pollen'
          AND value_num > 110
        """
    ).fetchall()
    moved = 0
    for r in rows:
        val = float(r["value_num"])
        gdu = val * 10.0 if val < 250 else val
        if 600 <= gdu <= 2200:
            exists = conn.execute(
                """
                SELECT 1 FROM traits
                WHERE inbred_id=? AND trait_code='gdu_pollen'
                  AND ROUND(IFNULL(value_num,0),1)=ROUND(?,1)
                  AND IFNULL(source_ref,'')=IFNULL(?, '')
                """,
                (r["inbred_id"], gdu, r["source_ref"]),
            ).fetchone()
            if not exists:
                conn.execute(
                    """
                    INSERT INTO traits (
                        inbred_id, trait_code, trait_name, value_num, value_text,
                        unit, category, excerpt, confidence, source_kind, source_ref, source_id
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        r["inbred_id"], "gdu_pollen", "GDU to pollen shed", gdu, str(gdu),
                        "GDU", "phenology", (r["excerpt"] or "")[:400],
                        0.6, r["source_kind"], r["source_ref"], r["source_id"],
                    ),
                )
            conn.execute("DELETE FROM traits WHERE id=?", (r["id"],))
            moved += 1
        else:
            conn.execute("DELETE FROM traits WHERE id=?", (r["id"],))
            moved += 1
    stats["reclass_gdu_or_drop"] = moved

    # 4) ERM column is almost entirely Munsell / germ misreads.
    n = conn.execute(
        """
        DELETE FROM traits WHERE trait_code='erm'
          AND (value_num < 70 OR value_num > 130
               OR IFNULL(excerpt,'') LIKE '%Munsell%'
               OR IFNULL(excerpt,'') LIKE '%endosperm%'
               OR IFNULL(excerpt,'') LIKE '%Germ%')
        """
    ).rowcount
    stats["deleted_bogus_erm"] = n

    # 5) Bound / fat-finger deletes.
    deleted = 0
    for code, pred in _ABSURD.items():
        ids = []
        for r in conn.execute(
            "SELECT id, value_num FROM traits WHERE trait_code=? AND value_num IS NOT NULL",
            (code,),
        ):
            if pred(float(r["value_num"])):
                ids.append(int(r["id"]))
        if ids:
            conn.executemany("DELETE FROM traits WHERE id=?", [(i,) for i in ids])
            deleted += len(ids)
    stats["deleted_out_of_bounds"] = deleted

    # 6) Negative / 1000 placeholder yield leftover.
    n = conn.execute("DELETE FROM traits WHERE trait_code='yield' AND value_num<=0").rowcount
    stats["deleted_nonpositive_yield"] = n

    # 7) head_smut mostly % resistance, not 1–9.
    n = conn.execute(
        "UPDATE traits SET unit='%' WHERE trait_code='head_smut' AND value_num>=20 AND IFNULL(unit,'score')='score'"
    ).rowcount
    stats["head_smut_unit_pct"] = n

    # 8) Pioneer PLTHT often inches; leftover as cm makes ear_height > plant_height.
    converted_in = 0
    pairs = conn.execute(
        """
        SELECT ph.id AS pid, eh.id AS eid, ph.value_num AS ph, eh.value_num AS eh
        FROM traits ph
        JOIN traits eh ON eh.inbred_id = ph.inbred_id
          AND eh.trait_code = 'ear_height'
          AND IFNULL(eh.source_ref,'') = IFNULL(ph.source_ref,'')
        WHERE ph.trait_code = 'plant_height'
          AND eh.value_num > ph.value_num
          AND ph.value_num BETWEEN 50 AND 140
        """
    ).fetchall()
    seen_ph, seen_eh = set(), set()
    for r in pairs:
        ph, eh = float(r["ph"]), float(r["eh"])
        if 50 <= eh <= 140:
            if r["pid"] not in seen_ph:
                conn.execute(
                    "UPDATE traits SET value_num=ROUND(value_num*2.54,2), unit='cm', "
                    "excerpt=printf('%s [qc: in→cm]', IFNULL(excerpt,'')) WHERE id=?",
                    (r["pid"],),
                )
                seen_ph.add(r["pid"])
                converted_in += 1
            if r["eid"] not in seen_eh:
                conn.execute(
                    "UPDATE traits SET value_num=ROUND(value_num*2.54,2), unit='cm', "
                    "excerpt=printf('%s [qc: in→cm]', IFNULL(excerpt,'')) WHERE id=?",
                    (r["eid"],),
                )
                seen_eh.add(r["eid"])
                converted_in += 1
        else:
            if r["pid"] not in seen_ph:
                conn.execute(
                    "UPDATE traits SET value_num=ROUND(value_num*2.54,2), unit='cm', "
                    "excerpt=printf('%s [qc: in→cm]', IFNULL(excerpt,'')) WHERE id=?",
                    (r["pid"],),
                )
                seen_ph.add(r["pid"])
                converted_in += 1
    stats["converted_inches_to_cm"] = converted_in

    after = _count(conn, "SELECT COUNT(*) FROM traits")
    stats["traits_before"] = before
    stats["traits_after"] = after
    stats["traits_net"] = after - before
    return stats


def clean_aliases(conn) -> dict:
    n = 0
    for display, alias in _BAD_ALIASES:
        key = name_key(alias)
        row = conn.execute(
            "SELECT id FROM inbreds WHERE display_name=? OR canonical_name=?",
            (display, display),
        ).fetchone()
        if not row or not key:
            continue
        n += conn.execute(
            "DELETE FROM aliases WHERE inbred_id=? AND alias_key=?",
            (int(row["id"]), key),
        ).rowcount
    return {"deleted_bad_aliases": n}


def _inbred_by_name(conn, name: str):
    return conn.execute(
        "SELECT * FROM inbreds WHERE display_name=? OR canonical_name=?",
        (name, name),
    ).fetchone()


def _score_keeper(row) -> tuple:
    return (
        0 if row["is_stub"] else 1,
        int(row["n_commercial_hybrids"] or 0),
        int(row["n_patented_progeny"] or 0),
        1 if row["pedigree_raw"] else 0,
        1 if row["maturity_rm"] else 0,
        -int(row["id"]),
    )


def _retarget(conn, loser: int, keeper: int) -> None:
    # Scalar parent pointers.
    conn.execute("UPDATE inbreds SET female_parent_id=? WHERE female_parent_id=?", (keeper, loser))
    conn.execute("UPDATE inbreds SET male_parent_id=? WHERE male_parent_id=?", (keeper, loser))
    conn.execute("UPDATE hybrids SET female_id=? WHERE female_id=?", (keeper, loser))
    conn.execute("UPDATE hybrids SET male_id=? WHERE male_id=?", (keeper, loser))
    conn.execute("UPDATE hybrids SET female2_id=? WHERE female2_id=?", (keeper, loser))
    conn.execute("UPDATE hybrids SET male2_id=? WHERE male2_id=?", (keeper, loser))
    conn.execute("UPDATE hybrid_links SET inbred_id=? WHERE inbred_id=?", (keeper, loser))
    conn.execute("UPDATE hybrid_links SET other_parent_id=? WHERE other_parent_id=?", (keeper, loser))
    conn.execute("UPDATE pedigree_edges SET child_id=? WHERE child_id=?", (keeper, loser))
    conn.execute("UPDATE pedigree_edges SET parent_id=? WHERE parent_id=?", (keeper, loser))
    conn.execute("UPDATE protection SET inbred_id=? WHERE inbred_id=?", (keeper, loser))
    conn.execute("UPDATE traits SET inbred_id=? WHERE inbred_id=?", (keeper, loser))
    conn.execute("UPDATE claims SET inbred_id=? WHERE inbred_id=?", (keeper, loser))
    conn.execute("UPDATE g2f_plots SET female_id=? WHERE female_id=?", (keeper, loser))
    conn.execute("UPDATE g2f_plots SET male_id=? WHERE male_id=?", (keeper, loser))

    # PK tables: move what does not collide, drop the rest.
    for table, cols in (
        ("founder_contributions", ("inbred_id", "founder_id", "method")),
        ("complementarity", ("inbred_id", "partner_id", "method")),
    ):
        rows = conn.execute(f"SELECT * FROM {table} WHERE inbred_id=?", (loser,)).fetchall()
        for r in rows:
            keys = {c: (keeper if c == "inbred_id" and r[c] == loser else r[c]) for c in r.keys()}
            if table == "founder_contributions" and keys.get("founder_id") == loser:
                keys["founder_id"] = keeper
            if table == "complementarity" and keys.get("partner_id") == loser:
                keys["partner_id"] = keeper
            placeholders = ",".join("?" * len(keys))
            try:
                conn.execute(
                    f"INSERT OR IGNORE INTO {table} ({','.join(keys)}) VALUES ({placeholders})",
                    list(keys.values()),
                )
            except Exception:
                pass
        conn.execute(f"DELETE FROM {table} WHERE inbred_id=?", (loser,))
        if table == "founder_contributions":
            conn.execute("DELETE FROM founder_contributions WHERE founder_id=?", (loser,))
        if table == "complementarity":
            conn.execute("DELETE FROM complementarity WHERE partner_id=?", (loser,))

    # Move aliases onto keeper.
    for r in conn.execute("SELECT alias, alias_key, source_id FROM aliases WHERE inbred_id=?", (loser,)):
        conn.execute(
            """
            INSERT OR IGNORE INTO aliases (inbred_id, alias, alias_key, source_id)
            VALUES (?,?,?,?)
            """,
            (keeper, r["alias"], r["alias_key"], r["source_id"]),
        )
    conn.execute("DELETE FROM aliases WHERE inbred_id=?", (loser,))
    # Keep the folded name as an alias of the keeper.
    loser_row = conn.execute("SELECT display_name FROM inbreds WHERE id=?", (loser,)).fetchone()
    if loser_row:
        key = name_key(loser_row["display_name"])
        if key:
            conn.execute(
                "INSERT OR IGNORE INTO aliases (inbred_id, alias, alias_key) VALUES (?,?,?)",
                (keeper, loser_row["display_name"], key),
            )
    conn.execute(
        "UPDATE inbreds SET is_stub=1, notes=COALESCE(notes||' ','')||? WHERE id=?",
        ("Folded into inbred {} (QC synonym).".format(keeper), loser),
    )


def fold_synonyms(conn) -> dict:
    folded = 0
    skipped = 0

    # Forced pairs first.
    for keep_name, lose_name in _FORCE_MERGE:
        keep = _inbred_by_name(conn, keep_name)
        lose = _inbred_by_name(conn, lose_name)
        if not keep or not lose or keep["id"] == lose["id"]:
            skipped += 1
            continue
        _retarget(conn, int(lose["id"]), int(keep["id"]))
        folded += 1

    # Real+real alias collisions with identical pedigree: keep the richer record.
    keys = [
        r["alias_key"]
        for r in conn.execute(
            """
            SELECT a.alias_key
            FROM aliases a JOIN inbreds i ON i.id=a.inbred_id
            WHERE i.is_stub=0
            GROUP BY a.alias_key
            HAVING COUNT(DISTINCT a.inbred_id) > 1
            """
        )
    ]
    seen_pairs = set()
    for key in keys:
        recs = conn.execute(
            """
            SELECT i.* FROM aliases a JOIN inbreds i ON i.id=a.inbred_id
            WHERE a.alias_key=? AND i.is_stub=0
            """,
            (key,),
        ).fetchall()
        if len(recs) != 2:
            skipped += 1
            continue
        a, b = recs
        pair = tuple(sorted((a["id"], b["id"])))
        if pair in seen_pairs:
            continue
        # Never fold public B47 into Pioneer PHB47 etc. — require same pedigree text.
        def _parts(text):
            return tuple(p.strip() for p in (text or "").replace("×", "/").split("/") if p.strip())

        pa, pb = _parts(a["pedigree_raw"]), _parts(b["pedigree_raw"])
        same_ped = bool(pa) and pa == pb
        reciprocal = bool(pa) and set(pa) == set(pb) and len(pa) == 2
        prefixed = (
            (not a["pedigree_raw"] or not b["pedigree_raw"])
            and (
                a["display_name"].upper().endswith(b["display_name"].upper())
                or b["display_name"].upper().endswith(a["display_name"].upper())
            )
        )
        if not (same_ped or reciprocal or prefixed):
            skipped += 1
            continue
        seen_pairs.add(pair)
        keeper, loser = (a, b) if _score_keeper(a) > _score_keeper(b) else (b, a)
        _retarget(conn, int(loser["id"]), int(keeper["id"]))
        folded += 1

    return {"folded_synonyms": folded, "merge_skipped": skipped}


def report(conn) -> None:
    print("--- post-QC trait bounds ---")
    for code, (lo, hi) in sorted(_PLAUSIBLE.items()):
        n = _count(conn, "SELECT COUNT(*) FROM traits WHERE trait_code=?", (code,))
        if not n:
            continue
        oob = _count(
            conn,
            "SELECT COUNT(*) FROM traits WHERE trait_code=? AND value_num IS NOT NULL AND (value_num<? OR value_num>?)",
            (code, lo, hi),
        )
        if oob:
            print(f"  leftover oob {code}: {oob}/{n}")
    agro = _count(
        conn,
        """
        SELECT COUNT(DISTINCT inbred_id) FROM traits
        WHERE inbred_id IN (SELECT inbred_id FROM protection WHERE kind='patent')
          AND trait_code != 'relative_maturity'
        """,
    )
    pat = _count(
        conn,
        """
        SELECT COUNT(DISTINCT i.id) FROM inbreds i
        JOIN protection p ON p.inbred_id=i.id AND p.kind='patent'
        WHERE i.is_stub=0
        """,
    )
    print(f"patented with agro traits {agro}/{pat}")


def main() -> None:
    conn = connect()
    print("QC cleanup starting")
    t = clean_traits(conn)
    print("trait repair", dict(repair_traits(conn)))
    print("trait checks", dict(check_traits(conn)))
    a = clean_aliases(conn)
    m = fold_synonyms(conn)
    conn.commit()
    for block in (t, a, m):
        for k, v in block.items():
            print(f"  {k}={v}")
    report(conn)
    print("QC cleanup done")


if __name__ == "__main__":
    main()
