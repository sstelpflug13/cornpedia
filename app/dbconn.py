"""Streamlit connections to the Cornpedia SQLite file."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cornpedia.config import DB_PATH
from cornpedia.db import connect, ensure_columns
from cornpedia.status import bring_up_to_date


_local = threading.local()


def get_conn():
    """This thread's connection, opened on first use; None before the first build.

    Each page run has its own thread. One connection shared by all of them fails
    with "bad parameter or other API misuse" when two people load a page at once.
    """
    if not DB_PATH.exists():
        return None
    if getattr(_local, "conn", None) is None:
        _local.conn = connect(DB_PATH)
        ensure_columns(_local.conn)
        bring_up_to_date(_local.conn)
        _local.conn.execute("PRAGMA query_only = ON")  # no page has a reason to write
    return _local.conn


def require_conn():
    conn = get_conn()
    if conn is None:
        st.error(
            "Database not built yet. From the project root run "
            "`python -m cornpedia.ingest.build` then reload."
        )
        st.stop()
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
    """Full catalog + patent details / hybrid span / traits — Catalog page default path."""
    from cornpedia.queries import enrich_catalog, inbred_catalog

    conn = get_conn()
    if conn is None:
        return None
    df = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
    return enrich_catalog(conn, df)


@st.cache_resource(ttl=3600, show_spinner=False)  # holds protection status, which moves with the date
def cached_hybrid_origins():
    """Index of which lines trace to a commercial hybrid (~0.1 s to build)."""
    from cornpedia.hybrid_origins import HybridOrigins

    return HybridOrigins.from_conn(get_conn())


@st.cache_resource(show_spinner=False)
def cached_pool_mix():
    """Each line's expected share from its own and the opposing pool (~0.2 s to build)."""
    from cornpedia.analysis.admixture import PoolMix

    return PoolMix.from_conn(get_conn())


@st.cache_resource(show_spinner=False)
def cached_measured():
    """One believable value per line and trait (~0.2 s to build)."""
    from cornpedia.analysis.measured import Measured

    return Measured.from_conn(get_conn())


@st.cache_resource(ttl=3600, show_spinner=False)  # holds protection status, which moves with the date
def cached_families():
    """Lines beside their parents, what parents pass on, and look-alikes."""
    from cornpedia.analysis.families import Families

    return Families.from_conn(get_conn(), cached_measured())


@st.cache_resource(show_spinner=False)
def cached_trait_layers():
    """The traits the map can be coloured by, for colouring a family tree the same way."""
    from cornpedia.maturity import COLUMNS
    from cornpedia.viz.galaxy import trait_layers

    lines = {
        r["id"]: dict(r)
        for r in get_conn().execute("SELECT id, {} FROM inbreds".format(", ".join(COLUMNS)))
    }
    return [t for t in trait_layers(lines, cached_measured()) if not t["key"].startswith("h_")]
