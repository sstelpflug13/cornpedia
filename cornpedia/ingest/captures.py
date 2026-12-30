"""Curated industry-capture pedigrees that published strings omit.

Three companies (Pioneer/Corteva; Monsanto/Bayer/DeKalb/Holden's;
Syngenta/GH/NK/CIBA) share Pioneer hybrid ancestry once you go far
enough. These edges are explicit, sourced, and conservative on fractions.

Iodent is NSS even when used as a female onto BSSS — that is still
NSS × SS, not a broken heterotic rule.

Rule: a published token ``PXXXX Selection`` (or ``PXXXX plant selection``)
means the female of Pioneer hybrid PXXXX was used as a *direct* parent.
It is not a self of the hybrid (which would be ½ female + ½ unknown male).

Exception: P3737 / P3737 Selection is a self of Pioneer hybrid P3737, so
½ PHG29 (Iodent NSS) + ½ PHG47 (Oh43-type NSS). Do not collapse that token
onto PHG29 alone. P3751 is the sister hybrid, PHP02 × PHG47; a line whose
published pedigree is just ``P3751`` is a self of it.

LH123 = LH123HT, a self of Pioneer 3535 (≈50% Mo17 + 50% Oh43). Treat
LH123 as the Lancaster founder; do not also list LH51 / LH59 / LH185 /
LH38 / H99 as founders — those walk upstream (LH51 ≈ Mo17; LH38 ≈ Oh43E, so it walks to Oh43;
H99 ≈ Oh43; LH59 ≈ ¾ Mo17 + ¼ H99; LH185 = LH59/LH123).

Monsanto tropical sources (PA2121, M37AZ-25, BA208, M3ZN-1, PZ7012) are
one Tropical group. Published Corn Belt cover pedigrees are not walked.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Optional, Tuple

from cornpedia.names import clean_text, display_name, name_key, slugify
from cornpedia.pedigree import parse_pedigree

# Pioneer hybrid number → female inbred. Only curated identities.
PIONEER_HYBRID_FEMALES = {
    "P3180": "PHW52",   # SS; 90DJD28 = FBLL / P3180 Selection
    "P3358": "PHG39",   # SS (G39); RQAA8 = P3358 Selection >2> F133
    "P3394": "PHP38",   # SS; 22DHQ3 = P3394 Selection / FBLL
}

# Self of the published hybrid (both parents), not the female-only rule.
SELF_OF_HYBRID = {"P3737", "P3751", "P3535"}
SELF_OF_HYBRID_MIX = {
    "P3737": "½ PHG29 + ½ PHG47",
    "P3751": "½ PHP02 + ½ PHG47",
    "P3535": "½ Mo17 + ½ Oh43",
}
# Published names that are the same inbred as a founder (do not also hang the
# hybrid self off the alias — that would split the walk 50/50).
IDENTITY_ALIASES = {
    "LH123HT": "LH123",
}


def _self_mix(code: str) -> str:
    return SELF_OF_HYBRID_MIX.get(code, "self of Pioneer {}".format(code))

# ``P3180 Selection``, ``P3358 plant selection``, ``Pioneer 3369 Selection``
_PIONEER_SEL = re.compile(
    r"^(?:Pioneer\s+)?(?P<code>P?\d{3,4}[A-Z]{0,2})\s+(?:plant\s+)?selection$",
    re.I,
)

# (child, parent, role, contribution, note)
LH38_NOTE = (
    "LH38 is close to Oh43E, a relative of Oh43, by public markers (ZeaGBS v2.7: 99.7% alike, "
    "against 91% for Oh43). Its pedigree is walked to Oh43."
)

CAPTURE_EDGES = (
    # P3737 = PHG29 × PHG47 and P3751 = PHP02 × PHG47. PHP02 itself is
    # PHG44 / PHG29, so the two hybrids are easy to confuse.
    ("P3737", "PHG29", "female", 0.5, "Pioneer hybrid P3737; PHG29 is Iodent NSS."),
    ("P3737", "PHG47", "male", 0.5, "Pioneer hybrid P3737; PHG47 is Oh43-type NSS."),
    ("P3751", "PHP02", "female", 0.5, "Pioneer hybrid P3751; PHP02 is Iodent NSS used as female."),
    ("P3751", "PHG47", "male", 0.5, "Pioneer hybrid P3751; PHG47 is Oh43-type NSS."),
    # DeKalb/Monsanto NSS males selfed from the *hybrid* P3737 (not the female)
    ("3IIH6", "P3737", "derived", 1.0, "DeKalb self of Pioneer hybrid P3737 (PHG29 × PHG47)."),
    ("3IIH6WX", "3IIH6", "recurrent", 0.75, "Waxy conversion of 3IIH6."),
    ("01IBH2", "P3737", "derived", 1.0, "DeKalb self of Pioneer hybrid P3737."),
    # Syngenta / NK / Garst males also from the hybrid P3737
    ("899", "P3737", "derived", 1.0, "Syngenta/NK self of Pioneer P3737."),
    ("904", "P3737", "derived", 1.0, "Syngenta/NK self of Pioneer P3737."),
    ("911", "P3737", "derived", 1.0, "Syngenta/NK self of Pioneer P3737."),
    ("912", "P3737", "derived", 1.0, "Syngenta/NK self of Pioneer P3737."),
    ("942", "P3737", "derived", 1.0, "Syngenta/NK self of Pioneer P3737."),
    ("H8404", "P3737", "derived", 1.0, "Syngenta self of Pioneer P3737."),
    ("NP993", "P3737", "derived", 1.0, "Syngenta self of Pioneer P3737."),
    # Hybrid composition only (the Selection token rematch uses the female directly)
    ("P3180", "PHW52", "female", 0.5, "Pioneer hybrid P3180; SS female is PHW52 (curated)."),
    ("P3358", "PHG39", "female", 0.5, "Pioneer hybrid P3358; female is PHG39 (G39)."),
    # US 8,367,899: "3394 is the hybrid formed by the cross between inbreds PHP38 and PHN46."
    ("P3394", "PHP38", "female", 0.5, "Pioneer hybrid P3394 = PHP38 × PHN46 (US 8,367,899); PHP38 is the SS female."),
    ("P3394", "PHN46", "male", 0.5, "Pioneer hybrid P3394 = PHP38 × PHN46 (US 8,367,899); PHN46 is the NSS male."),
    ("3394", "P3394", "derived", 1.0, "The same Pioneer hybrid, written without the P."),
    # Pioneer 3535 = true Lancaster hybrid ≈ Mo17 × Oh43. LH123 is the self.
    ("P3535", "Mo17", "female", 0.5, "Pioneer hybrid P3535; true Lancaster, ~50% Mo17."),
    ("P3535", "Oh43", "male", 0.5, "Pioneer hybrid P3535; true Lancaster, ~50% Oh43."),
    ("LH123", "P3535", "derived", 1.0,
     "LH123 is a self of Pioneer 3535 (≈50% Mo17 + 50% Oh43). Syngenta/Golden Harvest Lancaster founder."),
    ("LH123HT", "LH123", "derived", 1.0, "LH123HT = LH123 (same Holden Lancaster founder)."),
    # Holden recoveries that should not stop the founder walk.
    ("LH51", "Mo17", "derived", 1.0, "LH51 is essentially Mo17 (Holden recovery)."),
    ("LH38", "Oh43", "derived", 1.0, LH38_NOTE),
    ("H99", "Oh43", "derived", 1.0, "H99 is essentially Oh43."),
    ("LH59", "Mo17", "recurrent", 0.75, "LH59 ≈ 75% Mo17 + 25% H99."),
    ("LH59", "H99", "donor", 0.25, "LH59 ≈ 75% Mo17 + 25% H99 (H99 ≈ Oh43)."),
)

# Lines whose whole pedigree is a DeKalb hybrid but which are its female, taken out of the
# hybrid as an inbred and not a self of it (confirmed by the maintainer, 2026-12-24).
# DK623 = FBLL x MM501D is stated in the FBLL patent (US 6,362,403); DK580 = FBLL x MBZA is
# from the seed workbook. (line, hybrid, female, male)
DEKALB_FEMALE_CAPTURES = (
    ("NP2674", "DK580", "FBLL", "MBZA"),
    ("EFX623", "DK623", "FBLL", "MM501D"),
)

# Old codes named only as parents, with the company that bred them (confirmed by the
# maintainer, 2026-12-24).
LINE_OWNERS = {"G3BD2": "Pioneer", "G3RZ1": "Pioneer", "A33GB4": "Pioneer", "A34CB4": "Pioneer"}

# Lines filed in a pool their own pedigree contradicts. The label is Cornpedia's call, which the
# maintainer left to us (2026-12-26). (line, pool, group, primary group, usage, reason)
POOL_CALLS = (
    ("CV931885", "SS", "BSSS", "BSSS", "FEMALE",
     "Pool set by Cornpedia, not stated by the breeder: both parents are Stiff Stalk, and so is "
     "CV565473, bred from the same cross. It was filed as Non-Stiff Stalk."),
    ("1PABC82", "NSS", "Iodent-Unrelated", "Iodent", "MALE",
     "Pool set by Cornpedia, not stated by the breeder: both parents are Non-Stiff Stalk, and so is "
     "1PJQU24, bred from the same cross. It was filed as Stiff Stalk."),
    ("PH91C", "SS", "BSSS-Unrelated", "BSSS", "EITHER MALE OR FEMALE",
     "Pool kept by Cornpedia, not stated by the breeder: most of its recorded ancestry is Non-Stiff "
     "Stalk (PHG47), but its one patented hybrid, 37D03, pairs it with a Non-Stiff Stalk line, PH7BW."),
    ("PHK76", "SS", "BSSS-Lancaster", "BSSS", "EITHER MALE OR FEMALE",
     "Admixed line, used on both sides of hybrids (confirmed by the maintainer, 2026-12-29), so neither "
     "pool alone fits. It stays filed as Stiff Stalk, but counts for neither pool as an ancestor. By markers "
     "(ZeaGBS v2.7), 71% of its genome matches Non-Stiff Stalk founders and 7% Stiff Stalk founders."),
)

# Monsanto-era tropical prefixes. heterotic_primary is always Tropical.
# Finer label lives on heterotic_group. Published Corn Belt pedigrees are covers.
TROPICAL_SOURCES = (
    {
        "name": "PA2121",
        "group": "Amarillo Dentado",
        "origin": "Thailand",
        "usage": "MALE",
        "note": "Monsanto tropical source — Amarillo Dentado from Thailand. "
                "Published 'R134 & Reid Yellow Dent' is a cover pedigree.",
        "cover": True,
        "aliases": (),
    },
    {
        "name": "M37AZ-25",
        "group": "Argentine Tropical",
        "origin": "Argentina",
        "usage": "MALE",
        "note": "Monsanto Argentine tropical source. "
                "Published '78551S derivative' is not used as founder ancestry.",
        "cover": False,
        "aliases": (),
    },
    {
        "name": "BA208",
        "group": "Suwan",
        "origin": "Brazil",
        "usage": "MALE",
        "note": "Monsanto Brazilian tropical source — Suwan.",
        "cover": False,
        "aliases": (),
    },
    {
        "name": "M3ZN-1",
        "group": "Argentine Tropical",
        "origin": "Argentina",
        "usage": "MALE",
        "note": "Monsanto Argentine tropical source. "
                "Published 'B14 Derivative' is a cover pedigree, not BSSS.",
        "cover": False,
        "aliases": (),
    },
    {
        "name": "PZ7012",
        "group": "Suwan",
        "origin": "Thailand",
        "usage": "MALE",
        "note": "Monsanto Suwan male from Thailand (also written P2Z0012). "
                "Distant grandparent of CV093813 (Nichols' most commercialized inbred). "
                "Published 'OH43 derivative' is a cover pedigree.",
        "cover": False,
        "aliases": ("P2Z0012", "P2Z012"),
    },
)

# P3737 was first entered with the parents of its sister hybrid P3751.
_SUPERSEDED_NOTES = (
    ("self of Pioneer P3737 (½ PHP02 + ½ PHG47)", "self of Pioneer P3737 (½ PHG29 + ½ PHG47)"),
    ("self of Pioneer hybrid P3737 (½ PHP02 + ½ PHG47)",
     "self of Pioneer hybrid P3737 (½ PHG29 + ½ PHG47)"),
    ("Self of Pioneer hybrid P3737 (½ PHP02 + ½ PHG47)",
     "Self of Pioneer hybrid P3737 (½ PHG29 + ½ PHG47)"),
    ("Pioneer hybrid P3737 (PHP02 × PHG47)", "Pioneer hybrid P3737 (PHG29 × PHG47)"),
    ("P3737 = self of hybrid ½ PHP02 + ½ PHG47", "P3737 = self of hybrid ½ PHG29 + ½ PHG47"),
    ("Iodent NSS; female of Pioneer P3737.", "Iodent NSS; female of Pioneer P3751."),
)


def pioneer_hybrid_code(token: object) -> Optional[str]:
    """Return PXXXX if token is a Pioneer-hybrid selection phrase, else None."""
    text = clean_text(token)
    if not text:
        return None
    match = _PIONEER_SEL.match(text)
    if not match:
        return None
    code = match.group("code").upper()
    if not code.startswith("P"):
        code = "P" + code
    return code


def resolve_pioneer_selection(token: object) -> Optional[str]:
    """Map a Pioneer-selection token to the inbred that was the direct parent.

    Female-of-hybrid for ordinary PXXXX Selection; P3737 Selection stays P3737
    (self of the hybrid = ½ PHG29 + ½ PHG47).
    """
    code = pioneer_hybrid_code(token)
    if not code:
        return None
    if code in SELF_OF_HYBRID:
        return code
    return PIONEER_HYBRID_FEMALES.get(code)


def _id(conn: sqlite3.Connection, name: str) -> Optional[int]:
    key = name_key(name)
    if not key:
        return None
    row = conn.execute("SELECT id FROM inbreds WHERE canonical_name=?", (key,)).fetchone()
    if row:
        return int(row["id"] if hasattr(row, "keys") else row[0])
    row = conn.execute("SELECT inbred_id FROM aliases WHERE alias_key=?", (key,)).fetchone()
    if row:
        return int(row["inbred_id"] if hasattr(row, "keys") else row[0])
    return None


def _female_of_hybrid(conn: sqlite3.Connection, code: str) -> Optional[Tuple[int, str]]:
    """Resolve Pioneer hybrid female: curated map, then hybrids table, then inbred female_parent.

    P3737 is excluded — it is a self of the hybrid (½ PHG29 + ½ PHG47).
    """
    if code in SELF_OF_HYBRID:
        return None
    curated = PIONEER_HYBRID_FEMALES.get(code)
    if curated:
        fid = _id(conn, curated)
        if fid:
            return fid, curated
    # Exact Pioneer-number hybrid only (never bare 3790 — that collides with later codes).
    key = name_key(code)
    if key:
        row = conn.execute(
            "SELECT female_id, female_name FROM hybrids "
            "WHERE name_key=? AND female_id IS NOT NULL",
            (key,),
        ).fetchone()
        if row:
            name = row["female_name"] if hasattr(row, "keys") else row[1]
            return int(row["female_id"] if hasattr(row, "keys") else row[0]), name or code
    return None


def merge_g39_phg39(conn: sqlite3.Connection) -> None:
    """G39 and PHG39 are the same Pioneer SS female."""
    row = conn.execute(
        "SELECT id, slug, canonical_name, display_name FROM inbreds "
        "WHERE canonical_name IN ('G39','PHG39') OR display_name IN ('G39','PHG39')"
    ).fetchone()
    if not row:
        return
    iid = int(row["id"] if hasattr(row, "keys") else row[0])
    conn.execute(
        "UPDATE inbreds SET display_name='PHG39', canonical_name='PHG39', "
        "other_id=COALESCE(NULLIF(other_id,''), 'G39'), "
        "heterotic_group=COALESCE(heterotic_group,'BSSS'), "
        "heterotic_primary='BSSS', pool='SS', usage=COALESCE(usage,'FEMALE') "
        "WHERE id=?",
        (iid,),
    )
    note = "G39 = PHG39 (Pioneer SS female)."
    conn.execute(
        "UPDATE inbreds SET notes=TRIM(COALESCE(notes,'') || ' ' || ?) "
        "WHERE id=? AND COALESCE(notes,'') NOT LIKE ?",
        (note, iid, "%" + note + "%"),
    )
    # unique slug
    if not conn.execute("SELECT 1 FROM inbreds WHERE slug='phg39' AND id!=?", (iid,)).fetchone():
        conn.execute("UPDATE inbreds SET slug='phg39' WHERE id=?", (iid,))
    for alias in ("PHG39", "G39", "PH G39"):
        key = name_key(alias)
        conn.execute(
            "INSERT OR IGNORE INTO aliases (inbred_id, alias, alias_key) VALUES (?,?,?)",
            (iid, alias, key),
        )


def _insert_edge(
    conn: sqlite3.Connection,
    child_id: int,
    parent_id: int,
    parent_name: str,
    role: str,
    contrib: float,
    source_id: Optional[int],
    note: str,
) -> bool:
    exists = conn.execute(
        "SELECT 1 FROM pedigree_edges WHERE child_id=? AND parent_id=? AND role=?",
        (child_id, parent_id, role),
    ).fetchone()
    if exists:
        return False
    conn.execute(
        """
        INSERT INTO pedigree_edges (
            child_id, parent_id, parent_name, role, contribution, generation,
            source_id, raw_token
        ) VALUES (?,?,?,?,?,1,?,?)
        """,
        (child_id, parent_id, parent_name, role, contrib, source_id, note),
    )
    if role == "female":
        conn.execute(
            "UPDATE inbreds SET female_parent_id=COALESCE(female_parent_id, ?) WHERE id=?",
            (parent_id, child_id),
        )
    if role == "male":
        conn.execute(
            "UPDATE inbreds SET male_parent_id=COALESCE(male_parent_id, ?) WHERE id=?",
            (parent_id, child_id),
        )
    return True


def _alias(conn: sqlite3.Connection, inbred_id: int, alias: str) -> None:
    key = name_key(alias)
    if not key:
        return
    conn.execute(
        "INSERT OR IGNORE INTO aliases (inbred_id, alias, alias_key) VALUES (?,?,?)",
        (inbred_id, alias, key),
    )


def rematch_pioneer_selections(conn: sqlite3.Connection, source_id: Optional[int] = None) -> int:
    """Point every ``PXXXX Selection`` parent token at that hybrid's female.

    Existing contribution/role from the published pedigree are kept — only the
    resolved parent identity changes. Unknown Pioneer hybrids are left as stubs.
    """
    n = 0
    # Undo rematches that used an uncurated / colliding hybrid female.
    for row in conn.execute(
        "SELECT id, child_id, parent_id, parent_name, raw_token FROM pedigree_edges "
        "WHERE raw_token LIKE '%female of Pioneer%'"
    ).fetchall():
        code = pioneer_hybrid_code(row["parent_name"])
        if code and (code in PIONEER_HYBRID_FEMALES or code in SELF_OF_HYBRID):
            continue
        stub = _id(conn, row["parent_name"])
        if stub and int(row["parent_id"] or 0) != stub:
            conn.execute(
                "UPDATE pedigree_edges SET parent_id=?, raw_token=? WHERE id=?",
                (stub, row["parent_name"], row["id"]),
            )
            n += 1
    for row in conn.execute(
        "SELECT e.id FROM pedigree_edges e "
        "JOIN inbreds c ON c.id=e.child_id "
        "WHERE e.role='derived' AND e.raw_token LIKE '%female of Pioneer%' "
        "AND e.raw_token NOT LIKE '%P3180%' AND e.raw_token NOT LIKE '%P3358%' "
        "AND e.raw_token NOT LIKE '%P3394%'"
    ).fetchall():
        conn.execute("DELETE FROM pedigree_edges WHERE id=?", (row["id"],))
        n += 1

    rows = conn.execute(
        "SELECT id, child_id, parent_id, parent_name, role FROM pedigree_edges "
        "WHERE parent_name IS NOT NULL"
    ).fetchall()
    for row in rows:
        token = row["parent_name"]
        code = pioneer_hybrid_code(token)
        if not code:
            continue
        if code in SELF_OF_HYBRID:
            hid = _id(conn, code)
            if hid and int(row["parent_id"] or 0) != hid:
                conn.execute(
                    "UPDATE pedigree_edges SET parent_id=?, raw_token=? WHERE id=?",
                    (
                        hid,
                        "{} → self of Pioneer {} ({})".format(token, code, _self_mix(code)),
                        row["id"],
                    ),
                )
                if row["role"] == "female":
                    conn.execute(
                        "UPDATE inbreds SET female_parent_id=? WHERE id=?",
                        (hid, row["child_id"]),
                    )
                elif row["role"] == "male":
                    conn.execute(
                        "UPDATE inbreds SET male_parent_id=? WHERE id=?",
                        (hid, row["child_id"]),
                    )
                _alias(conn, hid, token)
                n += 1
            continue
        resolved = _female_of_hybrid(conn, code)
        if not resolved:
            continue
        fid, fname = resolved
        if int(row["parent_id"] or 0) == fid:
            continue
        conn.execute(
            "UPDATE pedigree_edges SET parent_id=?, raw_token=? WHERE id=?",
            (
                fid,
                "{} → {} female of Pioneer {}".format(token, fname, code),
                row["id"],
            ),
        )
        if row["role"] == "female":
            conn.execute(
                "UPDATE inbreds SET female_parent_id=? WHERE id=?",
                (fid, row["child_id"]),
            )
        elif row["role"] == "male":
            conn.execute(
                "UPDATE inbreds SET male_parent_id=? WHERE id=?",
                (fid, row["child_id"]),
            )
        _alias(conn, fid, token)
        n += 1

    # Whole pedigree is the selection token: that line's parent *is* the female.
    for row in conn.execute(
        "SELECT id, pedigree_raw FROM inbreds "
        "WHERE pedigree_raw IS NOT NULL AND pedigree_raw != ''"
    ):
        raw = row["pedigree_raw"]
        code = pioneer_hybrid_code(raw)
        if not code:
            continue
        if code in SELF_OF_HYBRID:
            hid = _id(conn, code)
            cid = int(row["id"])
            if hid and hid != cid:
                note = "{} = self of Pioneer {} ({}).".format(raw, code, _self_mix(code))
                if _insert_edge(conn, cid, hid, code, "derived", 1.0, source_id, note):
                    n += 1
                    conn.execute(
                        "UPDATE inbreds SET notes=TRIM(COALESCE(notes,'') || ' ' || ?) WHERE id=?",
                        (note, cid),
                    )
                _alias(conn, hid, raw)
            continue
        resolved = _female_of_hybrid(conn, code)
        if not resolved:
            continue
        fid, fname = resolved
        cid = int(row["id"])
        note = (
            "{} = female of Pioneer {} ({}) used as a direct parent."
        ).format(raw, code, fname)
        if _insert_edge(conn, cid, fid, fname, "derived", 1.0, source_id, note):
            n += 1
            conn.execute(
                "UPDATE inbreds SET notes=TRIM(COALESCE(notes,'') || ' ' || ?) WHERE id=?",
                (note, cid),
            )
        _alias(conn, fid, raw)

    # Stub nodes named ``PXXXX Selection`` are the female, not ½ the hybrid.
    for row in conn.execute(
        "SELECT id, display_name FROM inbreds WHERE display_name LIKE '%selection%'"
    ):
        code = pioneer_hybrid_code(row["display_name"])
        if not code:
            continue
        if code in SELF_OF_HYBRID:
            hid = _id(conn, code)
            cid = int(row["id"])
            if hid and hid != cid:
                note = (
                    "{} is a self of Pioneer {} ({})."
                ).format(row["display_name"], code, _self_mix(code))
                if _insert_edge(conn, cid, hid, code, "derived", 1.0, source_id, note):
                    n += 1
                _alias(conn, hid, row["display_name"])
            continue
        resolved = _female_of_hybrid(conn, code)
        if not resolved:
            continue
        fid, fname = resolved
        cid = int(row["id"])
        if cid == fid:
            continue
        note = (
            "{} is the female of Pioneer {} ({}) used as a direct parent."
        ).format(row["display_name"], code, fname)
        if _insert_edge(conn, cid, fid, fname, "derived", 1.0, source_id, note):
            n += 1
        _alias(conn, fid, row["display_name"])
    return n


def merge_lh123_ht(conn: sqlite3.Connection) -> None:
    """LH123HT and LH123 are the same Holden Lancaster founder."""
    canon = _id(conn, "LH123")
    alias = _id(conn, "LH123HT")
    if canon:
        conn.execute(
            "UPDATE inbreds SET is_stub=0, pool='NSS', usage=COALESCE(usage,'MALE'), "
            "heterotic_group=CASE WHEN heterotic_group IS NULL OR heterotic_group IN ('','Unrelated') "
            "THEN 'Lancaster' ELSE heterotic_group END, "
            "heterotic_primary=CASE WHEN heterotic_primary IS NULL OR heterotic_primary IN ('','Unrelated') "
            "THEN 'Lancaster' ELSE heterotic_primary END, "
            "germplasm_origin=COALESCE(NULLIF(germplasm_origin,''), \"Holden's Foundation Seeds\"), "
            "pedigree_raw=COALESCE(NULLIF(pedigree_raw,''), 'P3535') "
            "WHERE id=?",
            (canon,),
        )
        note = (
            "LH123 = LH123HT. Self of Pioneer 3535 (≈50% Mo17 + 50% Oh43). "
            "Syngenta / Golden Harvest Lancaster founder."
        )
        conn.execute(
            "UPDATE inbreds SET notes=TRIM(COALESCE(notes,'') || ' ' || ?) "
            "WHERE id=? AND COALESCE(notes,'') NOT LIKE ?",
            (note, canon, "%LH123 = LH123HT%"),
        )
        for name in ("LH123", "LH123HT", "LH123Ht", "LH123 HT"):
            _alias(conn, canon, name)
    if alias:
        conn.execute(
            "UPDATE inbreds SET pool='NSS', usage=COALESCE(usage,'MALE'), "
            "heterotic_group=CASE WHEN heterotic_group IS NULL OR heterotic_group IN ('','Unrelated') "
            "THEN 'Lancaster' ELSE heterotic_group END, "
            "heterotic_primary=CASE WHEN heterotic_primary IS NULL OR heterotic_primary IN ('','Unrelated') "
            "THEN 'Lancaster' ELSE heterotic_primary END "
            "WHERE id=?",
            (alias,),
        )
        note = "LH123HT = LH123 (same Holden Lancaster founder; self of Pioneer 3535)."
        conn.execute(
            "UPDATE inbreds SET notes=TRIM(COALESCE(notes,'') || ' ' || ?) "
            "WHERE id=? AND COALESCE(notes,'') NOT LIKE ?",
            (note, alias, "%LH123HT = LH123%"),
        )
        for name in ("LH123Ht", "LH123 HT"):
            _alias(conn, alias, name)


def apply_tropical_sources(conn: sqlite3.Connection, source_id: Optional[int] = None) -> int:
    """Tag Monsanto tropical prefixes and stop walking their cover pedigrees."""
    n = 0
    for rec in TROPICAL_SOURCES:
        iid = _id(conn, rec["name"])
        if not iid:
            continue
        conn.execute(
            "UPDATE inbreds SET is_stub=0, pool='NSS', usage=COALESCE(usage, ?), "
            "heterotic_primary='Tropical', heterotic_group=?, "
            "germplasm_origin=COALESCE(NULLIF(germplasm_origin,''), 'DeKalb') "
            "WHERE id=?",
            (rec["usage"], rec["group"], iid),
        )
        conn.execute(
            "UPDATE inbreds SET notes=TRIM(COALESCE(notes,'') || ' ' || ?) "
            "WHERE id=? AND COALESCE(notes,'') NOT LIKE ?",
            (rec["note"], iid, "%" + rec["note"][:40] + "%"),
        )
        for alias in rec.get("aliases") or ():
            _alias(conn, iid, alias)
        if rec.get("cover"):
            cur = conn.execute(
                "UPDATE pedigree_edges SET role='cover' "
                "WHERE child_id=? AND role IN ('constituent','female','male','derived') "
                "AND IFNULL(role,'') != 'cover'",
                (iid,),
            )
            n += cur.rowcount or 0
    return n


def expand_named_cross_stubs(conn: sqlite3.Connection, source_id: Optional[int] = None) -> int:
    """If a node is literally named ``A / B``, hang those two parents.

    Nested Pioneer/Monsanto pedigrees often leave a stub like
    ``17INI20 / PZ7012`` as the female of the next generation.
    """
    n = 0
    rows = conn.execute(
        "SELECT id, display_name FROM inbreds WHERE display_name LIKE '% / %'"
    ).fetchall()
    for row in rows:
        parsed = parse_pedigree(row["display_name"])
        if not parsed.ok or parsed.kind != "biparental":
            continue
        cid = int(row["id"] if hasattr(row, "keys") else row[0])
        for pref in parsed.parents:
            if pref.role not in {"female", "male"}:
                continue
            pid = _id(conn, pref.name)
            if not pid or pid == cid:
                continue
            note = "Expanded named-cross stub {} → {}.".format(row["display_name"], pref.name)
            if _insert_edge(conn, cid, pid, pref.name, pref.role, pref.contribution or 0.5, source_id, note):
                n += 1
    return n


def _ensure_stub(conn: sqlite3.Connection, name: str) -> Optional[int]:
    existing = _id(conn, name)
    if existing:
        return existing
    disp = display_name(name) or name
    key = name_key(disp)
    if not key:
        return None
    slug_base = slugify(disp) or key.lower()
    slug = slug_base
    n = 2
    while conn.execute("SELECT 1 FROM inbreds WHERE slug=?", (slug,)).fetchone():
        slug = "{}-{}".format(slug_base, n)
        n += 1
    conn.execute(
        """
        INSERT INTO inbreds (canonical_name, display_name, slug, is_stub, crop_type)
        VALUES (?,?,?,1,'field_corn')
        """,
        (key, disp, slug),
    )
    return int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])


def reparse_nested_crosses(conn: sqlite3.Connection, source_id: Optional[int] = None) -> int:
    """Replace 50/50 nested stubs with explicit three-way / double-cross fractions."""
    n = 0
    rows = conn.execute(
        "SELECT id, pedigree_raw FROM inbreds "
        "WHERE pedigree_raw LIKE '%/%' AND IFNULL(is_stub,0)=0"
    ).fetchall()
    for row in rows:
        parsed = parse_pedigree(row["pedigree_raw"])
        if parsed.kind not in {"threeway", "doublecross", "multicross"}:
            continue
        cid = int(row["id"] if hasattr(row, "keys") else row[0])
        conn.execute(
            "DELETE FROM pedigree_edges WHERE child_id=? AND role IN ('female','male','constituent')",
            (cid,),
        )
        seen = set()
        fem_id = male_id = None
        for pref in parsed.parents:
            key = name_key(pref.name) or pref.name
            if key in seen:
                continue
            seen.add(key)
            pid = _ensure_stub(conn, pref.name)
            if not pid or pid == cid:
                continue
            note = "Reparsed {} as {} ({:.0%}).".format(row["pedigree_raw"], parsed.kind, pref.contribution or 0)
            if _insert_edge(
                conn, cid, pid, pref.name, pref.role, pref.contribution or 0.5, source_id, note
            ):
                n += 1
            if pref.role == "female" and fem_id is None:
                fem_id = pid
            elif pref.role == "male" and male_id is None:
                male_id = pid
        conn.execute(
            "UPDATE inbreds SET female_parent_id=?, male_parent_id=?, pedigree_parse_ok=1 WHERE id=?",
            (fem_id, male_id, cid),
        )
    return n


def _insert_capture_edges(conn: sqlite3.Connection, source_id: Optional[int]) -> int:
    n = 0
    for child, parent, role, contrib, note in CAPTURE_EDGES:
        cid, pid = _id(conn, child), _id(conn, parent)
        if cid is None or pid is None:
            continue
        if _insert_edge(conn, cid, pid, parent, role, contrib, source_id, note):
            n += 1
            conn.execute(
                "UPDATE inbreds SET notes=TRIM(COALESCE(notes,'') || ' ' || ?) WHERE id=?",
                (note, cid),
            )
    return n


def add_dekalb_females(conn: sqlite3.Connection, source_id: Optional[int]) -> int:
    """Hang each captured line on the hybrid's female alone."""
    n = 0
    for line, hybrid, female, male in DEKALB_FEMALE_CAPTURES:
        child, parent = _id(conn, line), _id(conn, female)
        if child and parent:
            n += _insert_edge(
                conn, child, parent, female, "derived", 1.0, source_id,
                "{} is the female of DeKalb hybrid {} ({} × {}), taken out of it directly.".format(
                    female, hybrid, female, male))
    return n


