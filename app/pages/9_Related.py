"""How two lines are related: shared ancestors and expected shared genome."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.latest import load_latest

load_latest()  # before the other imports

from app import theme
from app.dbconn import cached_catalog, data_stamp, get_conn, require_conn
from cornpedia.analysis.related import Pedigrees
from cornpedia.viz.related import relationship_html

theme.apply("How related · Cornpedia")
conn = require_conn()


@st.cache_resource(ttl=3600, show_spinner=False)
def _pedigrees(stamp: tuple) -> Pedigrees:
    return Pedigrees.from_conn(get_conn())


@st.cache_data(ttl=3600, show_spinner=False)
def _lines(stamp: tuple) -> dict:
    rows = get_conn().execute(
        "SELECT id, display_name, slug, pool, heterotic_primary, pedigree_raw FROM inbreds"
    )
    return {r["id"]: dict(r) for r in rows}


catalog = cached_catalog(hide_stubs=True, hide_g2f_context=True)
names = catalog["display_name"].tolist()
id_of = dict(zip(catalog["display_name"], catalog["id"]))
name_of = dict(zip(catalog["slug"], catalog["display_name"]))
slug_of = {name: slug for slug, name in name_of.items()}


def _pick(column, label, key, fallback):
    if key not in st.session_state:
        st.session_state[key] = name_of.get(st.query_params.get(key), fallback)
    name = column.selectbox(label, names, key=key)
    st.query_params[key] = slug_of[name]
    return int(id_of[name])


st.title("How are these two related?")
left, right = st.columns(2)
a, b = _pick(left, "First line", "a", "CV986779"), _pick(right, "Second line", "b", "I285291")
lines, pedigrees = _lines(data_stamp()), _pedigrees(data_stamp())
rel = pedigrees.relationship(a, b)

st.header(rel.label)
if a != b:
    if rel.shared:
        st.markdown(
            "By pedigree, about **{}** of the genome of {} and {} should be the same copy, inherited "
            "from {}.".format(
                "{:.0%}".format(rel.coancestry) if rel.coancestry >= 0.01 else "less than 1%",
                lines[a]["display_name"], lines[b]["display_name"],
                "one shared ancestor" if len(rel.shared) == 1
                else "{} shared ancestors".format(len(rel.shared)),
            )
        )
        st.markdown(relationship_html(rel, lines), unsafe_allow_html=True)
        if len(rel.shared) > 8:
            st.caption("The 8 that matter most are drawn.")
    else:
        for i in (a, b):
            if not pedigrees.parents.get(i):
                st.markdown("{} has no published parents on file.".format(lines[i]["display_name"]))
    st.link_button("Compare their traits", "/Compare?lines={},{}".format(
        lines[a]["slug"], lines[b]["slug"]))
theme.disclaimer(
    "Worked out from pedigrees, not markers. Each line counts as fully inbred, and unknown parents "
    "count as unrelated, so the true figure is usually higher. Real lines vary around the expected "
    "share, because selection and chance decide which segments stay."
)
