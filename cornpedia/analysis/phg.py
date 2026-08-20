"""Practical haplotype graph among publicly genotyped (G2F-typed) lines.

No VCF is shipped with Cornpedia. Shared 'regions' are founder-blood blocks:
each listed founder is treated as a haplotype source. Two lines share a
block where both have ≥5% expected contribution from the same founder.
"""

from __future__ import annotations

import sqlite3
from typing import List

import pandas as pd


def public_geno_ids(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT id, display_name, slug, pool, heterotic_primary, pedigree_raw,
               n_commercial_hybrids, n_patented_progeny
        FROM inbreds
        WHERE g2f_typed=1 AND is_stub=0 AND IFNULL(g2f_context,0)=0
        ORDER BY n_commercial_hybrids DESC, display_name
        """,
        conn,
    )


def founder_blocks(conn: sqlite3.Connection, ids: List[int]) -> pd.DataFrame:
    if not ids:
        return pd.DataFrame()
    q = ",".join("?" * len(ids))
    return pd.read_sql_query(
        """
        SELECT c.inbred_id, i.display_name AS line, f.display_name AS founder,
               f.pool AS founder_pool, c.contribution
        FROM founder_contributions c
        JOIN inbreds i ON i.id = c.inbred_id
        JOIN inbreds f ON f.id = c.founder_id
        WHERE c.inbred_id IN ({}) AND c.method IN ('pedigree_path','kinship_imputed')
          AND c.contribution >= 0.05
        ORDER BY i.display_name, c.contribution DESC
        """.format(q),
        conn,
        params=ids,
    )


def shared_blocks(blocks: pd.DataFrame, a: str, b: str) -> pd.DataFrame:
    if blocks.empty:
        return pd.DataFrame()
    left = blocks[blocks["line"] == a][["founder", "founder_pool", "contribution"]].rename(
        columns={"contribution": "frac_a"}
    )
    right = blocks[blocks["line"] == b][["founder", "contribution"]].rename(
        columns={"contribution": "frac_b"}
    )
    merged = left.merge(right, on="founder", how="inner")
    if merged.empty:
        return merged
    merged["shared"] = merged[["frac_a", "frac_b"]].min(axis=1)
    return merged.sort_values("shared", ascending=False)


def block_matrix(blocks: pd.DataFrame) -> pd.DataFrame:
    """Line × founder matrix of contributions (the practical haplotype table)."""
    if blocks.empty:
        return pd.DataFrame()
    return blocks.pivot_table(
        index="line", columns="founder", values="contribution", aggfunc="max", fill_value=0.0
    )