def set_line_owners(conn: sqlite3.Connection) -> int:
    return sum(
        conn.execute(
            "UPDATE inbreds SET germplasm_origin=? WHERE id=? AND COALESCE(germplasm_origin,'')=''",
            (owner, _id(conn, name)),
        ).rowcount
        for name, owner in LINE_OWNERS.items()
    )


def set_pool_calls(conn: sqlite3.Connection) -> int:
    n = 0
    for name, pool, group, primary, usage, reason in POOL_CALLS:
        n += conn.execute(
            "UPDATE inbreds SET pool=?, heterotic_group=?, heterotic_primary=?, usage=?, notes=? "
            "WHERE id=? AND IFNULL(notes,'')!=?",
            (pool, group, primary, usage, reason, _id(conn, name), reason),
        ).rowcount
    return n


def _insert_hybrid_selfs(conn: sqlite3.Connection, source_id: Optional[int]) -> int:
    """Link lines whose whole pedigree is a hybrid code to that hybrid."""
    n = 0
    # Identity aliases (LH123HT = LH123) must not also hang the hybrid self,
    # or the walk splits 50/50 between LH123 and P3535.
    skip_self = {_id(conn, name) for name in IDENTITY_ALIASES}
    for code in sorted(SELF_OF_HYBRID):
        hid = _id(conn, code)
        if not hid:
            continue
        tokens = (code, "{} Selection".format(code), "{} selection".format(code))
        q = ",".join("?" * len(tokens))
        for row in conn.execute(
            "SELECT id, pedigree_raw FROM inbreds WHERE pedigree_raw IN ({})".format(q),
            tokens,
        ).fetchall():
            cid = int(row["id"] if hasattr(row, "keys") else row[0])
            if cid == hid or cid in skip_self:
                continue
            if _insert_edge(
                conn, cid, hid, code, "derived", 1.0, source_id,
                "Self of Pioneer hybrid {} ({}).".format(code, _self_mix(code)),
            ):
                n += 1
    return n


