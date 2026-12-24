"""Home-screen scientific insights from the commercial graph (no G2F hybrids)."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

import pandas as pd

from cornpedia.config import AS_OF
from cornpedia.names import company_fold, rm_band


def _g2f_src(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT id FROM sources WHERE code='g2f'").fetchone()
    return int(row["id"]) if row else -1


def commercial_rm_deltas(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT ABS(a.maturity_rm - b.maturity_rm) AS delta_rm,
               a.maturity_rm AS female_rm, b.maturity_rm AS male_rm,
               a.display_name AS female, b.display_name AS male,
               a.pool AS female_pool, b.pool AS male_pool
        FROM hybrids h
        JOIN inbreds a ON a.id = h.female_id
        JOIN inbreds b ON b.id = h.male_id
        WHERE a.maturity_rm IS NOT NULL AND b.maturity_rm IS NOT NULL
        """,
        conn,
    )


def g2f_asi(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT pedigree, tester, silk_days - anthesis_days AS asi,
               yield_bu, year, state
        FROM g2f_plots
        WHERE silk_days IS NOT NULL AND anthesis_days IS NOT NULL
        """,
        conn,
    )


def admixture_vs_hybrids(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT display_name, slug, pool, admixture, ss_frac, nss_frac,
               n_commercial_hybrids, n_patented_progeny, protection_status
        FROM inbreds
        WHERE is_stub=0 AND IFNULL(g2f_context,0)=0
          AND admixture IS NOT NULL
        """,
        conn,
    )


def capture_panel(conn: sqlite3.Connection) -> pd.DataFrame:
    """Industry recoveries of Pioneer / public founders (≥25% one founder)."""
    return pd.read_sql_query(
        """
        SELECT i.display_name, i.slug, i.pool, i.protection_status, i.pedigree_raw,
               f.display_name AS founder, f.pool AS founder_pool,
               c.contribution, i.n_patented_progeny, i.n_commercial_hybrids
        FROM founder_contributions c
        JOIN inbreds i ON i.id = c.inbred_id
        JOIN inbreds f ON f.id = c.founder_id
        WHERE c.method='pedigree_path' AND c.contribution >= 0.25
          AND i.is_stub=0 AND IFNULL(i.g2f_context,0)=0
          AND f.display_name IN ('PHG29','PHP02','PHG47','PHW52','PHG39','PHR03','PHZ51','LH132','LH82','LH123','PA2121','PZ7012','BA208','M37AZ-25','M3ZN-1')
          AND i.display_name != f.display_name
        ORDER BY f.display_name, c.contribution DESC
        """,
        conn,
    )


def expiry_window(
    conn: sqlite3.Connection,
    start,
    end,
    kinds=("patent", "pvp"),
) -> pd.DataFrame:
    """Protection records expiring in [start, end], with progeny + patented-hybrid counts."""
    df = pd.read_sql_query(
        """
        SELECT i.id, i.display_name, i.slug, i.pool, i.usage, i.protection_status,
               i.n_patented_progeny, i.pedigree_raw,
               p.kind, p.number, p.expiration_date,
               (
                 SELECT COUNT(*) FROM hybrids h
                 WHERE IFNULL(h.patent_no, '') != ''
                   AND (h.female_id = i.id OR h.male_id = i.id)
               ) AS n_patented_hybrids
        FROM protection p
        JOIN inbreds i ON i.id = p.inbred_id
        WHERE p.expiration_date IS NOT NULL
          AND p.expiration_date >= ?
          AND p.expiration_date <= ?
          AND i.is_stub=0 AND IFNULL(i.g2f_context, 0)=0
          AND p.kind IN ({})
        """.format(",".join("?" * len(kinds))),
        conn,
        params=[start.isoformat(), end.isoformat(), *kinds],
    )
    if df.empty:
        return df
    df = df.drop_duplicates(subset=["id", "kind", "number", "expiration_date"])
    df["impact"] = df["n_patented_progeny"].fillna(0) + df["n_patented_hybrids"].fillna(0)
    return df.sort_values(
        ["impact", "n_patented_progeny", "n_patented_hybrids", "expiration_date"],
        ascending=[False, False, False, True],
    ).reset_index(drop=True)


def expiry_fuse(conn: sqlite3.Connection, months: int = 12) -> pd.DataFrame:
    """Backward-compatible: upcoming window only."""
    until = AS_OF + timedelta(days=int(months * 30.4))
    return expiry_window(conn, AS_OF, until)


