"""Landing HUD — breeder questions plus graph insights."""

from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import theme
from app.dbconn import require_conn
from cornpedia.queries import coverage_stats, db_stats, inbred_catalog

try:
    from app.dbconn import cached_catalog
except ImportError:
    def cached_catalog(hide_stubs=True, hide_g2f_context=True):
        return inbred_catalog(
            require_conn(), hide_stubs=hide_stubs, hide_g2f_context=hide_g2f_context
        )
from cornpedia.analysis.insights import (
    admixture_vs_hybrids,
    capture_panel,
    commercial_rm_deltas,
    company_blockbusters,
    company_sca,
    house_protected_inbreds,
    constellation_edges,
    constellation_nodes,
    expiry_window,
    founder_coverage,
    ss_nss_counts,
    unassigned_blockers,
)
from cornpedia.config import AS_OF
from cornpedia.viz.constellation import constellation_figure

@st.cache_data(ttl=180, show_spinner=False)
def _cached_home_graph():
    from cornpedia.analysis.insights import constellation_edges, constellation_nodes
    from app.dbconn import get_conn

    c = get_conn()
    nodes = constellation_nodes(c)
    edges = constellation_edges(c, nodes["id"].tolist() if not nodes.empty else [])
    return nodes, edges


theme.apply("Cornpedia", home_link=False)
conn = require_conn()
stats = db_stats(conn)

theme.hero(
    "CORN<span>PEDIA</span>",
    "Start with a line. The dossier is the home of this app: family tree, "
    "commercial crosses, protection, and an inspectable pair scorer.",
)

theme.kicker("open a dossier")
_cat = cached_catalog(hide_stubs=True, hide_g2f_context=True)
if _cat is None:
    _cat = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
_names = _cat["display_name"].tolist() if not _cat.empty else []
if _names:
    _pick = st.selectbox("Look up a line", _names, index=_names.index("I294213") if "I294213" in _names else 0)
    if st.button("Open dossier", type="primary"):
        slug = _cat.loc[_cat["display_name"] == _pick, "slug"].iloc[0]
        theme.open_inbred(slug)

c1, c2, c3, c4 = st.columns(4)
c1.markdown(theme.hud("inbreds", f"{stats['inbreds']:,}", "SS {} · NSS {}".format(stats.get("ss", "—"), stats.get("nss", "—"))), unsafe_allow_html=True)
c2.markdown(theme.hud("hybrids", f"{stats['hybrids']:,}", "patented + disclosed · G2F excluded"), unsafe_allow_html=True)
c3.markdown(
    theme.hud(
        "G2F typed",
        f"{stats.get('g2f_typed', 0):,}",
        "{} context-only · {} plots".format(stats.get("g2f_context", "—"), stats.get("g2f_plots", 0)),
    ),
    unsafe_allow_html=True,
)
c4.markdown(theme.hud("as of", stats.get("as_of") or "—", "protection clock"), unsafe_allow_html=True)
st.caption(coverage_stats(conn)["note"])

st.write("")
q1, q2 = st.columns(2)
with q1:
    st.markdown(
        '<div class="qcard"><div class="idx">Q01  ·  PROGENY IMPACT</div>'
        "<h3>How many patented progeny did this inbred create?</h3>"
        "<p>Walk the pedigree DAG. Count children and deeper descendants that carry "
        "a utility patent. Sort the catalog by that signal.</p></div>",
        unsafe_allow_html=True,
    )
with q2:
    st.markdown(
        '<div class="qcard"><div class="idx">Q02  ·  HYBRID FOOTPRINT</div>'
        "<h3>How many commercial hybrids — and with whom?</h3>"
        "<p>Opposite-pool pair scorer: founder blood, ΔRM nick, relatives of winners, "
        "FTO, kinship. G2F testers never count as commercial hybrids.</p></div>",
        unsafe_allow_html=True,
    )

home_view = st.radio(
    "Home view",
    ["Landscape", "Blockbusters", "Expiry"],
    horizontal=True,
    label_visibility="collapsed",
    key="home_view",
)

