"""One line on one printable page. Reached from the line's record."""

from __future__ import annotations

import html
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.latest import load_latest

load_latest()  # before the other imports

from app import theme
from app.dbconn import cached_measured, require_conn
from cornpedia.queries import get_inbred
from cornpedia.viz.card import card_html

theme.apply("Card · Cornpedia")
conn = require_conn()
slug = theme.query_slug()
line = get_inbred(conn, slug) if slug else None
if line is None:
    st.info("Find a line in the search box, then choose One-page card on its record.")
    st.stop()
st.markdown(
    '<a href="/Dossier?slug={}" target="_self">Back to the full record of {}</a>'.format(
        html.escape(line["slug"], quote=True), html.escape(line["display_name"])),
    unsafe_allow_html=True,
)
theme.html_frame(card_html(conn, line, cached_measured()), height=1060)
