from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import require_conn
from cornpedia.config import DB_PATH
from cornpedia.queries import hybrid_catalog, inbred_catalog

theme.apply("Export · Cornpedia")
conn = require_conn()
theme.kicker("export  ·  provenance-preserving")
st.title("Take the graph with you")

cat = inbred_catalog(conn)
hy = hybrid_catalog(conn)
st.write("Inbreds {:,} · Hybrids {:,}".format(len(cat), len(hy)))

c1, c2, c3 = st.columns(3)
c1.download_button("Inbred catalog CSV", cat.to_csv(index=False), "cornpedia_inbreds.csv", "text/csv")
c2.download_button("Hybrid catalog CSV", hy.to_csv(index=False), "cornpedia_hybrids.csv", "text/csv")
if DB_PATH.exists():
    if c3.button("Prepare SQLite file"):
        st.session_state["_sqlite_bytes"] = DB_PATH.read_bytes()
    if st.session_state.get("_sqlite_bytes"):
        c3.download_button(
            "Full SQLite database",
            st.session_state["_sqlite_bytes"],
            "cornpedia.sqlite",
            "application/vnd.sqlite3",
        )

edges = conn.execute(
    """
    SELECT c.display_name AS child, p.display_name AS parent, e.role, e.contribution
    FROM pedigree_edges e
    JOIN inbreds c ON c.id = e.child_id
    LEFT JOIN inbreds p ON p.id = e.parent_id
    """
).fetchall()
edf = pd.DataFrame([dict(r) for r in edges])
st.download_button("Pedigree edges CSV", edf.to_csv(index=False), "cornpedia_pedigree_edges.csv", "text/csv")

st.markdown("**First build (patents and corrections were added later)**")
snaps = conn.execute("SELECT * FROM snapshots ORDER BY id DESC").fetchall()
theme.table(pd.DataFrame([dict(s) for s in snaps]))