# ---------------------------------------------------------------------------
# Landscape
# ---------------------------------------------------------------------------
if home_view == "Landscape":
    theme.kicker("heterotic constellation")
    st.caption(
        "SS left, NSS right. Force layout on the commercial hybrid graph (G2F omitted). "
        "Node size = patented progeny + hybrids. Click a hub to open its dossier."
    )
    nodes, edges = _cached_home_graph()
    fig_brain = constellation_figure(nodes, edges)
    event = st.plotly_chart(
        fig_brain,
        use_container_width=True,
        on_select="rerun",
        selection_mode="points",
        key="brain",
    )
    slug = None
    try:
        pts = event.selection.points if event is not None else []
        if pts:
            raw = pts[0].get("customdata")
            if isinstance(raw, (list, tuple)):
                slug = raw[0] if raw else None
            else:
                slug = raw
    except Exception:
        slug = None
    if slug and st.session_state.get("_brain_slug") != slug:
        st.session_state._brain_slug = slug
        theme.open_inbred(slug)

    counts = ss_nss_counts(conn)
    cov = founder_coverage(conn)
    n_lines = int(cov.get("n_lines") or 0)
    n_asg = int(cov.get("n_assigned") or 0)
    st.caption(
        "Patented hybrid parents: {:,} SS×NSS + {:,} NSS×SS vs {:,} same-pool. "
        "Iodent as female is still NSS × SS. Founder path on {:,} / {:,} commercial inbreds ({:.0%}).".format(
            int(counts.get("ss_nss") or 0), int(counts.get("nss_ss") or 0), int(counts.get("same") or 0),
            n_asg, n_lines, (n_asg / n_lines) if n_lines else 0,
        )
    )

    n1, n2 = st.columns(2)
    with n1:
        theme.kicker("what actually nicks")
        dlt = commercial_rm_deltas(conn)
        if dlt.empty:
            st.info("No commercial pairs with both RMs.")
        else:
            fig = px.histogram(
                dlt, x="delta_rm", nbins=20,
                title="|ΔRM| on commercial pairs (female listed as FEMALE)",
                color_discrete_sequence=["#C6F54A"],
            )
            fig.update_layout(height=320, xaxis_title="|female RM − male RM|", yaxis_title="pairs")
            st.plotly_chart(fig, use_container_width=True)
            share = float((dlt["delta_rm"] <= 6).mean())
            st.caption("{:.0%} of commercial pairs sit at ΔRM ≤ 6. ΔRM ≥ 12 is a red flag.".format(share))

    with n2:
        theme.kicker("admixture as a heterosis tax")
        adm = admixture_vs_hybrids(conn)
        if adm.empty:
            st.info("No admixture scores yet.")
        else:
            plot = adm[adm["n_commercial_hybrids"] > 0]
            if plot.empty:
                plot = adm
            fig = px.scatter(
                plot, x="admixture", y="n_commercial_hybrids", color="pool",
                hover_name="display_name",
                title="Opposite-pool admixture vs commercial hybrids",
                color_discrete_map={"SS": "#C6F54A", "NSS": "#3EE0C5", "mixed": "#F5C14A"},
            )
            fig.update_layout(height=320)
            st.plotly_chart(fig, use_container_width=True)
            nss_tax = adm[(adm["pool"] == "NSS") & (adm["admixture"] >= 0.10)]
            st.caption(
                "{} NSS lines with ≥10% SS blood (PHP02 is the ~9% B14 calibration). "
                "High same-pool leak is a warning onto a BSSS female.".format(len(nss_tax))
            )

    theme.kicker("capture / recycling detector")
    st.caption("≥25% expected contribution from a Pioneer/Holden founder — clones of the same haplotype.")
    cap = capture_panel(conn)
    if cap.empty:
        st.info("No capture paths at ≥25%.")
    else:
        show = cap.head(40).rename(columns={
            "display_name": "inbred", "protection_status": "status",
            "pedigree_raw": "pedigree", "n_patented_progeny": "pat. progeny",
            "n_commercial_hybrids": "hybrids",
        })
        st.dataframe(
            show[["inbred", "pool", "status", "founder", "contribution", "pedigree", "pat. progeny"]],
            use_container_width=True, hide_index=True, height=280,
        )

    theme.kicker("founder gaps still open")
    st.caption(
        "LH123 is a Lancaster founder (LH123HT = same line; self of Pioneer 3535 ≈ Mo17 × Oh43). "
        "LH51 → Mo17; LH38 → Oh43; H99 → Oh43; LH59 → ¾ Mo17 + ¼ H99; LH185 = LH59 / LH123. "
        "Monsanto tropical prefixes (PA2121, M37AZ-25, BA208, M3ZN-1, PZ7012) are one Tropical group."
    )
    blockers = unassigned_blockers(conn)
    if blockers.empty:
        st.caption("No remaining high-degree unassigned parents.")
    else:
        st.dataframe(blockers, use_container_width=True, hide_index=True, height=240)

    theme.kicker("catalog pulse  ·  commercial only")
    df = inbred_catalog(conn, hide_stubs=True, hide_g2f_context=True)
    top = df.sort_values("n_commercial_hybrids", ascending=False).head(14)
    fig = px.bar(
        top.sort_values("n_commercial_hybrids"),
        x="n_commercial_hybrids", y="display_name", color="protection_status",
        orientation="h", title="Highest commercial hybrid counts (G2F excluded)",
        color_discrete_map={
            "on-patent": "#FF6B3D", "on-pvp": "#F5C14A", "off-patent": "#86EFAC",
            "ex-pvp": "#5EEAD4", "never-protected": "#64748B", "pending-pvp": "#A78BFA",
        },
    )
    fig.update_layout(height=420, yaxis_title="", xaxis_title="disclosed hybrids")
    st.plotly_chart(fig, use_container_width=True)

