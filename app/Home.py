"""Home: every line on one map, and the profile of the line you pick."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.latest import load_latest

load_latest()  # before the other imports

from app import theme
from app.dbconn import data_stamp, get_conn, require_conn
from cornpedia.viz.galaxy import galaxy_data, galaxy_html


@st.cache_data(ttl=3600, show_spinner="Placing the lines")
def _page(stamp: tuple) -> str:
    return galaxy_html(galaxy_data(get_conn()))


theme.full_page("Cornpedia")
require_conn()
theme.html_frame(_page(data_stamp()), height=860)
