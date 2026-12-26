"""Read-side queries used by the Streamlit app."""

from __future__ import annotations

import sqlite3
from typing import List, Optional, Sequence

import pandas as pd

from cornpedia.maturity import COLUMNS, best as best_maturity
from cornpedia.names import name_key
from cornpedia.product_names import decode, hybrids_matching, sold_as

PATENTS_THROUGH = "December 22, 2026"


_MATURITY = ", ".join("i." + column for column in COLUMNS)


def inbred_catalog(
    conn: sqlite3.Connection,
    q: str = "",
    statuses: Optional[Sequence[str]] = None,
    hets: Optional[Sequence[str]] = None,
    origins: Optional[Sequence[str]] = None,
    pools: Optional[Sequence[str]] = None,
    g2f_only: bool = False,
    hide_stubs: bool = True,
    hide_g2f_context: bool = False,
) -> pd.DataFrame:
    sql = """
        SELECT id, display_name, slug, other_id, heterotic_group, heterotic_primary,
               germplasm_origin, pedigree_raw, {}, usage,
               (SELECT GROUP_CONCAT(a.alias, ' ') FROM aliases a WHERE a.inbred_id=inbreds.id) AS aliases,
               pool, g2f_typed, g2f_context, ss_frac, nss_frac, admixture,
               protection_status, patent_status, pvp_status,
               n_patented_progeny, n_patented_descendants, n_commercial_hybrids,
               n_hybrid_partners, n_patented_hybrids, completeness, is_stub
        FROM inbreds
        WHERE crop_type='field_corn'
    """.format(", ".join(COLUMNS))
    params: List[object] = []
    if hide_stubs:
        sql += " AND is_stub=0"
    if q:
        like = "%{}%".format(q.strip())
        sql += """ AND (
            display_name LIKE ? OR canonical_name LIKE ? OR IFNULL(other_id,'') LIKE ?
            OR IFNULL(pedigree_raw,'') LIKE ? OR slug LIKE ?
            OR id IN (SELECT inbred_id FROM aliases WHERE alias LIKE ?)
            OR id IN (SELECT inbred_id FROM protection WHERE accession_no LIKE ? OR inventors LIKE ?)
        )"""
        params.extend([like] * 8)
    if statuses:
        sql += " AND protection_status IN ({})".format(",".join("?" * len(statuses)))
        params.extend(list(statuses))
    if hets:
        sql += " AND heterotic_primary IN ({})".format(",".join("?" * len(hets)))
        params.extend(list(hets))
    if origins:
        sql += " AND germplasm_origin IN ({})".format(",".join("?" * len(origins)))
        params.extend(list(origins))
    if pools:
        sql += " AND pool IN ({})".format(",".join("?" * len(pools)))
        params.extend(list(pools))
    if g2f_only:
        sql += " AND g2f_typed=1"
    if hide_g2f_context:
        sql += " AND IFNULL(g2f_context, 0)=0"
    sql += " ORDER BY n_commercial_hybrids DESC, n_patented_progeny DESC, display_name"
    df = pd.read_sql_query(sql, conn, params=params)
    found = [best_maturity(line) for line in df[list(COLUMNS)].to_dict("records")]
    df["rm"] = pd.Series([value for value, _ in found], df.index, dtype=float)
    df["rm_basis"] = [basis for _, basis in found]
    return df


def get_inbred(conn: sqlite3.Connection, slug: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM inbreds WHERE slug=?", (slug,)).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT i.* FROM inbreds i JOIN aliases a ON a.inbred_id=i.id WHERE a.alias_key=UPPER(REPLACE(?, ' ', ''))",
            (slug,),
        ).fetchone()
    return dict(row) if row else None


def get_inbred_by_id(conn: sqlite3.Connection, iid: int) -> Optional[dict]:
    row = conn.execute("SELECT * FROM inbreds WHERE id=?", (iid,)).fetchone()
    return dict(row) if row else None


