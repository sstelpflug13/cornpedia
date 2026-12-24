from __future__ import annotations

import sys
from pathlib import Path

import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import cached_catalog, require_conn
from cornpedia.analysis.recommend import WEIGHTS, breeding_cards, heterotic_matrix
from cornpedia.queries import get_inbred, inbred_catalog

theme.apply("Recommend · Cornpedia")
conn = require_conn()
theme.kicker("pair scorer  ·  inspectable")
st.title("Complementary partners")
st.caption(
    "Weighted sum, not a black box. Relatives of winners are the largest term: "
    "if A×B was patented, A's progeny and half-sibs inherit that nick. "
    "pool/founder {pool_founder:.0%} · ΔRM {rm_nick:.0%} · relatives {relatives:.0%} · "
    "FTO {fto_role:.0%} · kinship complement {kinship_comp:.0%} · trait fit {trait_fit:.0%}. "
    "Iodent-as-female is still NSS × SS. G2F testers are never commercial partners.".format(**WEIGHTS)
)

hm = heterotic_matrix(conn)
if not hm.empty:
    pivot = hm.pivot_table(index="female_group", columns="male_group", values="n_hybrids", fill_value=0)
    fig = px.imshow(
        pivot, color_continuous_scale=theme.SEQUENTIAL, aspect="auto", text_auto=True,
        title="Hybrids on file by heterotic pairing",
    )
    fig.update_layout(height=340, xaxis_title="male group", yaxis_title="female group")
    theme.chart(fig)

cat = cached_catalog(hide_stubs=True, hide_g2f_context=True)
if cat is None or cat.empty:
    cat = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
names = cat["display_name"].tolist()
slug_of = dict(zip(cat["display_name"], cat["slug"]))
id_of = dict(zip(cat["display_name"], cat["id"])) if "id" in cat.columns else {}

qp = theme.query_slug()
default = 0
if qp:
    rec0 = get_inbred(conn, qp)
    if rec0 and rec0["display_name"] in names:
        default = names.index(rec0["display_name"])

choice = st.selectbox("Focal inbred", names, index=min(default, max(len(names) - 1, 0)))
focal_slug = slug_of.get(choice)
if "id" in cat.columns:
    iid = int(cat.loc[cat["display_name"] == choice, "id"].iloc[0])
else:
    rec = get_inbred(conn, focal_slug)
    iid = int(rec["id"])

if st.session_state.get("_rec_iid") != iid:
    with st.spinner("Scoring opposite-pool partners…"):
        st.session_state._rec_cards = breeding_cards(conn, iid, n_partners=12)
        st.session_state._rec_iid = iid
cards = st.session_state.get("_rec_cards") or []

proven = [c for c in cards if c.get("proven")]
spec = [c for c in cards if c.get("speculative")]
other = [c for c in cards if not c.get("proven") and not c.get("speculative")]


def _pair_actions(card, key_prefix):
    st.markdown(theme.pair_card_html(card), unsafe_allow_html=True)
    a, c = st.columns(2)
    pslug = card.get("partner_slug")
    if pslug and a.button("Open {}".format(card.get("partner")), key=key_prefix + "_p"):
        theme.open_inbred(pslug)
    if focal_slug and pslug and c.button("Map this pair", key=key_prefix + "_m"):
        st.query_params["slug"] = focal_slug
        st.query_params["partner"] = pslug
        try:
            st.switch_page("pages/8_Adaptation_Map.py")
        except Exception:
            st.rerun()


if focal_slug and st.button("Open {}".format(choice), key="open_focal"):
    theme.open_inbred(focal_slug)

st.subheader("Proven — patented / disclosed hybrids")
st.caption("These pairs exist in the commercial graph. Highest weight goes to exact hits and to progeny / half-sibs of those partners.")
if not proven:
    st.info("No exact disclosed hybrid among the scored candidates.")
for i, card in enumerate(proven[:6]):
    _pair_actions(card, "pr{}".format(i))

st.subheader("Speculative — across company pools")
st.caption("No disclosed hybrid of this exact pair. House of the partner ≠ house of the focal.")
if not spec:
    st.info("No cross-company candidates in this cut.")
for i, card in enumerate(spec[:6]):
    _pair_actions(card, "sp{}".format(i))

if other:
    with st.expander("Other scored same-house guesses"):
        for i, card in enumerate(other[:4]):
            _pair_actions(card, "ot{}".format(i))
