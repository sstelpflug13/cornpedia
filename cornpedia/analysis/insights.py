"""Which protection records end in a given window."""

from __future__ import annotations

import sqlite3

import pandas as pd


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