def get_hybrid(conn: sqlite3.Connection, slug: str) -> Optional[dict]:
    if not slug:
        return None
    row = conn.execute(
        """
        SELECT h.*, (SELECT MAX(p.term_expiration_date) FROM protection p WHERE p.hybrid_id = h.id) AS term_ends,
               (SELECT MAX(p.terminal_disclaimer) FROM protection p WHERE p.hybrid_id = h.id) AS disclaimed,
               f.slug AS female_slug, m.slug AS male_slug,
               f.pool AS female_pool, m.pool AS male_pool,
               f.protection_status AS female_status, m.protection_status AS male_status
        FROM hybrids h
        LEFT JOIN inbreds f ON f.id = h.female_id
        LEFT JOIN inbreds m ON m.id = h.male_id
        WHERE h.slug=?
        """,
        (slug,),
    ).fetchone()
    if row is None:
        row = conn.execute(
            """
            SELECT h.*, (SELECT MAX(p.term_expiration_date) FROM protection p WHERE p.hybrid_id = h.id) AS term_ends,
               (SELECT MAX(p.terminal_disclaimer) FROM protection p WHERE p.hybrid_id = h.id) AS disclaimed,
               f.slug AS female_slug, m.slug AS male_slug,
                   f.pool AS female_pool, m.pool AS male_pool,
                   f.protection_status AS female_status, m.protection_status AS male_status
            FROM hybrids h
            LEFT JOIN inbreds f ON f.id = h.female_id
            LEFT JOIN inbreds m ON m.id = h.male_id
            WHERE h.name=? OR h.patent_no=?
            """,
            (slug, slug),
        ).fetchone()
    if row is None:
        sold = {r["hybrid"] for r in decode(slug)[1] if r["hybrid"]} if decode(slug)[0] == "listed" else set()
        if len(sold) == 1:  # a product name, such as P1197
            name = conn.execute("SELECT slug FROM hybrids WHERE name=?", (sold.pop(),)).fetchone()
            return get_hybrid(conn, name["slug"]) if name else None
    return dict(row) if row else None


def _hybrids_sold_as(q: str) -> List[str]:
    """Hybrids whose product name holds ``q``, or whose other trait version is listed."""
    return hybrids_matching(q) or sorted({r["hybrid"] for r in decode(q)[1] if r["hybrid"]})


def search_lookup(conn: sqlite3.Connection, q: str, limit: int = 12) -> pd.DataFrame:
    """Unified typeahead: inbred name/alias, patent/PVP number, hybrid name."""
    q = (q or "").strip()
    if len(q) < 2:
        return pd.DataFrame(columns=["kind", "name", "slug", "detail"])
    like = "%{}%".format(q)
    digits = "".join(ch for ch in q if ch.isdigit())
    rows = []
    seen = set()

    def _add(kind, name, slug, detail):
        key = (kind, slug or name)
        if not name or key in seen:
            return
        seen.add(key)
        rows.append({"kind": kind, "name": name, "slug": slug or "", "detail": detail or ""})

    for r in conn.execute(
        """
        SELECT display_name, slug, pool, protection_status FROM inbreds
        WHERE display_name LIKE ? OR canonical_name LIKE ? OR slug LIKE ?
           OR IFNULL(other_id,'') LIKE ?
        ORDER BY UPPER(display_name) <> UPPER(?), is_stub, n_commercial_hybrids DESC LIMIT ?
        """,
        (like, like, like, like, q, limit),
    ):
        _add("inbred", r["display_name"], r["slug"],
             " · ".join(filter(None, [r["pool"], r["protection_status"]])))
    for r in conn.execute(
        """
        SELECT i.display_name, i.slug, a.alias, i.pool
        FROM aliases a JOIN inbreds i ON i.id = a.inbred_id
        WHERE a.alias LIKE ? OR a.alias_key LIKE ?
        ORDER BY UPPER(a.alias) <> UPPER(?) LIMIT ?
        """,
        (like, like.upper().replace(" ", ""), q, limit),
    ):
        _add("inbred", r["display_name"], r["slug"], "alias {}".format(r["alias"]))
    looks_like_number = bool(digits) and (
        digits == "".join(ch for ch in q.upper().replace("US", "") if ch.isdigit())
        and len(digits) >= 5
    )
    if looks_like_number:
        dlike = "%{}%".format(digits)
        for r in conn.execute(
            """
            SELECT i.display_name, i.slug, p.kind, p.number
            FROM protection p JOIN inbreds i ON i.id = p.inbred_id
            WHERE REPLACE(IFNULL(p.number,''), '-', '') LIKE ?
            LIMIT ?
            """,
            (dlike, limit),
        ):
            _add("inbred", r["display_name"], r["slug"], "{} {}".format(r["kind"], r["number"]))
    for r in conn.execute(
        """
        SELECT name, slug, pedigree_raw, patent_no FROM hybrids
        WHERE name LIKE ? OR IFNULL(pedigree_raw,'') LIKE ?
           OR IFNULL(female_name,'') LIKE ? OR IFNULL(male_name,'') LIKE ?
           OR IFNULL(patent_no,'') LIKE ?
        ORDER BY UPPER(name) <> UPPER(?), name LIMIT ?
        """,
        (like, like, like, like, like, q, limit),
    ):
        _add("hybrid", r["name"], r["slug"], r["pedigree_raw"] or r["patent_no"] or "hybrid")
    sold = []
    for name in _hybrids_sold_as(q)[:limit]:
        r = conn.execute("SELECT name, slug, pedigree_raw FROM hybrids WHERE name=?", (name,)).fetchone()
        if r and ("hybrid", r["slug"]) not in seen:
            seen.add(("hybrid", r["slug"]))
            sold.append({"kind": "hybrid", "name": r["name"], "slug": r["slug"],
                         "detail": "sold as {} · {}".format(sold_as()[name], r["pedigree_raw"] or "parents not on file")})
    # The name that was typed comes first, then a line's other name, ahead of names that only contain it.
    typed = name_key(q)
    known = {r[0] for r in conn.execute(
        "SELECT i.slug FROM aliases a JOIN inbreds i ON i.id=a.inbred_id WHERE a.alias_key=?", (typed,))}
    found = sorted(sold + rows, key=lambda r: (
        name_key(r["name"]) != typed, r["kind"] != "inbred" or r["slug"] not in known))
    return pd.DataFrame(found[:limit], columns=["kind", "name", "slug", "detail"])


