"""Streamlit connections to the Cornpedia SQLite file."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.latest import code_version
from cornpedia.config import DATA, DB_PATH
from cornpedia.db import connect_read_only
from cornpedia.files import file_stamp
from cornpedia.status import bring_up_to_date, today


_local = threading.local()


def data_stamp() -> tuple:
    """What the pages are drawn from: the code, the database, the curated lists and the day.

    A new version of the site replaces these files while it is running. So every cached
    function under ``app`` takes this stamp first, and is worked out again once it changes.
    """
    lists = sorted((DATA / "curated").glob("*.csv"))
    return (code_version(), today().isoformat(), *(file_stamp(path) for path in (DB_PATH, *lists)))


def get_conn():
    """This thread's connection, opened on first use; None before the first build.

    Each page run has its own thread. One connection shared by all of them fails
    with "bad parameter or other API misuse" when two people load a page at once.
    An open connection keeps reading a file that has been replaced, so a new one is opened then,
    and each day, because protection status moves with the date.
    """
    if not DB_PATH.exists():
        return None
    opened = (file_stamp(DB_PATH), today())
    if getattr(_local, "conn", None) is None or _local.opened != opened:
        # The old one is not closed here, because the page that is running may still hold it.
        _local.conn = connect_read_only(DB_PATH)
        bring_up_to_date(_local.conn)
        _local.conn.execute("PRAGMA query_only = ON")  # nor does a page write to the temporary view
        _local.opened = opened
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


def cached_catalog(hide_stubs: bool = True, hide_g2f_context: bool = True):
    """Lightweight catalog for pickers — avoids a full table scan on every rerun."""
    return _catalog(data_stamp(), hide_stubs, hide_g2f_context)


@st.cache_data(ttl=180, show_spinner=False)
def _catalog(stamp: tuple, hide_stubs: bool, hide_g2f_context: bool):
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


def cached_enriched_catalog():
    """Full catalog + patent details / hybrid span / traits — Catalog page default path."""
    return _enriched_catalog(data_stamp())


@st.cache_data(ttl=300, show_spinner=False)
def _enriched_catalog(stamp: tuple):
    from cornpedia.queries import enrich_catalog, inbred_catalog

    conn = get_conn()
    if conn is None:
        return None
    df = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
    return enrich_catalog(conn, df)


def cached_hybrid_origins():
    """Index of which lines trace to a commercial hybrid (~0.1 s to build)."""
    return _hybrid_origins(data_stamp())


@st.cache_resource(ttl=3600, show_spinner=False)
def _hybrid_origins(stamp: tuple):
    from cornpedia.hybrid_origins import HybridOrigins

    return HybridOrigins.from_conn(get_conn())


def cached_pool_mix():
    """Each line's expected share from its own and the opposing pool (~0.2 s to build)."""
    return _pool_mix(data_stamp())


@st.cache_resource(ttl=3600, show_spinner=False)
def _pool_mix(stamp: tuple):
    from cornpedia.analysis.admixture import PoolMix

    return PoolMix.from_conn(get_conn())


def cached_measured():
    """One believable value per line and trait (~0.2 s to build)."""
    return _measured(data_stamp())


@st.cache_resource(ttl=3600, show_spinner=False)
def _measured(stamp: tuple):
    from cornpedia.analysis.measured import Measured

    return Measured.from_conn(get_conn())


def cached_families():
    """Lines beside their parents, what parents pass on, and look-alikes."""
    return _families(data_stamp())


@st.cache_resource(ttl=3600, show_spinner=False)
def _families(stamp: tuple):
    from cornpedia.analysis.families import Families

    return Families.from_conn(get_conn(), cached_measured())


def cached_trait_layers():
    """The traits the map can be coloured by, for colouring a family tree the same way."""
    return _trait_layers(data_stamp())


@st.cache_resource(ttl=3600, show_spinner=False)
def _trait_layers(stamp: tuple):
    from cornpedia.maturity import COLUMNS
    from cornpedia.viz.galaxy import trait_layers

    lines = {
        r["id"]: dict(r)
        for r in get_conn().execute("SELECT id, {} FROM inbreds".format(", ".join(COLUMNS)))
    }
    return [t for t in trait_layers(lines, cached_measured()) if not t["key"].startswith("h_")]
