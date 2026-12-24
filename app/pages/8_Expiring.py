from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import require_conn
from cornpedia.analysis.insights import expiry_window
from cornpedia.config import AS_OF

theme.apply("Expiring protection · Cornpedia")
conn = require_conn()
st.title("Expiring protection")
st.caption(
    "Patents and plant variety certificates that ended in the last 12 months or end in the next 12, "
    "counted from {:%B %d, %Y}. Lines with the most patented progeny and hybrids come first. "
    "A line can hold another patent that is still in force, so check its status.".format(AS_OF)
)
YEAR = timedelta(days=365)
for tab, start, end in zip(
    st.tabs(["Ending soon", "Just ended"]), (AS_OF, AS_OF - YEAR), (AS_OF + YEAR, AS_OF)
):
    with tab:
        found = expiry_window(conn, start, end)
        if found.empty:
            st.info("No protection on file ends in this period.")
            continue
        view = found.assign(open="/Dossier?slug=" + found["slug"]).rename(columns={
            "display_name": "line", "expiration_date": "ends", "protection_status": "status",
            "pedigree_raw": "pedigree", "n_patented_progeny": "patented progeny",
            "n_patented_hybrids": "patented hybrids",
        })
        st.dataframe(
            view[["line", "pool", "kind", "number", "ends", "status", "patented progeny",
                  "patented hybrids", "pedigree", "open"]],
            width="stretch", hide_index=True, height=560,
            column_config={"open": st.column_config.LinkColumn("record", display_text="Open")},
        )
theme.disclaimer()