def coverage_stats(conn: sqlite3.Connection) -> dict:
    """How many patented lines have parents on file, shown next to progeny totals."""
    patented, with_parents = conn.execute(
        """
        SELECT COUNT(*), IFNULL(SUM(id IN (SELECT child_id FROM pedigree_edges)), 0) FROM inbreds
        WHERE id IN (SELECT inbred_id FROM protection WHERE kind='patent' AND IFNULL(number,'') != '')
        """
    ).fetchone()
    return {
        "patented": patented,
        "with_parents": with_parents,
        "note": "Patents are in through {}. {:,} of {:,} patented lines have no published "
                "parents on file, so progeny counts are minimums.".format(
                    PATENTS_THROUGH, patented - with_parents, patented),
    }


def protection_for(conn: sqlite3.Connection, inbred_id: int) -> pd.DataFrame:
    return pd.read_sql_query(
        "SELECT * FROM protection WHERE inbred_id=? ORDER BY kind, issue_date",
        conn, params=(inbred_id,),
    )


def parents_of(conn: sqlite3.Connection, inbred_id: int) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT e.role, e.contribution, e.parent_name, i.slug, i.display_name,
               i.protection_status, i.heterotic_primary
        FROM pedigree_edges e
        LEFT JOIN inbreds i ON i.id = e.parent_id
        WHERE e.child_id=?
        """,
        conn, params=(inbred_id,),
    )


def children_of(conn: sqlite3.Connection, inbred_id: int) -> pd.DataFrame:
    """Lines bred directly from this one. A backcross is stored as two edges but
    is one child, so rows come from ``unique_children``."""
    cols = [
        "id", "slug", "display_name", "pedigree_raw", "protection_status",
        "heterotic_primary", "n_commercial_hybrids", "role", "contribution",
    ]
    rows = [r for r in unique_children(conn, inbred_id) if not r["is_stub"]]
    df = pd.DataFrame(rows, columns=cols) if not rows else pd.DataFrame(rows)[cols]
    return df.sort_values(["n_commercial_hybrids", "display_name"], ascending=[False, True])


def patented_progeny(conn: sqlite3.Connection, inbred_id: int) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT DISTINCT i.id, i.slug, i.display_name, i.protection_status,
               i.heterotic_primary, i.germplasm_origin, i.pedigree_raw,
               i.n_commercial_hybrids
        FROM inbreds i
        JOIN protection p ON p.inbred_id = i.id AND p.kind='patent' AND IFNULL(p.number,'') != ''
        WHERE i.id IN (SELECT child_id FROM pedigree_edges WHERE parent_id=:line)
           OR i.female_parent_id=:line OR i.male_parent_id=:line
        ORDER BY i.display_name
        """,
        conn, params={"line": inbred_id},
    )


