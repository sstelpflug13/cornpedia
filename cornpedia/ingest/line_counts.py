"""Corrections that make each line's patented progeny and patented hybrids right.

``data/curated/same_line.csv`` lists records that are one line under two names. ``kind``
is "alias" when both names are real (a patent name and a certificate name) and "misread"
when the second is a scanning error, such as the letter O for a zero.

``data/curated/pedigree_corrections.csv`` replaces parents on file that the patent
contradicts. ``was`` must match what is on file, so a correction is applied only once.

``data/curated/hybrid_parents.csv`` adds or corrects the parents of patented hybrids.

``data/curated/hybrid_certificates.csv`` lists certificates issued for a hybrid whose
name was filed as a line. ``line`` is the parent that record really describes.
"""

from __future__ import annotations

import csv
import re
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

from cornpedia.config import DATA
from cornpedia.names import name_key, slugify
from cornpedia.pedigree import parse_pedigree

SAME_LINE = DATA / "curated" / "same_line.csv"
CORRECTIONS = DATA / "curated" / "pedigree_corrections.csv"
HYBRID_PARENTS = DATA / "curated" / "hybrid_parents.csv"
HYBRID_CERTIFICATES = DATA / "curated" / "hybrid_certificates.csv"

_PARENT_COLUMNS = (
    ("inbreds", "female_parent_id"), ("inbreds", "male_parent_id"),
    ("hybrids", "female_id"), ("hybrids", "male_id"), ("hybrids", "female2_id"), ("hybrids", "male2_id"),
    ("hybrid_links", "inbred_id"), ("hybrid_links", "other_parent_id"), ("pedigree_edges", "parent_id"),
    ("protection", "inbred_id"), ("traits", "inbred_id"), ("claims", "inbred_id"),
    ("g2f_plots", "female_id"), ("g2f_plots", "male_id"),
)