def tester_graph(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT COALESCE(tester, 'unlisted') AS tester,
               COUNT(*) AS n_plots,
               COUNT(DISTINCT pedigree) AS n_pedigrees,
               ROUND(AVG(yield_bu), 1) AS mean_yield
        FROM g2f_plots
        GROUP BY 1
        ORDER BY n_plots DESC
        LIMIT 16
        """,
        conn,
    )


def constellation_nodes(conn: sqlite3.Connection, limit: int = 80) -> pd.DataFrame:
    must = (
        "PHG29", "PHP02", "PHG47", "PHW52", "PHG39", "PHR03", "PHZ51", "B73", "Mo17",
        "LH132", "LH82", "3IIH6", "CV995128", "I294213", "PH1W4R", "PH207",
        "LH195", "LH244", "PHT69", "PHK76", "LH185", "PB80", "Oh43", "LH123",
        "PA2121", "PZ7012", "BA208", "M37AZ-25", "M3ZN-1", "CV093813",
    )
    cols = """
        id, display_name, slug, pool, heterotic_primary, protection_status,
        germplasm_origin, n_commercial_hybrids, n_patented_progeny,
        admixture, ss_frac, nss_frac, maturity_rm
    """
    hubs = pd.read_sql_query(
        "SELECT {} FROM inbreds WHERE display_name IN ({})".format(
            cols, ",".join("?" * len(must))
        ),
        conn,
        params=must,
    )
    rest = pd.read_sql_query(
        """
        SELECT {} FROM inbreds
        WHERE is_stub=0 AND IFNULL(g2f_context,0)=0
          AND (n_commercial_hybrids >= 4 OR n_patented_progeny >= 6)
        ORDER BY (n_commercial_hybrids + 2 * n_patented_progeny) DESC
        LIMIT ?
        """.format(cols),
        conn,
        params=(limit,),
    )
    return pd.concat([hubs, rest], ignore_index=True).drop_duplicates("id")


def constellation_edges(conn: sqlite3.Connection, node_ids) -> pd.DataFrame:
    if not node_ids:
        return pd.DataFrame()
    g2f = _g2f_src(conn)
    q = ",".join("?" * len(node_ids))
    return pd.read_sql_query(
        """
        SELECT l.inbred_id AS source, l.other_parent_id AS target, COUNT(*) AS n
        FROM hybrid_links l
        WHERE IFNULL(l.source_id,-1) != ?
          AND l.inbred_id IN ({q}) AND l.other_parent_id IN ({q})
          AND l.inbred_id < l.other_parent_id
        GROUP BY 1, 2
        HAVING n >= 1
        """.format(q=q),
        conn,
        params=[g2f] + list(node_ids) + list(node_ids),
    )


def ss_nss_counts(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        """
        SELECT
          SUM(CASE WHEN a.pool='SS' AND b.pool='NSS' THEN 1 ELSE 0 END) AS ss_nss,
          SUM(CASE WHEN a.pool='NSS' AND b.pool='SS' THEN 1 ELSE 0 END) AS nss_ss,
          SUM(CASE WHEN a.pool=b.pool AND a.pool IN ('SS','NSS') THEN 1 ELSE 0 END) AS same
        FROM hybrids h
        JOIN inbreds a ON a.id=h.female_id
        JOIN inbreds b ON b.id=h.male_id
        """
    ).fetchone()
    return dict(row)


def company_blockbusters(conn: sqlite3.Connection) -> pd.DataFrame:
    """Impact lines with patented progeny + patented hybrid parentage."""
    df = pd.read_sql_query(
        """
        SELECT i.id, i.display_name, i.slug, i.pool, i.heterotic_primary,
               i.germplasm_origin, i.maturity_rm, i.usage, i.pedigree_raw,
               i.n_patented_progeny,
               (
                 SELECT COUNT(*) FROM hybrids h
                 WHERE IFNULL(h.patent_no,'') != ''
                   AND (h.female_id=i.id OR h.male_id=i.id)
               ) AS n_patented_hybrids
        FROM inbreds i
        WHERE i.is_stub=0 AND IFNULL(i.g2f_context,0)=0
          AND (i.n_patented_progeny > 0 OR EXISTS (
              SELECT 1 FROM hybrids h
              WHERE IFNULL(h.patent_no,'') != ''
                AND (h.female_id=i.id OR h.male_id=i.id)
          ))
        """,
        conn,
    )
    if df.empty:
        return df
    df["company"] = df["germplasm_origin"].map(company_fold)
    df["rm_band"] = df["maturity_rm"].map(rm_band)
    df["impact"] = df["n_patented_progeny"].fillna(0) + df["n_patented_hybrids"].fillna(0)
    return df.sort_values("impact", ascending=False).reset_index(drop=True)


def house_protected_inbreds(conn: sqlite3.Connection) -> pd.DataFrame:
    """On-patent / on-PVP inbreds, including lines with no patented progeny yet.

    Syngenta (and some others) patent the inbred, not the hybrid. Those lines
    never enter company_blockbusters() because both progeny and hybrid counts
    stay at zero.
    """
    df = pd.read_sql_query(
        """
        SELECT i.id, i.display_name, i.slug, i.pool, i.heterotic_primary,
               i.germplasm_origin, i.maturity_rm, i.usage, i.pedigree_raw,
               i.protection_status, i.n_patented_progeny,
               (
                 SELECT p.number FROM protection p
                 WHERE p.inbred_id=i.id AND p.kind='patent'
                 ORDER BY p.issue_date DESC LIMIT 1
               ) AS patent_no,
               (
                 SELECT p.expiration_date FROM protection p
                 WHERE p.inbred_id=i.id AND p.kind='patent'
                 ORDER BY p.issue_date DESC LIMIT 1
               ) AS patent_expires
        FROM inbreds i
        WHERE i.is_stub=0 AND IFNULL(i.g2f_context,0)=0
          AND i.protection_status IN ('on-patent', 'on-pvp', 'pending-pvp')
        """,
        conn,
    )
    if df.empty:
        return df
    df["company"] = df["germplasm_origin"].map(company_fold)
    df["rm_band"] = df["maturity_rm"].map(rm_band)
    return df.sort_values(
        ["n_patented_progeny", "display_name"], ascending=[False, True]
    ).reset_index(drop=True)


def company_sca(conn: sqlite3.Connection) -> pd.DataFrame:
    """Patented hybrid counts by house × female group × male group."""
    df = pd.read_sql_query(
        """
        SELECT COALESCE(h.assignee, a.germplasm_origin, 'Unknown') AS assignee,
               COALESCE(a.heterotic_primary, 'Unknown') AS female_group,
               COALESCE(b.heterotic_primary, 'Unknown') AS male_group,
               COALESCE(a.pool, '?') AS female_pool,
               COALESCE(b.pool, '?') AS male_pool,
               COUNT(*) AS n_hybrids
        FROM hybrids h
        JOIN inbreds a ON a.id = h.female_id
        JOIN inbreds b ON b.id = h.male_id
        WHERE IFNULL(h.patent_no, '') != ''
        GROUP BY 1, 2, 3, 4, 5
        ORDER BY n_hybrids DESC
        """,
        conn,
    )
    if df.empty:
        return df
    df["company"] = df["assignee"].map(company_fold)
    return df


def founder_coverage(conn: sqlite3.Connection) -> dict:
    """How many commercial inbreds still have no founder path."""
    row = conn.execute(
        """
        SELECT
          COUNT(*) AS n_lines,
          SUM(CASE WHEN EXISTS (
              SELECT 1 FROM founder_contributions c
              WHERE c.inbred_id=i.id AND c.method='pedigree_path'
          ) THEN 1 ELSE 0 END) AS n_assigned,
          SUM(CASE WHEN EXISTS (
              SELECT 1 FROM pedigree_edges e
              WHERE e.child_id=i.id AND e.parent_id IS NOT NULL
          ) THEN 1 ELSE 0 END) AS n_with_edges,
          SUM(CASE WHEN i.pedigree_raw IS NOT NULL AND i.pedigree_raw != '' THEN 1 ELSE 0 END)
            AS n_with_pedigree
        FROM inbreds i
        WHERE i.is_stub=0 AND IFNULL(i.g2f_context,0)=0
        """
    ).fetchone()
    return dict(row)


def unassigned_blockers(conn: sqlite3.Connection, limit: int = 12) -> pd.DataFrame:
    """Parents that still absorb walk mass without hitting a founder."""
    return pd.read_sql_query(
        """
        SELECT p.display_name, p.pool, p.pedigree_raw,
               COUNT(DISTINCT e.child_id) AS n_children,
               SUM(CASE WHEN c.inbred_id IS NULL THEN 1 ELSE 0 END) AS n_unassigned_kids
        FROM pedigree_edges e
        JOIN inbreds p ON p.id = e.parent_id
        JOIN inbreds ch ON ch.id = e.child_id
        LEFT JOIN founder_contributions c
          ON c.inbred_id = ch.id AND c.method='pedigree_path'
        LEFT JOIN founder_contributions pf
          ON pf.inbred_id = p.id AND pf.method='pedigree_path'
        WHERE ch.is_stub=0 AND IFNULL(ch.g2f_context,0)=0
          AND pf.inbred_id IS NULL
        GROUP BY p.id
        HAVING n_unassigned_kids >= 2
        ORDER BY n_unassigned_kids DESC
        LIMIT ?
        """,
        conn,
        params=(limit,),
    )