def hybrid_partners(conn: sqlite3.Connection, inbred_id: int) -> pd.DataFrame:
    """One row per hybrid, patented ones first. A second name for the same hybrid, such as
    the name it was sold under, goes in ``also_known_as``."""
    df = pd.read_sql_query(
        """
        SELECT h.hybrid_id, h.hybrid_name, IFNULL(i.display_name, h.other_parent_name) AS partner,
               i.slug AS partner_slug, i.heterotic_primary AS partner_het,
               i.protection_status AS partner_status,
               hy.patent_no, hy.assignee, hy.maturity_raw
        FROM hybrid_links h
        LEFT JOIN inbreds i ON i.id = h.other_parent_id
        LEFT JOIN hybrids hy ON hy.id = h.hybrid_id
        LEFT JOIN sources s ON s.id = h.source_id
        WHERE h.inbred_id=? AND IFNULL(s.code, '') != 'g2f'
        ORDER BY IFNULL(hy.patent_no, '') = '', IFNULL(h.hybrid_name != hy.name, 0), h.hybrid_name
        """,
        conn, params=(inbred_id,),
    )
    hybrid = df["hybrid_id"].astype(object).where(df["hybrid_id"].notna(), df["hybrid_name"])
    others = df[hybrid.duplicated()].groupby(hybrid)["hybrid_name"].agg(", ".join)
    df.insert(2, "also_known_as", hybrid.map(others))
    return df[~hybrid.duplicated()].drop(columns="hybrid_id").reset_index(drop=True)


def commercial_crosses(conn: sqlite3.Connection, inbred_id: int) -> pd.DataFrame:
    """Opposite-pool commercial hybrid partners (G2F tester crosses excluded)."""
    src = conn.execute(
        "SELECT pool FROM inbreds WHERE id=?", (inbred_id,)
    ).fetchone()
    pool = src["pool"] if src else None
    opp = "NSS" if pool == "SS" else "SS" if pool == "NSS" else None
    df = pd.read_sql_query(
        """
        SELECT i.id, i.display_name, i.slug, i.pool, i.usage,
               i.protection_status, i.heterotic_primary, i.maturity_rm,
               i.pedigree_raw, COUNT(DISTINCT IFNULL(l.hybrid_id, l.hybrid_name)) AS n_hybrids
        FROM hybrid_links l
        JOIN inbreds i ON i.id = l.other_parent_id
        LEFT JOIN sources s ON s.id = l.source_id
        WHERE l.inbred_id=?
          AND IFNULL(s.code, '') != 'g2f'
          AND IFNULL(i.g2f_context, 0)=0
        GROUP BY i.id
        ORDER BY n_hybrids DESC, i.display_name
        """,
        conn,
        params=(inbred_id,),
    )
    if opp and not df.empty and "pool" in df.columns:
        prefer = df[df["pool"] == opp]
        if not prefer.empty:
            return prefer.reset_index(drop=True)
    return df


_ROLE_RANK = {
    "female": 0, "male": 1, "recurrent": 2, "donor": 3,
    "constituent": 4, "derived": 5, "capture": 6,
}


def is_curated_edge(rec: dict, parent_name: str, child_pedigree: Optional[str]) -> bool:
    """True when the link is our reading, not what the published pedigree says.

    Covers the hand-added capture edges and ``PXXXX Selection`` tokens that were
    pointed at an inbred parent of the hybrid. A capture edge that repeats a
    published pedigree (3IIH6 is listed as ``P3737``) is not curated.
    """
    if parent_name and parent_name.upper() in (child_pedigree or "").upper():
        return False
    note = rec.get("raw_token") or ""
    return (
        rec.get("source_code") == "industry_captures"
        or "female of Pioneer" in note
        or "self of Pioneer" in note
    )


