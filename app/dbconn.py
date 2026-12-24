"""Shared Streamlit connection to the Cornpedia SQLite file."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cornpedia.config import DB_PATH
from cornpedia.db import connect, ensure_columns


@st.cache_resource
def get_conn():
    if not DB_PATH.exists():
        return None
    conn = connect(DB_PATH)
    ensure_columns(conn)
    return conn


def _clear_stale_conn():
    """Drop a cached connection created before check_same_thread=False."""
    get_conn.clear()


def require_conn():
    conn = get_conn()
    if conn is None:
        st.error(
            "Database not built yet. From the project root run "
            "`python -m cornpedia.ingest.build` then reload."
        )
        st.stop()
    ensure_columns(conn)
    return conn


@st.cache_data(ttl=180, show_spinner=False)
def cached_catalog(hide_stubs: bool = True, hide_g2f_context: bool = True):
    """Lightweight catalog for pickers — avoids a full table scan on every rerun."""
    from cornpedia.queries import inbred_catalog

    conn = get_conn()
    if conn is None:
        return None
    df = inbred_catalog(conn, hide_stubs=hide_stubs, hide_g2f_context=hide_g2f_context)
    keep = [c for c in (
        "id", "display_name", "slug", "pool", "protection_status",
        "heterotic_primary", "maturity_rm", "n_commercial_hybrids",
        "n_patented_progeny",
    ) if c in df.columns]
    return df[keep].copy()


@st.cache_data(ttl=300, show_spinner=False)
def cached_enriched_catalog():
    """Full catalog + inventor / hybrid span / traits — Catalog page default path."""
    from cornpedia.queries import enrich_catalog, inbred_catalog

    conn = get_conn()
    if conn is None:
        return None
    df = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
    return enrich_catalog(conn, df)


@st.cache_resource(show_spinner=False)
def cached_hybrid_origins():
    """Index of which lines trace to a commercial hybrid (~0.1 s to build)."""
    from cornpedia.hybrid_origins import HybridOrigins

    return HybridOrigins.from_conn(get_conn())