elif home_view == "Blockbusters":
    RM_ORDER = [
        "Very early (75–87)",
        "Early (88–92)",
        "Mid-early (93–102)",
        "Mid (103–107)",
        "Mid-late (108–113)",
        "Late (114–125)",
    ]
    HOUSES = ["Pioneer", "Bayer", "Holden", "Syngenta", "Mycogen"]
    theme.kicker("company blockbusters")
    st.caption(
        "Ranked by patented progeny + patented hybrids. Syngenta does not patent "
        "hybrids — their commercial lines show up as on-patent inbreds, not hybrid "
        "counts. Within-house SCA is patented hybrid counts by female group × male "
        "group, so that panel is thin for Syngenta."
    )
    bb = company_blockbusters(conn)
    sca = company_sca(conn)
    house = st.selectbox("House", HOUSES, index=0)
    house_bb = bb[bb["company"] == house] if not bb.empty else bb
    house_sca = sca[sca["company"] == house] if not sca.empty else sca

    m1, m2, m3 = st.columns(3)
    m1.metric("impact lines", 0 if house_bb.empty else len(house_bb))
    m2.metric(
        "patented progeny (sum)",
        0 if house_bb.empty else int(house_bb["n_patented_progeny"].fillna(0).sum()),
    )
    m3.metric(
        "patented hybrids (sum)",
        0 if house_bb.empty else int(house_bb["n_patented_hybrids"].fillna(0).sum()),
    )

    theme.kicker("key lines by RM band")
    if house_bb.empty:
        st.info("No patented-progeny / patented-hybrid lines folded to this house.")
    else:
        for band in RM_ORDER:
            slice_ = house_bb[house_bb["rm_band"] == band].head(8)
            if slice_.empty:
                continue
            st.markdown("**{}**".format(band))
            view = slice_.rename(columns={
                "display_name": "inbred",
                "heterotic_primary": "group",
                "pedigree_raw": "pedigree",
                "n_patented_progeny": "pat. progeny",
                "n_patented_hybrids": "pat. hybrids",
                "maturity_rm": "RM",
            })
            cols = ["inbred", "pool", "group", "RM", "pedigree", "pat. progeny", "pat. hybrids"]
            st.dataframe(view[cols], use_container_width=True, hide_index=True, height=220)

        unbanded = house_bb[house_bb["rm_band"].isna()].head(10)
        if not unbanded.empty:
            st.markdown("**RM not scored**")
            view = unbanded.rename(columns={
                "display_name": "inbred",
                "heterotic_primary": "group",
                "pedigree_raw": "pedigree",
                "n_patented_progeny": "pat. progeny",
                "n_patented_hybrids": "pat. hybrids",
            })
            st.dataframe(
                view[["inbred", "pool", "group", "pedigree", "pat. progeny", "pat. hybrids"]],
                use_container_width=True, hide_index=True, height=220,
            )

    theme.kicker("on-patent inbreds  ·  including no-progeny lines")
    st.caption(
        "The inbred itself is the protected product. This is how Syngenta key males "
        "(KCJ6586, KJC5360, …) show up — they have a utility patent but no patented hybrids."
    )
    prot = house_protected_inbreds(conn)
    house_prot = prot[prot["company"] == house] if not prot.empty else prot
    if house_prot.empty:
        st.info("No on-patent / on-PVP inbreds folded to this house.")
    else:
        view = house_prot.head(40).rename(columns={
            "display_name": "inbred",
            "heterotic_primary": "group",
            "pedigree_raw": "pedigree",
            "protection_status": "status",
            "n_patented_progeny": "pat. progeny",
            "maturity_rm": "RM",
            "patent_no": "patent",
            "patent_expires": "expires",
        })
        cols = ["inbred", "pool", "group", "RM", "status", "patent", "expires", "pedigree", "pat. progeny"]
        st.dataframe(view[cols], use_container_width=True, hide_index=True, height=320)
        st.caption("{:,} protected inbreds folded to {}.".format(len(house_prot), house))

    theme.kicker("within-house combining pattern")
    if house_sca.empty:
        st.info(
            "No patented hybrids with an assignee that folds to this house. "
            "Expected for Syngenta — they patent inbreds, not finished hybrids."
        )
    else:
        pivot = house_sca.pivot_table(
            index="female_group", columns="male_group", values="n_hybrids",
            aggfunc="sum", fill_value=0,
        )
        fig = px.imshow(
            pivot,
            color_continuous_scale="YlGnBu",
            title="{} patented hybrids · female group × male group".format(house),
            aspect="auto",
        )
        fig.update_layout(height=420, xaxis_title="male group", yaxis_title="female group")
        st.plotly_chart(fig, use_container_width=True)
        st.dataframe(
            house_sca.sort_values("n_hybrids", ascending=False).head(24),
            use_container_width=True, hide_index=True, height=260,
        )