def unique_children(conn: sqlite3.Connection, parent_id: int) -> List[dict]:
    """Lines bred directly from this one, most-used first; one row per child."""
    rows = conn.execute(
        """
        SELECT i.id, e.role, e.contribution, i.display_name, i.slug, i.pool,
               i.protection_status, i.heterotic_primary, {},
               i.pedigree_raw, i.germplasm_origin, i.is_stub,
               i.n_patented_descendants, i.n_commercial_hybrids,
               e.raw_token, s.code AS source_code
        FROM pedigree_edges e
        JOIN inbreds i ON i.id = e.child_id
        LEFT JOIN sources s ON s.id = e.source_id
        WHERE e.parent_id=? AND e.child_id != e.parent_id
          AND e.role IN ('female','male','recurrent','donor','constituent','derived','capture')
        """.format(_MATURITY),
        (parent_id,),
    ).fetchall()
    best = {}
    for r in rows:
        rec = dict(r)
        prev = best.get(rec["id"])
        if prev is None or _ROLE_RANK[rec["role"]] < _ROLE_RANK[prev["role"]]:
            best[rec["id"]] = rec
    return sorted(
        best.values(),
        key=lambda r: (-r["n_patented_descendants"], -r["n_commercial_hybrids"], r["display_name"]),
    )


def descendants(conn: sqlite3.Connection, inbred_id: int, max_depth: int = 12) -> List[dict]:
    """Every line bred from this one, with the fewest generations to reach it.

    Unnamed crosses (``A / B`` stubs) are walked through but not listed.
    """
    seen = {inbred_id}
    frontier, out = [inbred_id], []
    for generation in range(1, max_depth + 1):
        following = []
        for pid in frontier:
            for rec in unique_children(conn, pid):
                if rec["id"] in seen:
                    continue
                seen.add(rec["id"])
                following.append(rec["id"])
                if not rec["is_stub"]:
                    out.append({**rec, "generation": generation})
        frontier = following
        if not frontier:
            break
    return out


def unique_parents(conn: sqlite3.Connection, child_id: int) -> List[dict]:
    """Deduped parents; female/male win over duplicate donor/recurrent rows."""
    rank = _ROLE_RANK
    rows = conn.execute(
        """
        SELECT e.parent_id, e.role, e.contribution, e.parent_name,
               i.display_name, i.slug, i.pool, i.protection_status,
               i.heterotic_primary, {}, i.pedigree_raw, i.usage,
               e.raw_token, s.code AS source_code
        FROM pedigree_edges e
        LEFT JOIN inbreds i ON i.id = e.parent_id
        LEFT JOIN sources s ON s.id = e.source_id
        WHERE e.child_id=? AND e.parent_id IS NOT NULL
          AND e.role IN ('female','male','recurrent','donor','constituent','derived','capture')
        """.format(_MATURITY),
        (child_id,),
    ).fetchall()
    best = {}
    for r in rows:
        rec = dict(r)
        pid = int(rec["parent_id"])
        prev = best.get(pid)
        if prev is None or rank.get(rec["role"], 9) < rank.get(prev["role"], 9):
            best[pid] = rec
    ordered = list(best.values())
    ordered.sort(key=lambda r: rank.get(r["role"], 9))
    return ordered


def traits_for(conn: sqlite3.Connection, inbred_id: int) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT trait_code, trait_name, value_num, value_text, unit, category, environment,
               comparator, source_kind, source_ref, excerpt, confidence
        FROM traits WHERE inbred_id=?
        ORDER BY category, trait_name
        """,
        conn, params=(inbred_id,),
    )


def founder_share(
    conn: sqlite3.Connection, inbred_id: int, method: str = "pedigree_path"
) -> pd.DataFrame:
    df = pd.read_sql_query(
        """
        SELECT f.display_name AS founder, f.slug, f.pool, c.contribution, c.method
        FROM founder_contributions c
        JOIN inbreds f ON f.id = c.founder_id
        WHERE c.inbred_id=? AND c.method=?
        ORDER BY c.contribution DESC
        """,
        conn, params=(inbred_id, method),
    )
    if df.empty and method == "pedigree_path":
        df = pd.read_sql_query(
            """
            SELECT f.display_name AS founder, f.slug, f.pool, c.contribution, c.method
            FROM founder_contributions c
            JOIN inbreds f ON f.id = c.founder_id
            WHERE c.inbred_id=? AND c.method='kinship_imputed'
            ORDER BY c.contribution DESC
            """,
            conn, params=(inbred_id,),
        )
    return df


def pedigree_neighborhood(conn: sqlite3.Connection, inbred_id: int, depth: int = 2) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        WITH RECURSIVE walk(id, gen) AS (
            SELECT ?, 0
            UNION
            SELECT e.parent_id, walk.gen - 1
            FROM walk JOIN pedigree_edges e ON e.child_id = walk.id
            WHERE e.parent_id IS NOT NULL AND walk.gen > ?
            UNION
            SELECT e.child_id, walk.gen + 1
            FROM walk JOIN pedigree_edges e ON e.parent_id = walk.id
            WHERE walk.gen < ? AND walk.gen >= 0
        )
        SELECT DISTINCT w.id, w.gen, i.display_name, i.slug, i.protection_status,
               i.heterotic_primary, i.n_commercial_hybrids
        FROM walk w JOIN inbreds i ON i.id = w.id
        """,
        conn, params=(inbred_id, -depth, depth),
    )


