"""The look shared by every page: colours, type, top bar, tables and small parts."""

from __future__ import annotations

import html
from pathlib import Path

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

from cornpedia.viz import colours
from cornpedia.viz.brand import logo_img

STATIC = Path(__file__).resolve().parent / "static"
FAVICON_PATH = STATIC / "favicon.png"

# Group and company colours live in ``cornpedia/viz/colours.py``. Gold is the site's own accent, for charts
# that show neither; pink and blue are kept for Stiff Stalk and Non-Stiff Stalk.
GOLD = "#e0a51c"
SERIES = [GOLD, "#7fc08a", "#b79cf2", "#f08a5d"]
INK, SOFT, PANEL, LINE = "#f5efe3", "#b4aca0", "#0b0a0f", "#322e38"
# Dark to bright in one hue, so "more" always reads as brighter on this background.
SEQUENTIAL = [[0.0, "#1b1820"], [0.35, "#5c4413"], [0.7, "#b98517"], [1.0, "#ffd978"]]

CSS = colours.paint("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Figtree:wght@400;500;600;700&family=Young+Serif&display=swap');
:root {
  --bg: #0b0a0f; --panel: #15131a; --raised: #211e28; --ink: #f5efe3; --soft: #b4aca0;
  --line: #322e38; --edge: #57505f; --gold: #e0a51c; --ss: @SS@; --iodent: @IODENT@; --nss: @NSS@; --focus: #5b9ee6;
}
html, body, .stApp, [data-testid="stAppViewContainer"] {
  background: var(--bg) !important; color: var(--ink);
  font-family: Figtree, system-ui, sans-serif;
}
[data-testid="stHeader"] { background: transparent; height: 0; min-height: 0; }
[data-testid="stToolbar"], [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
[data-testid="stExpandSidebarButton"] { display: none !important; }
.block-container, [data-testid="stMainBlockContainer"] {
  max-width: 1360px; padding: 10px clamp(16px, 3vw, 44px) 64px;
}
h1, h2, h3 {
  font-family: "Young Serif", Georgia, serif !important; font-weight: 400 !important;
  letter-spacing: 0 !important; color: var(--ink); font-variant-numeric: lining-nums;
}
h1 { font-size: clamp(30px, 3.4vw, 44px) !important; line-height: 1.12 !important; }
h2 { font-size: 28px !important; }
h3 { font-size: 23px !important; }
p, li, label, .stMarkdown { font-size: 16px; line-height: 1.5; }
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {
  color: var(--soft) !important; font-size: 15px; max-width: 66ch; text-wrap: pretty; opacity: 1;
}
a, .stMarkdown a { color: var(--ink); text-underline-offset: 3px; }
a:hover { color: var(--gold); }
:focus-visible { outline: 3px solid var(--focus) !important; outline-offset: 2px; }
hr { border: 0; border-top: 1px solid var(--line); }

/* The same bar as on the home page */
.cp-bar { display: flex; align-items: center; gap: 4px 22px; min-height: 46px; }
.cp-bar .logo {
  font: 400 23px "Young Serif", Georgia, serif; display: flex; gap: 9px; align-items: center;
  text-decoration: none; color: var(--ink); white-space: nowrap;
}
.cp-bar nav { display: flex; gap: 20px; }
.cp-bar nav a, .cp-bar summary {
  color: var(--soft); text-decoration: none; font-size: 15px; padding: 10px 0; white-space: nowrap;
}
.cp-bar nav a.rest { display: none; }
.cp-bar details { position: relative; }
.cp-bar summary { cursor: pointer; list-style: none; }
.cp-bar summary::-webkit-details-marker { display: none; }
.cp-bar summary::after { content: " ▾"; }
.cp-bar details div { position: absolute; left: -16px; top: 42px; z-index: 99; min-width: 150px; padding: 6px 16px;
  display: flex; flex-direction: column; background: var(--panel); border: 1px solid var(--line);
  border-radius: 12px; box-shadow: 0 2px 6px #0006, 0 14px 40px #000a; }
.cp-bar nav a:hover, .cp-bar summary:hover { color: var(--ink); }
.cp-bar nav a.here, .cp-bar summary.here { color: var(--ink); box-shadow: inset 0 -2px var(--gold); }
.cp-hits { display: flex; flex-direction: column; background: var(--panel); border: 1px solid var(--line);
  border-radius: 12px; padding: 6px; }
.cp-hits a { display: flex; justify-content: space-between; gap: 12px; padding: 8px 10px;
  border-radius: 7px; text-decoration: none; }
.cp-hits a:hover { background: var(--raised); color: var(--ink); }
.cp-hits span { color: var(--soft); font-size: 14px; text-align: right; }

.badge {
  display: inline-block; padding: 3px 11px; border-radius: 99px; white-space: nowrap;
  font: 500 14px/1.4 Figtree, sans-serif; border: 1px solid var(--edge); color: var(--ink);
  background: var(--panel); vertical-align: middle;
}
.badge::before {
  content: ""; display: inline-block; width: 8px; height: 8px; border-radius: 50%;
  margin-right: 7px; background: var(--dot, #968d82);
}
.badge-SS { --dot: var(--ss); }
.badge-NSS { --dot: var(--nss); }
.badge-Iodent { --dot: var(--iodent); }
.badge-on-patent, .badge-on-pvp { --dot: #f08a5d; }
.badge-pending-pvp { --dot: #b79cf2; }
.badge-off-patent, .badge-ex-pvp, .badge-never-protected { --dot: #7fc08a; }
.badge-no-record { border-style: dashed; }
.badge-g2f::before, .badge-low::before, .badge-medium::before, .badge-high::before { display: none; }
.muted { color: var(--soft); font-size: 15px; }
.co-dot { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 7px; }

.ft-wrap { overflow: auto; margin: 2px 0 14px; max-height: 82vh; min-height: 520px;
  border-radius: 14px; border: 1px solid var(--line); background: var(--panel); }
.ft-crumb { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin: 2px 0 8px;
  font-size: 15px; color: var(--soft); }
.ft-crumb a { color: var(--soft); }
.ft-crumb .here { color: var(--ink); }
a.ft-hy { display: block; box-sizing: border-box; padding: 10px 13px; border-radius: 10px;
  text-decoration: none; background: var(--panel); border: 1px solid var(--line); color: var(--ink); }
a.ft-hy:hover { border-color: var(--edge); background: var(--raised); color: var(--ink); }
a.ft-picked { border-color: var(--ink); }
.ft-hy .ft-name { display: block; font-weight: 600; font-size: 16px; }
.ft-hy .ft-name::before { content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 50%;
  margin-right: 8px; background: #968d82; }
.ft-hy.ft-ss .ft-name::before { background: var(--ss); }
.ft-hy.ft-nss .ft-name::before { background: var(--nss); }
.ft-hy.ft-iodent .ft-name::before { background: var(--iodent); }
.ft-meta { font-size: 14px; color: var(--soft); }
.ft-partners { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 10px;
  margin: 6px 0 16px; }

.cmp-wrap { overflow-x: auto; margin: 10px 0 20px; }
table.cmp { width: 100%; border-collapse: collapse; font-size: 16px; }
table.cmp th, table.cmp td { text-align: left; padding: 9px 13px; border: 0;
  border-bottom: 1px solid var(--line); vertical-align: top; }
table.cmp thead th { font: 400 21px "Young Serif", Georgia, serif; font-variant-numeric: lining-nums; }
table.cmp tbody th { color: var(--soft); font-weight: 400; white-space: nowrap; width: 12rem; }

table.cmp-small thead th { font: 500 15px Figtree, sans-serif; color: var(--soft); }
table.cmp-small b { font-weight: 600; }

.ear-photo { display: block; color: var(--soft) !important; font-size: 14px; }
.ear-photo img { display: block; max-width: 100%; max-height: 150px; border-radius: 10px; margin-bottom: 6px;
  }

.founder-blood { margin: 12px 0 8px; }
.founder-blood .track { display: flex; gap: 2px; height: 20px; border-radius: 5px; overflow: hidden; }
.founder-blood .seg { height: 100%; min-width: 2px; }
.founder-blood .seg.none { box-shadow: inset 0 0 0 1px var(--edge); border-radius: 0 5px 5px 0; }
.founder-blood .legend { display: flex; flex-wrap: wrap; gap: 4px 18px; margin-top: 8px; }
.founder-blood .leg { font-size: 15px; display: inline-flex; align-items: center; gap: 7px; }
.founder-blood .dot { width: 11px; height: 11px; border-radius: 50%; }
.founder-blood .dot.none { box-shadow: inset 0 0 0 1px var(--soft); }

.rel { display: flex; flex-direction: column; gap: 12px; margin: 12px 0 22px; overflow-x: auto; }
.rel-row { display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); align-items: center; }
.rel-side { display: flex; align-items: center; }
.rel-left { justify-content: flex-end; }
.rel-side i { flex: 1 0 14px; max-width: 46px; height: 2px; background: var(--edge); }
.rel-card { --g: #968d82; border: 1px solid var(--line); background: var(--panel); border-radius: 10px;
  padding: 7px 12px; text-decoration: none !important; white-space: nowrap; }
.rel-card:hover { border-color: var(--ink); color: var(--ink); }
.rel-card b { font-weight: 500; }
.rel-card b::before { content: ""; display: inline-block; width: 9px; height: 9px; border-radius: 50%;
  margin-right: 7px; background: var(--g); }
.rel-card.ft-ss { --g: var(--ss); } .rel-card.ft-nss { --g: var(--nss); } .rel-card.ft-iodent { --g: var(--iodent); }
.rel-key { border: 2px solid var(--g); padding: 11px 18px; text-align: center; }
.rel-key b { font: 400 21px "Young Serif", Georgia, serif; font-variant-numeric: lining-nums; }
.rel-key span { display: block; color: var(--soft); font-size: 14px; }

.ms { margin: 4px 0 22px; }
.ms h3 { margin: 18px 0 4px; }
.ms-row { display: grid; grid-template-columns: 200px 92px minmax(160px, 1fr) 230px 140px; gap: 4px 18px;
  align-items: center; padding: 9px 0; border-bottom: 1px solid var(--line); }
.ms-plain { grid-template-columns: 260px 120px 1fr auto; }
.ms-value { font-weight: 600; font-variant-numeric: tabular-nums; }
.ms-note, .ms-src, .ms-src a { color: var(--soft); font-size: 14px; }
.ms-other { grid-column: 2 / -1; color: var(--soft); font-size: 14px; }
.ms-other a { color: var(--soft); }
.ms-far { margin-left: 10px; padding: 1px 9px; border: 1px solid #f0c23c; border-radius: 99px; color: var(--ink);
  font-weight: 600; font-size: 13px; }
.ms-track { position: relative; height: 16px; }
.ms-track u { position: absolute; top: 6px; height: 4px; border-radius: 4px; background: var(--line); }
.ms-track s { position: absolute; top: 1px; width: 2px; height: 14px; margin-left: -1px; background: var(--soft); }
.ms-track b { position: absolute; top: 1px; width: 14px; height: 14px; margin-left: -7px; border-radius: 50%;
  background: #f0c23c; box-shadow: 0 0 0 2px var(--bg); }
.ms-nine { display: flex; gap: 4px; max-width: 320px; }
.ms-nine i { flex: 1; height: 12px; border-radius: 3px; background: var(--line); }
.ms-nine i.on { background: #7fc08a; }

.disclaimer { border-top: 1px solid var(--line); color: var(--soft); padding-top: 14px; margin-top: 26px;
  font-size: 14px; }

div[data-testid="stMetric"] { background: none; border: 0; padding: 0; }
div[data-testid="stMetric"] label, div[data-testid="stMetric"] label p { color: var(--soft) !important; font-size: 14px; }
div[data-testid="stMetricValue"], div[data-testid="stMetricValue"] * {
  font: 400 32px/1.1 "Young Serif", Georgia, serif !important; font-variant-numeric: lining-nums !important;
  color: var(--ink) !important;
}
[data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: 10px; overflow: hidden; }
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-secondary"], [data-testid="stBaseLinkButton-secondary"] {
  background: transparent !important; color: var(--ink) !important; border: 1px solid var(--edge) !important;
  border-radius: 99px !important; min-height: 42px; padding: 6px 18px !important; box-shadow: none !important;
}
[data-testid="stBaseButton-primary"] {
  background: #f0c23c !important; color: #17141c !important; border-color: #f0c23c !important;
}
[data-testid="stBaseButton-primary"] p { color: #17141c !important; font-weight: 600; }
[data-testid="stBaseButton-secondary"]:hover { background: var(--raised) !important; border-color: var(--ink) !important; }
[data-testid="stBaseButton-primary"]:hover { background: #ffd65a !important; }
.stButton button:disabled { opacity: .45; }
[data-testid="stTabs"] button p { font-size: 16px; }
span[data-tag], span[data-tag] *, span[data-baseweb="tag"], span[data-baseweb="tag"] * { color: #17141c !important; }
[data-testid="stAlert"] > div { background: var(--panel) !important; border: 1px solid var(--line); color: var(--ink) !important; }
[data-testid="stIFrame"] { border: 0; }
@media (max-width: 760px) {
  .rel-row, .rel-side { flex-direction: column; align-items: stretch; }
  .rel-row { display: flex; margin-bottom: 26px; }
  .rel-side i { flex: none; width: 2px; height: 14px; max-width: none; align-self: center; }
  .rel-card { text-align: center; }
  .ms-row, .ms-plain { grid-template-columns: 1fr auto; }
  .ms-track, .ms-nine, .ms-other { grid-column: 1 / -1; max-width: none; }
  .ms-src { text-align: right; }
}
@media (max-width: 640px) {
  .cp-bar { flex-wrap: wrap; }
  .cp-bar nav { width: 100%; overflow-x: auto; scrollbar-width: none; }
  .cp-bar nav a.rest { display: block; }
  .cp-bar details { display: none; }
  div[data-testid="stMetricValue"], div[data-testid="stMetricValue"] * { font-size: 27px !important; }
}
</style>
""")


def apply(page_title: str = "Cornpedia") -> None:
    icon = str(FAVICON_PATH) if FAVICON_PATH.exists() else "🌽"
    st.set_page_config(
        page_title=page_title, page_icon=icon, layout="wide", initial_sidebar_state="collapsed"
    )
    st.markdown(CSS, unsafe_allow_html=True)
    _plotly_template()
    top_bar(page_title)


def full_page(page_title: str) -> None:
    """A page that is one frame from edge to edge, with its own menu."""
    icon = str(FAVICON_PATH) if FAVICON_PATH.exists() else "🌽"
    st.set_page_config(
        page_title=page_title, page_icon=icon, layout="wide", initial_sidebar_state="collapsed"
    )
    st.markdown(
        """<style>
        [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
        [data-testid="stExpandSidebarButton"], [data-testid="stHeader"] { display: none; }
        .stApp { background: #0b0a0f; }
        .block-container, [data-testid="stMainBlockContainer"] { padding: 0; max-width: none; }
        [data-testid="stVerticalBlock"] { gap: 0; }
        iframe { display: block; border: 0; width: 100% !important; height: 100dvh !important; }
        </style>""",
        unsafe_allow_html=True,
    )


def html_frame(page: str, height: int) -> None:
    """Show a whole HTML page inside the app."""
    if hasattr(st, "iframe"):
        st.iframe(page, height=height)
    else:  # Streamlit before st.iframe
        import streamlit.components.v1 as components

        components.html(page, height=height, scrolling=True)


NAV = (
    ("Catalog", "All lines"),
    ("Hybrids", "Hybrids"),
    ("Combining_Ability", "Combining ability"),
    ("Newly_Free", "Newly free"),
    ("Company_Flow", "Company flow"),
)
MORE = (
    ("Trait_Trends", "Trait trends"),
    ("Pool_Admixture", "Pool admixture"),
    ("Related", "How related"),
    ("Compare", "Compare"),
    ("Founders", "Founders"),
    ("Pedigree_Explorer", "Family trees"),
    ("About", "About"),
)


def top_bar(page_title: str) -> None:
    """Logo, pages and search, as on the home page."""
    here = page_title.split(" · ")[0]

    def links(pages, kind=""):
        return "".join(
            '<a href="/{}" target="_self" class="{}{}"{}>{}</a>'.format(
                page, kind, " here" if label == here else "",
                ' aria-current="page"' if label == here else "", label,
            )
            for page, label in pages
        )

    # A phone shows one sliding row of links, so the menu is only for wider screens.
    menu = '<details><summary{}>More</summary><div>{}</div></details>'.format(
        ' class="here"' if here in dict(MORE).values() else "", links(MORE)
    )
    left, right = st.columns([3.4, 1], vertical_alignment="center")
    left.markdown(
        '<div class="cp-bar"><a class="logo" href="/" target="_self">{}</a>'
        "<nav>{}{}{}</nav></div>".format(logo_img(), links(NAV), links(MORE, "rest"), menu),
        unsafe_allow_html=True,
    )
    with right:
        lookup_box()


def query_slug():
    raw = st.query_params.get("slug")
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    return raw or None


def open_inbred(slug: str) -> None:
    """Go to a line's record. Changing page clears the address, so the line goes with the call."""
    if slug:
        st.switch_page("pages/0_Dossier.py", query_params={"slug": slug})


def open_hybrid(slug: str) -> None:
    if slug:
        st.switch_page("pages/2_Hybrid.py", query_params={"hybrid": slug})


def plain(text: str, limit: int = 40) -> str:
    """Text from the address bar, cut short and in a code span so none of it is read as Markdown."""
    kept = "".join(c for c in text if c.isprintable() and c != "`").strip()
    return "`{}`".format((kept[:limit] + "…" if len(kept) > limit else kept) or "?")


def query_hybrid():
    raw = st.query_params.get("hybrid")
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    return raw or None


def lookup_box() -> None:
    """Find a line, another name for it, a patent or certificate number, or a hybrid."""
    q = st.text_input(
        "Find a line, hybrid or patent", placeholder="Find a line, hybrid or patent",
        key="cp_lookup", label_visibility="collapsed",
    )
    if len((q or "").strip()) < 2:
        return
    from app.dbconn import get_conn
    from cornpedia.queries import search_lookup

    conn = get_conn()
    if conn is None:
        return
    hits = search_lookup(conn, q, limit=8)
    if hits.empty:
        st.caption("Nothing matches.")
        return
    links = []
    for rec in hits.to_dict("records"):
        page = "Hybrid?hybrid=" if rec["kind"] == "hybrid" else "Dossier?slug="
        links.append('<a href="/{}{}" target="_self">{}<span>{}</span></a>'.format(
            page, html.escape(rec["slug"], quote=True), html.escape(rec["name"]),
            html.escape(str(rec.get("detail") or rec["kind"])),
        ))
    st.markdown('<div class="cp-hits">{}</div>'.format("".join(links)), unsafe_allow_html=True)


def ear_photo(seed) -> str:
    """The seed bank's own small photo. The empty alt text hides it if the site is down."""
    picture = (
        '<img src="{}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer">'.format(
            html.escape(seed.photo_url, quote=True))
        if seed.photo_url else ""
    )
    return (
        '<a class="ear-photo" href="{}" target="_blank" rel="noopener noreferrer">{}'
        "<span>{} at the USDA seed bank, PI {}</span></a>"
    ).format(
        html.escape(seed.photos_url if picture else seed.record_url, quote=True), picture,
        "Photos" if picture else "Record", html.escape(seed.pi),
    )


def is_iodent(rec: dict) -> bool:
    blob = " ".join(
        str(rec.get(k) or "") for k in ("heterotic_primary", "heterotic_group", "display_name")
    ).lower()
    return "iodent" in blob


def coverage_help(conn) -> str:
    from cornpedia.queries import coverage_stats

    return coverage_stats(conn).get("note") or ""


def _plotly_template() -> None:
    tmpl = go.layout.Template()
    tmpl.layout.paper_bgcolor = tmpl.layout.plot_bgcolor = PANEL
    tmpl.layout.font = dict(family="Figtree, sans-serif", color=INK, size=14)
    tmpl.layout.title = dict(font=dict(family="Figtree, sans-serif", color=INK, size=17))
    tmpl.layout.colorway = SERIES
    tmpl.layout.xaxis = dict(gridcolor="#26222c", zerolinecolor=LINE, color=SOFT)
    tmpl.layout.yaxis = dict(gridcolor="#26222c", zerolinecolor=LINE, color=SOFT)
    tmpl.layout.legend = dict(bgcolor="rgba(0,0,0,0)", font=dict(color=INK))
    tmpl.layout.margin = dict(l=40, r=20, t=50, b=40)
    tmpl.layout.xaxis.automargin = True
    tmpl.layout.yaxis.automargin = True
    tmpl.layout.colorscale = dict(sequential=SEQUENTIAL)
    pio.templates["cornpedia"] = tmpl
    pio.templates.default = "cornpedia"


def chart(fig, **kwargs):
    """Draw a Plotly figure with Cornpedia's own colours and fonts."""
    kwargs.setdefault("width", "stretch")
    return st.plotly_chart(fig, theme=None, **kwargs)


# One plain-language header per database column, shared by every table.
LABELS = {
    "display_name": "inbred",
    "name": "hybrid",
    "hybrid_name": "hybrid",
    "sold_as": "sold as",
    "also_known_as": "also known as",
    "pedigree_raw": "pedigree",
    "protection_status": "status",
    "partner_status": "partner status",
    "heterotic_primary": "group",
    "partner_het": "partner group",
    "germplasm_origin": "origin",
    "maturity_raw": "maturity",
    "maturity_rm": "RM",
    "female_name": "female",
    "male_name": "male",
    "other_parent_name": "other parent",
    "patent_no": "patent",
    "application_no": "application",
    "accession_no": "accession",
    "application_date": "filed",
    "issue_date": "issued",
    "certification_date": "certified",
    "expiration_date": "expires",
    "term_expiration_date": "term ends",
    "n_commercial_hybrids": "all hybrids",
    "n_hybrids": "hybrids",
    "n_patented_progeny": "patented progeny",
    "n_patented_hybrids": "patented hybrids",
    "n_descendants": "lines",
    "mean_contribution": "mean share",
    "frac_still_protected": "still protected",
    "contribution": "expected share",
    "n_children": "progeny",
    "n_unassigned_kids": "progeny with no founder path",
    "trait_name": "trait",
    "value_num": "value",
    "value_text": "text",
    "source_kind": "source",
    "source_ref": "reference",
    "female_group": "female group",
    "male_group": "male group",
    "female_pool": "female pool",
    "male_pool": "male pool",
    "yield_bu": "yield (bu/ac)",
    "founder_pool": "pool",
    "opposing": "opposing pool",
    "unknown": "not recorded",
    "year": "first filed",
}
_PERCENT = {"contribution", "mean_contribution", "frac_still_protected", "opposing", "unknown"}
_HIDDEN = {"id", "inbred_id", "hybrid_id", "slug", "source_id", "source_row", "method"}


def table(df, *, columns=None, **kwargs):
    """Show a query result with readable headers, percentages and no internal ids."""
    keep = [c for c in (columns or df.columns) if c in df.columns]
    if columns is None:
        keep = [
            c for c in keep
            if c not in _HIDDEN and not c.endswith("_slug") and df[c].notna().any()
        ]
    config = {}
    for col in keep:
        label = LABELS.get(col, col.replace("_", " "))
        if col in _PERCENT:
            config[col] = st.column_config.NumberColumn(label, format="percent")
        else:
            config[col] = st.column_config.Column(label)
    kwargs.setdefault("width", "stretch")
    kwargs.setdefault("hide_index", True)
    return st.dataframe(df[keep], column_config=config, **kwargs)


STATUS_HELP = {
    "on-patent": "At least one utility patent is in force on the clock date.",
    "on-pvp": "A Plant Variety Protection certificate is in force.",
    "pending-pvp": "A PVP application is on file with no certificate yet.",
    "off-patent": "Every patent on file has ended, by term or unpaid fees.",
    "ex-pvp": "The PVP certificate on file has ended.",
    "never-protected": "A public line with no patent or PVP.",
    "no-record": "No patent or PVP is on file here. That does not mean the line is free to use.",
}


_BADGE_TEXT = {
    "on-patent": "Patent in force", "on-pvp": "Certificate in force",
    "pending-pvp": "Certificate pending", "off-patent": "Patent ended",
    "ex-pvp": "Certificate ended", "never-protected": "Never protected", "no-record": "No record",
    "SS": "Stiff Stalk", "NSS": "Non-Stiff Stalk", "g2f": "Genotyped by G2F",
}


def badge(status: str) -> str:
    cls = "badge badge-{}".format((status or "no-record").replace(" ", "-"))
    title = STATUS_HELP.get(status or "", "")
    return '<span class="{}" title="{}">{}</span>'.format(
        html.escape(cls, quote=True), html.escape(title, quote=True),
        html.escape(_BADGE_TEXT.get(status, status) or "Unknown"),
    )


_IODENT = {"PHG29", "PHP02", "PH207", "207", "I205"}


def admixture_chip(pool, admixture, ss_frac=None, nss_frac=None) -> str:
    """Opposite-pool parentage chip: NSS line with B14 blood → SS admixture."""
    if admixture is None:
        return ""
    try:
        val = float(admixture)
    except (TypeError, ValueError):
        return ""
    opp = "NSS" if pool == "SS" else "SS" if pool == "NSS" else "opp"
    # Badge colours: green for little opposite-pool ancestry, red for a lot.
    level = "low" if val >= 0.15 else "medium" if val >= 0.05 else "high"
    title = "Expected share of its ancestry from the other pool, from pedigrees"
    if ss_frac is not None and nss_frac is not None:
        title += " (SS {:.0%}, NSS {:.0%})".format(float(ss_frac or 0), float(nss_frac or 0))
    return '<span class="badge badge-{}" title="{}">{:.0%} {} ancestry</span>'.format(
        level, title, val, opp
    )


def company_dot(origin) -> str:
    """A dot in the parent company's colour, to go before the company's name."""
    return '<i class="co-dot" style="background:{}" title="{}"></i>'.format(
        colours.company_colour(origin), html.escape(colours.parent_company(origin), quote=True))


def founder_bar(shares, residual_label: str = "Unknown") -> str:
    """Stacked founder-blood bar. shares: iterable of {founder, contribution, pool?}."""
    rows = []
    for rec in shares:
        if hasattr(rec, "keys"):
            rec = dict(rec)
        name = rec.get("founder") or rec.get("display_name") or "?"
        val = float(rec.get("contribution") or 0)
        if val <= 0:
            continue
        rows.append((name, val, rec.get("pool") or ""))
    if not rows:
        return (
            '<p class="muted">No published path from this line to a founder.</p>'
        )
    total = sum(v for _, v, _ in rows)
    residual = max(0.0, 1.0 - total)
    segs = []
    legs = []
    families = ["Iodent" if name in _IODENT else pool if pool in ("SS", "NSS") else "" for name, _, pool in rows]
    for (name, val, _), color in zip(rows, colours.line_colours(families)):
        pct = 100.0 * val
        segs.append(
            '<div class="seg" style="width:{:.2f}%;background:{}" title="{} {:.1%}"></div>'.format(
                pct, color, html.escape(name, quote=True), val
            )
        )
        legs.append(
            '<span class="leg"><span class="dot" style="background:{}"></span>{} {:.0%}</span>'.format(
                color, html.escape(name), val
            )
        )
    if residual >= 0.02:
        segs.append(
            '<div class="seg none" style="width:{:.2f}%" title="{} {:.1%}"></div>'.format(
                100.0 * residual, residual_label, residual
            )
        )
        legs.append(
            '<span class="leg"><span class="dot none"></span>{} {:.0%}</span>'.format(
                residual_label, residual
            )
        )
    return (
        '<div class="founder-blood">'
        '<div class="track">{}</div><div class="legend">{}</div>'
        '<p class="muted">Pink founders are Stiff Stalk and blue are Non-Stiff Stalk, with pale blue for Iodent.</p></div>'
    ).format("".join(segs), "".join(legs))


def disclaimer(text: str = "Protection status is worked out from the records held here. It is not legal advice.") -> None:
    st.markdown('<div class="disclaimer">{}</div>'.format(html.escape(text)), unsafe_allow_html=True)