def _read(path: Path) -> List[Dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def read_same_line(path: Path = SAME_LINE) -> List[Dict[str, str]]:
    rows = _read(path)
    dropped = [name_key(r["other"]) for r in rows]
    if len(set(dropped)) != len(dropped):
        raise ValueError("a name is merged twice")
    for row in rows:
        if row["kind"] not in ("alias", "misread") or not row["basis"]:
            raise ValueError("unusable row: {}".format(row))
        if name_key(row["keep"]) in dropped:
            raise ValueError("a line is both kept and merged: {}".format(row))
    return rows


def read_corrections(path: Path = CORRECTIONS) -> List[Dict[str, str]]:
    rows = _read(path)
    for row in rows:
        parsed = parse_pedigree(row["pedigree"])
        if not row["patent"].isdigit() or not parsed.ok or row["pedigree"] == row["was"]:
            raise ValueError("unusable row: {}".format(row))
    return rows


def _id(conn: sqlite3.Connection, name: str) -> Optional[int]:
    row = conn.execute("SELECT id FROM inbreds WHERE canonical_name=?", (name_key(name),)).fetchone()
    return int(row[0]) if row else None


def _drop_repeats(conn: sqlite3.Connection, keep: int, other: int) -> None:
    """Remove the second copy of a certificate, patent or measurement that both records hold."""
    for theirs in conn.execute(
        "SELECT * FROM protection WHERE inbred_id=? AND IFNULL(number,'') != ''", (other,)
    ).fetchall():
        ours = conn.execute(
            "SELECT * FROM protection WHERE inbred_id=? AND kind=? AND number=?",
            (keep, theirs["kind"], theirs["number"]),
        ).fetchone()
        if ours is None:
            continue
        for column in ours.keys():
            if ours[column] in (None, "") and theirs[column] not in (None, ""):
                conn.execute("UPDATE protection SET {}=? WHERE id=?".format(column), (theirs[column], ours["id"]))
        conn.execute("UPDATE claims SET protection_id=? WHERE protection_id=?", (ours["id"], theirs["id"]))
        conn.execute("DELETE FROM protection WHERE id=?", (theirs["id"],))
    conn.execute(
        """DELETE FROM traits WHERE inbred_id=? AND EXISTS (
               SELECT 1 FROM traits k WHERE k.inbred_id=? AND k.trait_code=traits.trait_code
               AND k.source_ref=traits.source_ref AND k.value_num IS traits.value_num
               AND k.value_text IS traits.value_text AND k.environment IS traits.environment)""",
        (other, keep),
    )


def _merge(conn: sqlite3.Connection, keep: int, other: int) -> None:
    kept, gone = (
        conn.execute("SELECT * FROM inbreds WHERE id=?", (i,)).fetchone() for i in (keep, other)
    )
    # The kept line's own pedigree stands. The other's is used only where there is none.
    if kept["pedigree_raw"] or conn.execute(
        "SELECT 1 FROM pedigree_edges WHERE child_id=?", (keep,)
    ).fetchone():
        conn.execute("DELETE FROM pedigree_edges WHERE child_id=?", (other,))
    else:
        conn.execute("UPDATE pedigree_edges SET child_id=? WHERE child_id=?", (keep, other))
        conn.execute(
            "UPDATE inbreds SET pedigree_raw=?, pedigree_parse_ok=?, female_parent_id=?, male_parent_id=? WHERE id=?",
            (gone["pedigree_raw"], gone["pedigree_parse_ok"], gone["female_parent_id"], gone["male_parent_id"], keep),
        )
    _drop_repeats(conn, keep, other)
    for table, column in _PARENT_COLUMNS:
        conn.execute("UPDATE {0} SET {1}=? WHERE {1}=?".format(table, column), (keep, other))
    conn.execute(
        "INSERT OR IGNORE INTO aliases (inbred_id, alias, alias_key, source_id) "
        "SELECT ?, alias, alias_key, source_id FROM aliases WHERE inbred_id=?", (keep, other),
    )
    conn.execute(
        "INSERT OR IGNORE INTO aliases (inbred_id, alias, alias_key) VALUES (?,?,?)",
        (keep, gone["display_name"], gone["canonical_name"]),
    )
    conn.execute("DELETE FROM aliases WHERE inbred_id=?", (other,))
    conn.execute("DELETE FROM founder_contributions WHERE inbred_id=? OR founder_id=?", (other, other))
    conn.execute("DELETE FROM complementarity WHERE inbred_id=? OR partner_id=?", (other, other))
    conn.execute(
        "UPDATE provenance SET entity_id=? WHERE entity_type IN ('inbred','inbreds') AND entity_id=?", (keep, other)
    )
    for column in ("heterotic_group", "heterotic_primary", "germplasm_origin", "maturity_raw", "maturity_rm", "usage"):
        if kept[column] in (None, "") and gone[column] not in (None, ""):
            conn.execute("UPDATE inbreds SET {}=? WHERE id=?".format(column), (gone[column], keep))
    conn.execute("UPDATE inbreds SET g2f_typed=MAX(g2f_typed, ?) WHERE id=?", (gone["g2f_typed"], keep))
    conn.execute("DELETE FROM inbreds WHERE id=?", (other,))


def _respell(conn: sqlite3.Connection, keep: int, wrong: str, right: str) -> None:
    """Put the right name where a misread one is still printed."""
    token = re.compile(r"(?<![A-Za-z0-9-]){}(?![A-Za-z0-9-])".format(re.escape(wrong)))
    for table, column, where in (
        ("inbreds", "pedigree_raw", "id IN (SELECT child_id FROM pedigree_edges WHERE parent_id=:k)"),
        ("pedigree_edges", "parent_name", "parent_id=:k"),
        ("pedigree_edges", "raw_token", "parent_id=:k"),
        ("hybrids", "pedigree_raw", ":k IN (female_id, male_id, female2_id, male2_id)"),
        ("hybrids", "female_name", "female_id=:k"),
        ("hybrids", "male_name", "male_id=:k"),
        ("hybrid_links", "other_parent_name", "other_parent_id=:k"),
    ):
        for rid, text in conn.execute(
            "SELECT id, {} FROM {} WHERE {}".format(column, table, where), {"k": keep}
        ).fetchall():
            if text and token.search(text):
                conn.execute("UPDATE {} SET {}=? WHERE id=?".format(table, column), (token.sub(right, text), rid))


def refile_hybrid_certificates(conn: sqlite3.Connection) -> int:
    """Move a hybrid's certificate off its parents, and give the parent filed under its name its own."""
    changed = 0
    for row in _read(HYBRID_CERTIFICATES):
        hybrid = conn.execute("SELECT id FROM hybrids WHERE name=?", (row["hybrid"],)).fetchone()
        filed, line = _id(conn, row["filed_as"]), _id(conn, row["line"])
        if hybrid is None:
            raise ValueError("hybrid not on file: {}".format(row))
        if filed is not None:
            if line is not None:
                _merge(conn, filed, line)
            conn.execute(
                "UPDATE inbreds SET canonical_name=?, display_name=?, slug=?, other_id=NULL WHERE id=?",
                (name_key(row["line"]), row["line"], slugify(row["line"]), filed),
            )
            conn.execute(
                "DELETE FROM aliases WHERE inbred_id=? AND alias_key IN (?,?)",
                (filed, name_key(row["filed_as"]), name_key(row["hybrid"])),
            )
            conn.execute(
                "UPDATE hybrid_links SET other_parent_name=? WHERE other_parent_id=?", (row["line"], filed)
            )
            changed += 1
        held = [r[0] for r in conn.execute(
            "SELECT id FROM protection WHERE kind='pvp' AND number=? AND inbred_id IS NOT NULL ORDER BY id",
            (row["certificate"],),
        )]
        if held:
            conn.execute("UPDATE protection SET inbred_id=NULL, hybrid_id=? WHERE id=?", (hybrid[0], held[0]))
            conn.executemany("DELETE FROM protection WHERE id=?", [(i,) for i in held[1:]])
        conn.execute(
            "DELETE FROM traits WHERE inbred_id IS NOT NULL AND source_ref=?", ("PVP" + row["certificate"],)
        )
    return changed


def merge_same_lines(conn: sqlite3.Connection, rows: Optional[List[Dict[str, str]]] = None) -> int:
    """Join records that are one line. The kept record holds the patent and its name."""
    merged = 0
    for row in read_same_line() if rows is None else rows:
        keep, other = _id(conn, row["keep"]), _id(conn, row["other"])
        if keep is None or other is None:
            continue
        _merge(conn, keep, other)
        if row["kind"] == "misread":
            _respell(conn, keep, row["other"], row["keep"])
        merged += 1
    return merged


def correct_pedigrees(
    conn: sqlite3.Connection, catalog, attach, source_id: int, rows: Optional[List[Dict[str, str]]] = None
) -> int:
    changed = 0
    for row in read_corrections() if rows is None else rows:
        line = conn.execute(
            "SELECT id FROM inbreds WHERE canonical_name=? AND pedigree_raw=?",
            (name_key(row["line"]), row["was"]),
        ).fetchone()
        if line:
            conn.execute("DELETE FROM pedigree_edges WHERE child_id=?", (line["id"],))
            attach(catalog, line["id"], row["pedigree"], source_id)
            changed += 1
    return changed


def set_hybrid_parents(
    conn: sqlite3.Connection, catalog, source_id: int, rows: Optional[List[Dict[str, str]]] = None
) -> int:
    changed = 0
    for row in _read(HYBRID_PARENTS) if rows is None else rows:
        pedigree = "{} / {}".format(row["female"], row["male"])
        found = conn.execute(
            "SELECT id FROM hybrids WHERE patent_no=? AND name_key=? AND IFNULL(pedigree_raw,'')!=?",
            (row["patent"], name_key(row["hybrid"]), pedigree),
        ).fetchone()
        if found:
            female, male = (catalog.ensure(row[s], is_stub=1, source_id=source_id) for s in ("female", "male"))
            conn.execute(
                "UPDATE hybrids SET pedigree_raw=?, female_id=?, male_id=?, female2_id=NULL, male2_id=NULL, "
                "female_name=?, male_name=? WHERE id=?",
                (pedigree, female, male, row["female"], row["male"], found["id"]),
            )
            changed += 1
    return changed


def rebuild_hybrid_links(conn: sqlite3.Connection) -> Dict[str, int]:
    """One link for each parent of each hybrid, taken from the hybrid's patent.

    A name with no patent of its own is kept as a named hybrid. Where its two parents are
    those of exactly one patented hybrid, it is that hybrid's other name and points to it.
    """
    g2f = conn.execute("SELECT id FROM sources WHERE code='g2f'").fetchone()
    old = conn.execute(
        "SELECT * FROM hybrid_links WHERE IFNULL(source_id,-1)!=? ORDER BY id", (g2f["id"] if g2f else -1,)
    ).fetchall()
    hybrids = {
        r["id"]: ([i for i in (r["female_id"], r["female2_id"]) if i], [i for i in (r["male_id"], r["male2_id"]) if i], r)
        for r in conn.execute("SELECT * FROM hybrids")
    }
    by_key = {r["name_key"]: hid for hid, (_, _, r) in hybrids.items()}
    crosses = defaultdict(list)
    for hid, (female, male, _) in hybrids.items():
        if len(female) == len(male) == 1:
            crosses[frozenset(female + male)].append(hid)
    patented_lines = {
        r[0] for r in conn.execute(
            "SELECT a.alias_key FROM aliases a JOIN protection p ON p.inbred_id=a.inbred_id AND p.kind='patent'"
        )
    }
    source, named = {}, {}
    for link in old:
        key = name_key(link["hybrid_name"])
        hid = by_key.get(key)
        if hid:
            source.setdefault((link["inbred_id"], hid), link["source_id"])
            # Parents known only from the hybrid list are kept until a patent gives them.
            if not (hybrids[hid][0] or hybrids[hid][1]):
                named.setdefault((link["inbred_id"], key), dict(link, hybrid_id=hid))
            continue
        # A patented inbred, or a cross written out, is a parent or a progeny and not a hybrid.
        if not key or key in patented_lines or "/" in link["hybrid_name"]:
            continue
        seen = named.setdefault((link["inbred_id"], key), dict(link))
        if not seen["other_parent_id"] and link["other_parent_id"]:
            named[(link["inbred_id"], key)] = dict(link)
    # A named hybrid listed under one parent belongs to the other one too.
    names = dict(conn.execute("SELECT id, display_name FROM inbreds"))
    for (iid, key), link in list(named.items()):
        if link["other_parent_id"]:
            named.setdefault((link["other_parent_id"], key), dict(
                link, inbred_id=link["other_parent_id"], other_parent_id=iid, other_parent_name=names[iid]))
    conn.execute("DELETE FROM hybrid_links WHERE IFNULL(source_id,-1)!=?", (g2f["id"] if g2f else -1,))
    insert = (
        "INSERT INTO hybrid_links (inbred_id, hybrid_id, hybrid_name, other_parent_id, other_parent_name, slot, "
        "source_id) VALUES (?,?,?,?,?,?,?)"
    )
    recent = conn.execute("SELECT id FROM sources WHERE code='uspto_recent'").fetchone()
    for hid, (female, male, row) in hybrids.items():
        for mine, others in ((female, male), (male, female)):
            for iid in dict.fromkeys(mine):
                other = others[0] if others else None
                conn.execute(insert, (
                    iid, hid, row["name"], other, names.get(other), 0,
                    source.get((iid, hid), recent["id"] if recent else None),
                ))
    for (iid, _), link in named.items():
        same = crosses.get(frozenset((iid, link["other_parent_id"])), []) if link["other_parent_id"] else []
        hid = link["hybrid_id"] or (same[0] if len(same) == 1 else None)
        conn.execute(insert, (
            iid, hid, link["hybrid_name"], link["other_parent_id"], link["other_parent_name"], link["slot"],
            link["source_id"],
        ))
    now = conn.execute(
        "SELECT COUNT(*) FROM hybrid_links WHERE IFNULL(source_id,-1)!=?", (g2f["id"] if g2f else -1,)
    ).fetchone()[0]
    return {"before": len(old), "after": now}


def remove_unused_stubs(conn: sqlite3.Connection) -> int:
    """Drop names that stood for a hybrid listed as a line and that nothing points to now."""
    used = " UNION ".join(
        "SELECT {1} FROM {0} WHERE {1} IS NOT NULL".format(table, column) for table, column in _PARENT_COLUMNS
    )
    names = [r[0] for r in conn.execute(
        "SELECT id FROM inbreds WHERE is_stub=1 AND canonical_name IN (SELECT name_key FROM hybrids) "
        "AND id NOT IN ({}) AND id NOT IN (SELECT child_id FROM pedigree_edges)".format(used)
    )]
    for iid in names:
        for sql in ("DELETE FROM aliases WHERE inbred_id=?", "DELETE FROM founder_contributions WHERE inbred_id=?",
                    "DELETE FROM complementarity WHERE inbred_id=?", "DELETE FROM complementarity WHERE partner_id=?",
                    "DELETE FROM inbreds WHERE id=?"):
            conn.execute(sql, (iid,))
    return len(names)