def edges_among(conn: sqlite3.Connection, ids: Sequence[int]) -> pd.DataFrame:
    if not ids:
        return pd.DataFrame()
    q = ",".join("?" * len(ids))
    return pd.read_sql_query(
        """
        SELECT e.child_id, e.parent_id, e.role, e.contribution,
               c.display_name AS child_name, p.display_name AS parent_name
        FROM pedigree_edges e
        JOIN inbreds c ON c.id = e.child_id
        JOIN inbreds p ON p.id = e.parent_id
        WHERE e.child_id IN ({0}) AND e.parent_id IN ({0})
          AND e.role IN ('female','male','recurrent','donor')
        """.format(q),
        conn, params=list(ids) + list(ids),
    )


def hybrid_catalog(conn: sqlite3.Connection, q: str = "") -> pd.DataFrame:
    sql = """
        SELECT h.name, h.slug, h.pedigree_raw, h.female_name, h.male_name,
               f.slug AS female_slug, m.slug AS male_slug,
               h.maturity_raw, h.assignee, h.patent_no, h.issue_date, h.expiration_date
        FROM hybrids h
        LEFT JOIN inbreds f ON f.id = h.female_id
        LEFT JOIN inbreds m ON m.id = h.male_id
        WHERE 1=1
    """
    params: List[object] = []
    if q:
        like = "%{}%".format(q.strip())
        sql += " AND (h.name LIKE ? OR IFNULL(h.pedigree_raw,'') LIKE ? OR IFNULL(h.female_name,'') LIKE ? OR IFNULL(h.male_name,'') LIKE ?"
        params.extend([like, like, like, like])
        sold = _hybrids_sold_as(q)
        if sold:
            sql += " OR h.name IN ({})".format(",".join("?" * len(sold)))
            params.extend(sold)
        sql += ")"
    sql += " ORDER BY h.name"
    df = pd.read_sql_query(sql, conn, params=params)
    df.insert(1, "sold_as", df["name"].map(sold_as()).astype(object))
    return df


def distinct_values(conn: sqlite3.Connection, column: str) -> List[str]:
    rows = conn.execute(
        "SELECT DISTINCT {} FROM inbreds WHERE {} IS NOT NULL AND is_stub=0 ORDER BY 1".format(column, column)
    ).fetchall()
    return [r[0] for r in rows]


