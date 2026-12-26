"""Lines whose last patent or certificate has just ended or ends soon."""

from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.latest import load_latest

load_latest()  # before the other imports

from app import theme
from app.dbconn import data_stamp, get_conn, require_conn
from cornpedia.analysis.free_dates import free_dates
from cornpedia.config import AS_OF
from cornpedia.status import today as now
from cornpedia.viz.newly_free import newly_free_html

theme.apply("Newly free · Cornpedia")
require_conn()


@st.cache_data(ttl=3600, show_spinner=False)
def _lines(stamp: tuple) -> pd.DataFrame:
    return free_dates(get_conn())


lines = _lines(data_stamp())
day = now()
today, year = day.isoformat(), timedelta(days=365)
soon = lines[lines["ends"].between(today, (day + year).isoformat())]
past = lines[(lines["ends"] < today) & (lines["ends"] >= (day - year).isoformat())]

st.title("Newly free lines")
st.markdown(
    "**{}** lines lost their last patent or certificate in the past year, and **{}** more will "
    "in the next. Each dot is a line on the date when nothing on file protects it any longer.".format(
        len(past), len(soon)
    )
)
theme.html_frame(newly_free_html(lines, day), height=660)

window = st.segmented_control(
    "Show as a table", ["Next 12 months", "Past 12 months", "All dates"], default="Next 12 months"
)
shown = {"Past 12 months": past, "All dates": lines}.get(window, soon)
if window != "All dates":
    shown = shown.sort_values(["n_patented_progeny", "n_patented_hybrids"], ascending=False)
view = pd.DataFrame({
    "Line": shown["display_name"], "Free after": shown["ends"],
    "Last to end": shown["kind"].map({"patent": "Patent ", "pvp": "PVP "}) + shown["number"].fillna(""),
    "Side": shown["pool"], "Group": shown["heterotic_primary"], "Company": shown["company"],
    "RM": shown["rm"], "RM from": shown["rm_basis"], "Patented progeny": shown["n_patented_progeny"],
    "Patented hybrids": shown["n_patented_hybrids"], "Pedigree": shown["pedigree_raw"],
    "Record": "/Dossier?slug=" + shown["slug"],
})
st.dataframe(
    view, width="stretch", hide_index=True, height=460,
    column_config={
        "RM": st.column_config.NumberColumn(format="%d"),
        "Record": st.column_config.LinkColumn(display_text="Open"),
    },
)
st.download_button("Download this table (CSV)", view.to_csv(index=False), "newly_free.csv", "text/csv")
theme.disclaimer(
    "Dates count from {:%B %d, %Y} and cover only records held here, which run to {:%B %d, %Y}. Lines with any record that has "
    "no end date are left out. A few patents carry a terminal disclaimer and can end earlier. A trait or a hybrid made with a line can have a patent of its own. "
    "This is not legal advice.".format(day, AS_OF)
)