def refresh_hybrid_parents(conn: sqlite3.Connection, source_id: Optional[int] = None) -> int:
    """Bring an already-built database in line with the curated hybrid parents.

    Drops parent links of the hybrids above that ``CAPTURE_EDGES`` no longer
    states, rewrites the notes that quoted them, and adds what is missing.
    Safe to run twice. Recompute metrics and founder contributions afterwards.
    """
    n = 0
    for code in sorted(SELF_OF_HYBRID):
        hid = _id(conn, code)
        if not hid:
            continue
        stated = [_id(conn, p) for c, p, _r, _f, _n in CAPTURE_EDGES if c == code]
        for row in conn.execute(
            "SELECT id, parent_id, raw_token FROM pedigree_edges "
            "WHERE child_id=? AND source_id IS ?", (hid, source_id),
        ).fetchall():
            if row["parent_id"] in stated:
                continue
            conn.execute("DELETE FROM pedigree_edges WHERE id=?", (row["id"],))
            conn.execute(
                "UPDATE inbreds SET notes=TRIM(REPLACE(notes, ?, '')) WHERE id=?",
                (row["raw_token"], hid),
            )
            conn.execute(
                "UPDATE inbreds SET female_parent_id=NULLIF(female_parent_id, ?), "
                "male_parent_id=NULLIF(male_parent_id, ?) WHERE id=?",
                (row["parent_id"], row["parent_id"], hid),
            )
            n += 1
    for old, new in _SUPERSEDED_NOTES:
        conn.execute(
            "UPDATE inbreds SET notes=REPLACE(notes, ?, ?) WHERE INSTR(notes, ?) > 0",
            (old, new, old),
        )
        conn.execute(
            "UPDATE pedigree_edges SET raw_token=REPLACE(raw_token, ?, ?) "
            "WHERE INSTR(raw_token, ?) > 0", (old, new, old),
        )
        conn.execute(
            "UPDATE sources SET notes=REPLACE(notes, ?, ?) WHERE INSTR(notes, ?) > 0",
            (old, new, old),
        )
    n += _insert_capture_edges(conn, source_id)
    n += _insert_hybrid_selfs(conn, source_id)
    n += add_dekalb_females(conn, source_id)
    n += set_line_owners(conn)
    n += set_pool_calls(conn)
    return n