def g2f_plots_for(conn: sqlite3.Connection, inbred_id: int) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT year, location, state, pedigree, tester,
               yield_bu, moisture, test_weight, root_lodging, stalk_lodging,
               green_snap, anthesis_days, silk_days, plant_height, ear_height,
               source_file
        FROM g2f_plots
        WHERE female_id=? OR male_id=?
        ORDER BY year DESC, location
        """,
        conn, params=(inbred_id, inbred_id),
    )


def g2f_summary(conn: sqlite3.Connection, inbred_id: int) -> dict:
    row = conn.execute(
        """
        SELECT COUNT(*) AS n_plots,
               ROUND(AVG(yield_bu), 1) AS mean_yield,
               ROUND(AVG(moisture), 1) AS mean_moisture,
               COUNT(DISTINCT year) AS n_years,
               COUNT(DISTINCT location) AS n_locs
        FROM g2f_plots
        WHERE female_id=? OR male_id=?
        """,
        (inbred_id, inbred_id),
    ).fetchone()
    return dict(row) if row else {}


def enrich_catalog(conn: sqlite3.Connection, df: pd.DataFrame) -> pd.DataFrame:
    """Add patent details, hybrid maturity and year ranges, and trait columns. Counts are already on the line."""
    from cornpedia.names import company_fold, parse_hybrid_rm
    from cornpedia.patent_facts import facts_of, summary

    if df is None or df.empty:
        return df
    out = df.copy()
    ids = [int(x) for x in out["id"].tolist()]
    q = ",".join("?" * len(ids))

    patents = {iid: summary(found) for iid, found in facts_of(conn, ids).items()}
    for column in ("accession", "patent_issued", "patent_expires", "inventors"):
        out[column] = out["id"].map({iid: row[column] for iid, row in patents.items()})

    hy = pd.read_sql_query(
        """
        SELECT DISTINCT l.inbred_id AS id, h.id AS hybrid, h.maturity_raw, h.issue_date, h.application_date
        FROM hybrid_links l JOIN hybrids h ON h.id = l.hybrid_id
        WHERE l.inbred_id IN ({q})
        """.format(q=q),
        conn,
        params=ids,
    )
    if not hy.empty:
        hy["rm"] = hy["maturity_raw"].map(parse_hybrid_rm)
        hy["year"] = pd.to_datetime(hy["issue_date"].fillna(hy["application_date"]), errors="coerce").dt.year
        agg = hy.groupby("id").agg(
            hybrid_rm_min=("rm", "min"),
            hybrid_rm_max=("rm", "max"),
            hybrid_year_min=("year", "min"),
            hybrid_year_max=("year", "max"),
        )
        out = out.merge(agg, left_on="id", right_index=True, how="left")
    else:
        out["hybrid_rm_min"] = out["hybrid_rm_max"] = None
        out["hybrid_year_min"] = out["hybrid_year_max"] = None

    if "germplasm_origin" not in out.columns:
        origin = dict(conn.execute(
            "SELECT id, germplasm_origin FROM inbreds WHERE id IN ({})".format(q), ids
        ).fetchall())
        out["germplasm_origin"] = out["id"].map(origin)
    out["company"] = out["germplasm_origin"].map(company_fold)

    from cornpedia.analysis.measured import Measured

    # t_ columns are the line itself, h_ columns the average of its test hybrids.
    picked = {
        ("t_" if place == "line" else "h_") + code: out["id"].map(values)
        for (place, code), values in Measured.from_conn(conn).values.items()
    }
    out = out.assign(**picked)

    g2f = pd.read_sql_query(
        """
        SELECT parent_id AS id,
               ROUND(AVG(yield_bu), 1) AS g2f_yield,
               ROUND(AVG(moisture), 1) AS g2f_moisture,
               ROUND(AVG(test_weight), 1) AS g2f_test_weight,
               ROUND(AVG(plant_height), 1) AS g2f_plant_ht,
               ROUND(AVG(ear_height), 1) AS g2f_ear_ht,
               ROUND(AVG(stalk_lodging), 1) AS g2f_stalk_lodging,
               ROUND(AVG(root_lodging), 1) AS g2f_root_lodging,
               ROUND(AVG(green_snap), 1) AS g2f_green_snap
        FROM (
            SELECT female_id AS parent_id, yield_bu, moisture, test_weight,
                   plant_height, ear_height, stalk_lodging, root_lodging, green_snap
            FROM g2f_plots WHERE female_id IN ({q})
            UNION ALL
            SELECT male_id, yield_bu, moisture, test_weight,
                   plant_height, ear_height, stalk_lodging, root_lodging, green_snap
            FROM g2f_plots WHERE male_id IN ({q})
        ) g
        GROUP BY 1
        """.format(q=q),
        conn,
        params=ids + ids,
    )
    g2f_cols = (
        "g2f_yield", "g2f_moisture", "g2f_test_weight", "g2f_plant_ht",
        "g2f_ear_ht", "g2f_stalk_lodging", "g2f_root_lodging", "g2f_green_snap",
    )
    if not g2f.empty:
        out = out.merge(g2f, on="id", how="left")
    for col in g2f_cols:
        if col not in out.columns:
            out[col] = None

    # GCA = mean residual vs year×location trial mean (hybrid plots as parent).
    gca = pd.read_sql_query(
        """
        WITH env AS (
            SELECT year, IFNULL(location, '') AS location,
                   AVG(yield_bu) AS m_yld,
                   AVG(moisture) AS m_mst,
                   AVG(test_weight) AS m_tw,
                   AVG(plant_height) AS m_pht,
                   AVG(ear_height) AS m_eht,
                   AVG(stalk_lodging) AS m_stk,
                   AVG(root_lodging) AS m_rt,
                   AVG(green_snap) AS m_snp
            FROM g2f_plots
            GROUP BY 1, 2
        ),
        pp AS (
            SELECT female_id AS id, year, IFNULL(location, '') AS location,
                   yield_bu, moisture, test_weight, plant_height, ear_height,
                   stalk_lodging, root_lodging, green_snap
            FROM g2f_plots WHERE female_id IN ({q})
            UNION ALL
            SELECT male_id, year, IFNULL(location, ''),
                   yield_bu, moisture, test_weight, plant_height, ear_height,
                   stalk_lodging, root_lodging, green_snap
            FROM g2f_plots WHERE male_id IN ({q})
        )
        SELECT pp.id,
               ROUND(AVG(pp.yield_bu - env.m_yld), 1) AS gca_yield,
               ROUND(AVG(pp.moisture - env.m_mst), 1) AS gca_moisture,
               ROUND(AVG(pp.test_weight - env.m_tw), 1) AS gca_test_weight,
               ROUND(AVG(pp.plant_height - env.m_pht), 1) AS gca_plant_ht,
               ROUND(AVG(pp.ear_height - env.m_eht), 1) AS gca_ear_ht,
               ROUND(AVG(pp.stalk_lodging - env.m_stk), 1) AS gca_stalk_lodging,
               ROUND(AVG(pp.root_lodging - env.m_rt), 1) AS gca_root_lodging,
               ROUND(AVG(pp.green_snap - env.m_snp), 1) AS gca_green_snap
        FROM pp
        JOIN env ON env.year = pp.year AND env.location = pp.location
        GROUP BY 1
        """.format(q=q),
        conn,
        params=ids + ids,
    )
    gca_cols = (
        "gca_yield", "gca_moisture", "gca_test_weight", "gca_plant_ht",
        "gca_ear_ht", "gca_stalk_lodging", "gca_root_lodging", "gca_green_snap",
    )
    if not gca.empty:
        out = out.merge(gca, on="id", how="left")
    for col in gca_cols:
        if col not in out.columns:
            out[col] = None
    return out


def db_stats(conn: sqlite3.Connection) -> dict:
    keys = (
        "inbreds", "hybrids", "protection", "hybrid_links", "pedigree_edges",
        "traits", "complementarity",
    )
    out = {k: conn.execute("SELECT COUNT(*) n FROM {}".format(k)).fetchone()["n"] for k in keys}
    out["as_of"] = None
    row = conn.execute("SELECT value FROM meta WHERE key='as_of'").fetchone()
    if row:
        out["as_of"] = row["value"]
    try:
        out["g2f_plots"] = conn.execute("SELECT COUNT(*) n FROM g2f_plots").fetchone()["n"]
        out["g2f_typed"] = conn.execute("SELECT COUNT(*) n FROM inbreds WHERE g2f_typed=1").fetchone()["n"]
        out["g2f_context"] = conn.execute("SELECT COUNT(*) n FROM inbreds WHERE g2f_context=1").fetchone()["n"]
        out["gs_focal"] = conn.execute(
            "SELECT COUNT(*) n FROM inbreds WHERE is_stub=0 "
            "AND protection_status IN ('ex-pvp','off-patent')"
        ).fetchone()["n"]
        out["ss"] = conn.execute("SELECT COUNT(*) n FROM inbreds WHERE pool='SS' AND is_stub=0").fetchone()["n"]
        out["nss"] = conn.execute("SELECT COUNT(*) n FROM inbreds WHERE pool='NSS' AND is_stub=0").fetchone()["n"]
    except Exception:
        out["g2f_plots"] = out["g2f_typed"] = out["ss"] = out["nss"] = 0
    return out