# ---------------------------------------------------------------------------
# Expiry
# ---------------------------------------------------------------------------
elif home_view == "Expiry":
    theme.kicker("expiry fuse  ·  last 12 months  ·  next 12 months")
    st.caption(
        "Key patent/PVP roll-offs. Ranked by patented progeny + patented hybrids — "
        "the lines that actually moved commercial pedigrees. Pedigree sits after the name."
    )
    _past_start = AS_OF - timedelta(days=365)
    _next_end = AS_OF + timedelta(days=365)
    expired = expiry_window(conn, _past_start, AS_OF)
    upcoming = expiry_window(conn, AS_OF, _next_end)

    def _expiry_view(df):
        if df is None or df.empty:
            return df
        out = df.copy()
        out["inbred"] = out.apply(
            lambda r: "{}  ({})".format(r["display_name"], r["pedigree_raw"])
            if r.get("pedigree_raw") else r["display_name"],
            axis=1,
        )
        return out.rename(columns={
            "expiration_date": "expires",
            "n_patented_progeny": "pat. progeny",
            "n_patented_hybrids": "pat. hybrids",
            "protection_status": "status",
        })[
            ["inbred", "pool", "kind", "number", "expires", "pat. progeny", "pat. hybrids", "status"]
        ]

    _show_exp = _expiry_view(expired)
    _show_up = _expiry_view(upcoming)

    ex1, ex2 = st.columns(2)
    with ex1:
        st.markdown("**Expired in the last 12 months**")
        if expired.empty:
            st.info("No recorded expirations in the past year.")
        else:
            st.caption("{:,} records · sorted by progeny + patented hybrids".format(len(expired)))
            st.dataframe(
                _show_exp.head(40),
                use_container_width=True, hide_index=True, height=420,
            )
    with ex2:
        st.markdown("**Expires in the next 12 months**")
        if upcoming.empty:
            st.info("No recorded expirations in the coming year.")
        else:
            st.caption("{:,} records · public-breeding watch list".format(len(upcoming)))
            st.dataframe(
                _show_up.head(40),
                use_container_width=True, hide_index=True, height=420,
            )

theme.disclaimer()