def apply_captures(conn: sqlite3.Connection, source_id: Optional[int] = None) -> int:
    """Insert curated capture edges and rematch Pioneer-selection parents."""
    merge_g39_phg39(conn)
    merge_lh123_ht(conn)
    n = apply_tropical_sources(conn, source_id)
    n += expand_named_cross_stubs(conn, source_id)
    n += reparse_nested_crosses(conn, source_id)

    n += _insert_capture_edges(conn, source_id)
    n += rematch_pioneer_selections(conn, source_id)

    # Pedigree is exactly the hybrid code / Selection: self of that hybrid.
    n += _insert_hybrid_selfs(conn, source_id)
    n += add_dekalb_females(conn, source_id)
    n += set_line_owners(conn)
    n += set_pool_calls(conn)

    # PHG47 is Oh43-type NSS — annotation only, not a fake parent
    phg47 = _id(conn, "PHG47")
    if phg47:
        conn.execute(
            "UPDATE inbreds SET pool='NSS', usage=COALESCE(usage,'MALE'), "
            "heterotic_group=CASE WHEN heterotic_group IS NULL OR heterotic_group='Unrelated' "
            "THEN 'Lancaster' ELSE heterotic_group END, "
            "heterotic_primary=CASE WHEN heterotic_primary IS NULL OR heterotic_primary='Unrelated' "
            "THEN 'Lancaster' ELSE heterotic_primary END "
            "WHERE id=?",
            (phg47,),
        )
        note = "Oh43-type NSS Pioneer male (PHG47)."
        conn.execute(
            "UPDATE inbreds SET notes=TRIM(COALESCE(notes,'') || ' ' || ?) "
            "WHERE id=? AND COALESCE(notes,'') NOT LIKE ?",
            (note, phg47, "%" + note + "%"),
        )
    php02 = _id(conn, "PHP02")
    if php02:
        conn.execute(
            "UPDATE inbreds SET pool='NSS', usage=COALESCE(usage,'FEMALE'), "
            "heterotic_group=COALESCE(NULLIF(heterotic_group,''), 'Iodent'), "
            "heterotic_primary=COALESCE(NULLIF(heterotic_primary,''), 'Iodent') "
            "WHERE id=?",
            (php02,),
        )
        note = "Iodent NSS; female of Pioneer P3751. Iodent-as-female is still NSS × SS."
        conn.execute(
            "UPDATE inbreds SET notes=TRIM(COALESCE(notes,'') || ' ' || ?) "
            "WHERE id=? AND COALESCE(notes,'') NOT LIKE ?",
            (note, php02, "%" + note + "%"),
        )
    return n
