"""Family tree of a line, drawn as branches, with the viewer it sits in."""

from __future__ import annotations

import html
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from cornpedia import maturity
from cornpedia.queries import is_curated_edge, unique_children, unique_parents
from cornpedia.viz.colours import GROUP_COLOUR, UNPLACED
from cornpedia.viz.scale import NOT_RECORDED, colour_of, step_colours, step_labels

VIEWER = Path(__file__).with_name("family_tree.html")
TRUNK = 46.0  # width of the whole focus line, in pixels
THINNEST = 1.8
COL_W = 236
FLAT_W = 158  # level part of a branch, where the name sits
ROW_GAP = 9
LABEL_H = 25
FOCUS_LABEL_H = 38
HEAD_H = 34
PAD_X = 20

GEN_LABEL = {
    1: "Parents", 2: "Grandparents", 3: "Great-grandparents",
}
GEN_LABEL_DOWN = {1: "Children", 2: "Grandchildren", 3: "Great-grandchildren"}

ROLE_SHORT = {
    "female": "♀",
    "male": "♂",
    "recurrent": "rec",
    "donor": "donor",
    "derived": "der",
    "capture": "cap",
    "constituent": "3w",
}

STATUS_TEXT = {
    "on-patent": "patent in force", "on-pvp": "certificate in force",
    "off-patent": "patent ended", "ex-pvp": "certificate ended",
    "never-protected": "never protected", "no-record": "no protection record",
    "pending-pvp": "certificate pending",
}


def group_class(pool: Optional[str], het: Optional[str]) -> str:
    """CSS class for a line's group: Stiff Stalk, Iodent, other Non-Stiff Stalk or none."""
    if pool == "NSS" and "iodent" in (het or "").lower():
        return "ft-iodent"
    return {"SS": "ft-ss", "NSS": "ft-nss"}.get(pool or "", "")


@dataclass
class FTNode:
    id: int
    slug: str
    name: str
    pool: Optional[str] = None
    status: Optional[str] = None
    het: Optional[str] = None
    rm: str = ""  # as shown, with ≈ before an estimate
    pedigree_raw: Optional[str] = None
    role: str = "unknown"
    contrib: Optional[float] = None
    px: float = 0.0
    py: float = 0.0
    share: float = 1.0  # expected share of the focus through this branch
    # Next generation away from the focus: parents in an ancestor tree,
    # children in a descendant tree.
    parents: List["FTNode"] = field(default_factory=list)
    curated: bool = False  # link to the focus side is our reading, not published
    note: str = ""
    hybrid_share: float = 0.0  # expected share from named commercial hybrids
    tint: str = ""      # colour of the trait shown on the tree, if one is
    reading: str = ""   # that trait's value in words


def _shown_maturity(line: dict) -> str:
    return maturity.short(line) if maturity.best(line)[0] is not None else ""


def _line_to_node(rec: dict, role: str = "focus", contrib=None) -> FTNode:
    pid = rec.get("parent_id") if rec.get("parent_id") is not None else rec.get("id")
    name = rec.get("display_name") or rec.get("parent_name") or "?"
    slug = rec.get("slug") or ""
    return FTNode(
        id=int(pid),
        slug=slug,
        name=name,
        pool=rec.get("pool"),
        status=rec.get("protection_status"),
        het=rec.get("heterotic_primary"),
        rm=_shown_maturity(rec),
        pedigree_raw=rec.get("pedigree_raw"),
        role=role,
        contrib=contrib if contrib is not None else rec.get("contribution"),
        note=rec.get("raw_token") or "",
    )


def build_ancestor_tree(conn, focus: dict, max_depth: int = 7) -> FTNode:
    """Focus at generation 0; walk unique parents up to max_depth."""
    root = FTNode(
        id=int(focus["id"]),
        slug=focus.get("slug") or "",
        name=focus["display_name"],
        pool=focus.get("pool"),
        status=focus.get("protection_status"),
        het=focus.get("heterotic_primary"),
        rm=_shown_maturity(focus),
        pedigree_raw=focus.get("pedigree_raw"),
        role="focus",
    )

    def walk(node: FTNode, depth: int, trail: set) -> None:
        if depth >= max_depth or node.id in trail:
            return
        trail = set(trail)
        trail.add(node.id)
        raw = unique_parents(conn, node.id)
        kids: List[FTNode] = []
        for rec in raw:
            child = _line_to_node(rec, role=rec.get("role") or "unknown")
            child.curated = is_curated_edge(rec, child.name, node.pedigree_raw)
            walk(child, depth + 1, trail)
            kids.append(child)
        node.parents = kids

    walk(root, 0, set())
    return root


def build_descendant_tree(
    conn, focus: dict, max_depth: int = 2, max_children: int = 6
) -> FTNode:
    """Focus at generation 0; walk to the lines bred from it.

    Popular parents have dozens of children, so each card shows its most-used
    ones and a "+N more" card for the rest.
    """
    root = _line_to_node(dict(focus, contribution=None))

    def walk(node: FTNode, depth: int, trail: set) -> None:
        if depth >= max_depth:
            return
        trail = trail | {node.id}
        found = [r for r in unique_children(conn, node.id) if r["id"] not in trail]
        for rec in found[:max_children]:
            child = _line_to_node(rec, role=rec["role"])
            child.curated = is_curated_edge(rec, node.name, child.pedigree_raw)
            walk(child, depth + 1, trail)
            node.parents.append(child)
        if len(found) > max_children:
            node.parents.append(
                FTNode(id=-1, slug="", name="+{} more".format(len(found) - max_children),
                       role="more")
            )

    walk(root, 0, set())
    return root


def mark_hybrid_shares(root: FTNode, share_of: Callable[[int], float]) -> None:
    for node in tree_nodes(root):
        if node.role != "more":
            node.hybrid_share = share_of(node.id)


def paint_trait(
    root: FTNode, name: str, unit: str, values: Dict[int, float], steps: List[float],
    whole: bool = True,
) -> str:
    """Colour every card by one recorded trait. Returns the key that explains the colours."""
    missing = False
    for node in tree_nodes(root):
        if node.role == "more":
            continue
        value = values.get(node.id)
        node.tint = colour_of(value, steps)
        node.reading = "Not recorded" if value is None else "{:g}{}".format(
            round(value, 1), " " + unit if unit else "")
        missing |= value is None
    title = name + (", 9 is most resistant" if unit == "of 9" else ", " + unit if unit else "")
    items = list(zip(step_colours(steps), step_labels(steps, unit, whole)))
    if missing:
        items.append((NOT_RECORDED, "Not recorded"))
    return _key(items, title)


def _key(items: List[Tuple[str, str]], title: str = "") -> str:
    return ("<b>{}</b>".format(html.escape(title)) if title else "") + "".join(
        '<span><i style="background:{}"></i>{}</span>'.format(c, html.escape(t)) for c, t in items)


GROUP_KEY = _key([
    (GROUP_COLOUR["ft-ss"], "Stiff Stalk"), (GROUP_COLOUR["ft-iodent"], "Iodent"),
    (GROUP_COLOUR["ft-nss"], "Other Non-Stiff Stalk"), (GROUP_COLOUR[""], "Not placed"),
])


def _collect(node: FTNode, acc: List[FTNode]) -> None:
    acc.append(node)
    for p in node.parents:
        _collect(p, acc)


def tree_nodes(root: FTNode) -> List[FTNode]:
    acc: List[FTNode] = []
    _collect(root, acc)
    return acc


def _set_shares(node: FTNode) -> None:
    """Expected share of the focus through each branch, from the share of each cross."""
    real = [p for p in node.parents if p.role != "more"]
    known = [p.contrib for p in real if p.contrib is not None]
    rest = max(0.0, 1.0 - sum(known)) / max(1, len(real) - len(known))
    for p in real:
        p.share = node.share * float(p.contrib if p.contrib is not None else rest or 0.5)
        _set_shares(p)


def _width(node: FTNode) -> float:
    return 0.0 if node.role == "more" else max(THINNEST, TRUNK * min(1.0, node.share))


def _layout(root: FTNode) -> Tuple[int, int, List[FTNode], int]:
    """Set each node's place in pixels: one column per generation, one row per branch end."""
    _set_shares(root)
    nodes = tree_nodes(root)
    foot = HEAD_H

    def place(node: FTNode, depth: int) -> None:
        nonlocal foot
        node.px = PAD_X + depth * COL_W
        if node.parents:
            for p in node.parents:
                place(p, depth + 1)
            node.py = (node.parents[0].py + node.parents[-1].py) / 2.0
        else:
            node.py = foot + LABEL_H + _width(node) / 2.0
            foot = node.py + _width(node) / 2.0 + ROW_GAP

    place(root, 0)
    # The focus has the tallest label, so a tree of one or two rows needs more room above it.
    lift = HEAD_H + FOCUS_LABEL_H + _width(root) / 2.0 - root.py
    if lift > 0:
        for n in nodes:
            n.py += lift
        foot += lift
    foot = max(foot, root.py + _width(root) / 2.0 + ROW_GAP)
    depth = max(round((n.px - PAD_X) / COL_W) for n in nodes)
    return int(PAD_X * 2 + depth * COL_W + FLAT_W + 90), int(foot + 6), nodes, depth


def _colour(node: FTNode) -> str:
    return node.tint or GROUP_COLOUR[group_class(node.pool, node.het)]


def _strength(width: float) -> float:
    """Thin branches need more colour than thick ones to look equally strong."""
    return 0.4 if width > 16 else 0.5 if width > 8 else 0.66 if width > 4 else 0.85


def _branch(node: FTNode, up: FTNode, y0: float, w0: float, k: int, fades: Dict[str, str]) -> str:
    """The branch from ``up``, the node nearer the focus, out to ``node``."""
    x0, x1, y1, w1 = up.px + FLAT_W, node.px, node.py, _width(node)
    mid = (x0 + x1) / 2.0
    if node.role == "more" or node.curated:
        return (
            '<path data-b="{}" d="M{:.1f} {:.1f}C{m:.1f} {:.1f} {m:.1f} {:.1f} {:.1f} {:.1f}" fill="none" '
            'stroke="{}" stroke-width="{:.1f}" opacity="{:.2f}" stroke-dasharray="{}"/>'.format(
                k, x0, y0, y0, y1, x1, y1, UNPLACED if node.role == "more" else _colour(node),
                max(1.5, w1), _strength(w1), "2 5" if node.role == "more" else "9 5", m=mid)
        )
    ends = "".join('<stop{} stop-color="{}" stop-opacity="{:.2f}"/>'.format(
        at, _colour(n), _strength(_width(n))) for at, n in (("", up), (' offset="1"', node)))
    fade = fades.setdefault(ends, "f{}".format(len(fades)))
    a, b = w0 / 2.0, w1 / 2.0
    return (
        '<path data-b="{}" d="M{x0:.1f} {:.1f}C{m:.1f} {:.1f} {m:.1f} {:.1f} {x1:.1f} {:.1f}V{:.1f}'
        'C{m:.1f} {:.1f} {m:.1f} {:.1f} {x0:.1f} {:.1f}Z" fill="url(#{})"/>'.format(
            k, y0 - a, y0 - a, y1 - b, y1 - b, y1 + b, y1 + b, y0 + a, y0 + a, fade, x0=x0, x1=x1, m=mid)
    )


def _label(node: FTNode) -> str:
    """The name and one or two facts, sitting on the branch."""
    y = node.py - _width(node) / 2.0 - 7
    if node.role == "more":
        return '<text class="ft-more" x="{:.1f}" y="{:.1f}">{}</text>'.format(
            node.px + 4, node.py + 5, html.escape(node.name))
    name = node.name if len(node.name) <= 17 else node.name[:16] + "…"
    # The key already explains the colour of a line with nothing recorded.
    facts = ["" if node.tint == NOT_RECORDED else node.reading or ("RM " + node.rm if node.rm else "")]
    if node.role in ROLE_SHORT:
        facts.append(ROLE_SHORT[node.role])
    if node.contrib is not None and abs(float(node.contrib) - 0.5) > 0.02 and node.role != "focus":
        facts.append("{:.0%}".format(float(node.contrib)))
    short = " ".join(f for f in facts if f)
    if len(name) + len(short) > 25:
        short = " ".join(f for f in facts[1:] if f)
    hybrid = ""
    if node.hybrid_share > 0 and node.role != "focus":
        hybrid = '<tspan class="ft-hyb" dx="8">{:.0%} hybrid</tspan>'.format(node.hybrid_share)
    return '<text x="{:.1f}" y="{:.1f}"><tspan class="ft-name">{}</tspan><tspan class="ft-meta" dx="8">{}</tspan>{}</text>'.format(
        node.px + (0 if node.role == "focus" else 1), y, html.escape(name), html.escape(short), hybrid)


def tree_svg(root: FTNode, query_key: str = "slug", descend: bool = False, page: str = "") -> str:
    """The family tree as branches running right from the focus.

    A branch is as wide as the share of the focus expected through it, or, with
    ``descend``, as the share of each descendant expected from the focus.
    """
    width, height, nodes, depth = _layout(root)
    order = {id(n): k for k, n in enumerate(nodes)}
    fades: Dict[str, str] = {}
    branches, flats, labels = [], [], []
    for g in range(1, depth + 1):
        labels.append('<text class="ft-gen" x="{:.1f}" y="20">{}</text>'.format(
            PAD_X + g * COL_W + 1, (GEN_LABEL_DOWN if descend else GEN_LABEL).get(g, "{} generations".format(g))))
    for n in nodes:
        k, w, colour = order[id(n)], _width(n), _colour(n)
        total = sum(_width(p) for p in n.parents)
        y, scale = n.py - w / 2.0, w / total if total else 0.0
        for p in n.parents:
            w0 = _width(p) * scale
            branches.append(_branch(p, n, y + w0 / 2.0 if w0 else n.py, max(w0, 1.2), order[id(p)], fades))
            y += w0
        tip = n.pedigree_raw or n.name
        if n.status in STATUS_TEXT:
            tip += "\n" + STATUS_TEXT[n.status].capitalize()
        if n.curated:
            tip += "\nCurated link, not in the published pedigree: " + n.note
        if n.role != "more":
            flats.append(
                '<g data-b="{}"><rect x="{:.1f}" y="{:.1f}" width="{}" height="{:.1f}" fill="{}" opacity="{:.2f}"{}/>'
                '<rect x="{:.1f}" y="{:.1f}" width="4" height="{:.1f}" rx="2" fill="{}"/></g>'.format(
                    k, n.px, n.py - w / 2.0, FLAT_W, w, colour, _strength(w),
                    "" if n.parents else ' mask="url(#out)"',
                    n.px - 2, n.py - max(w, 9) / 2.0, max(w, 9), colour))
        inner = '<title>{}</title><rect x="{:.1f}" y="{:.1f}" width="{}" height="{:.1f}" fill="transparent"/>{}'.format(
            html.escape(tip), n.px - 4, n.py - w / 2.0 - LABEL_H, FLAT_W + 4, w + LABEL_H + 4, _label(n))
        data = 'data-n="{}" data-id="{}" data-s="{:.5f}" data-name="{}"'.format(
            k, n.id, n.share, html.escape(n.name, quote=True))
        if n.slug and n is not root:
            labels.append('<a class="ft-card" {} href="{}?{}={}">{}</a>'.format(
                data, page, query_key, html.escape(n.slug, quote=True), inner))
        else:
            labels.append('<g class="{}" {}>{}</g>'.format("ft-focus" if n is root else "ft-end", data, inner))
    links = [[order[id(p)], order[id(n)]] for n in nodes for p in n.parents]
    defs = "".join(
        '<linearGradient id="{}">{}</linearGradient>'.format(name, ends) for ends, name in fades.items())
    # A branch with nothing beyond it fades out.
    defs += ('<linearGradient id="fadeout"><stop offset=".25" stop-color="#fff"/><stop offset="1" stop-color="#fff" '
             'stop-opacity="0"/></linearGradient><mask id="out" maskContentUnits="objectBoundingBox">'
             '<rect width="1" height="1" fill="url(#fadeout)"/></mask>')
    return (
        '<svg class="ft-svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" xmlns="http://www.w3.org/2000/svg" '
        'role="group" aria-label="Family tree of {}" data-links="{}"><defs>{}</defs>{}</svg>'.format(
            html.escape(root.name, quote=True), json.dumps(links, separators=(",", ":")), defs,
            "".join(branches + flats + labels), w=width, h=height)
    )


def _viewer_html(
    svg: str, size: Tuple[int, int], stage_h: int, focus_y: float, descend: bool,
    trail_key: Optional[str] = None, key: str = GROUP_KEY,
) -> str:
    """Self-contained pan and zoom stage. Links open on the page around it."""
    page = VIEWER.read_text(encoding="utf-8")
    for mark, value in {
        "/*DATA*/": json.dumps({"w": size[0], "h": size[1], "y": round(focus_y, 1),
                                "trail": trail_key, "descend": descend}).replace("<", "\\u003c"),
        "/*STAGE*/": str(int(stage_h)), "<!--KEY-->": key, "<!--TREE-->": svg,
    }.items():
        page = page.replace(mark, value)
    return page


def render_zoomable_tree(
    root: FTNode,
    query_key: str = "slug",
    height: Optional[int] = None,
    descend: bool = False,
    trail_key: Optional[str] = None,
    key: str = GROUP_KEY,
    page: str = "",
) -> None:
    """Family tree with wheel zoom, drag pan and names that open their own tree.

    With ``trail_key``, clicking a name also records the line it left in that
    query parameter, so the page can offer a way back. With ``page``, such as
    ``/Dossier``, a name opens on that page instead of the one showing the tree.
    """
    import streamlit as st

    svg = tree_svg(root, query_key=query_key, descend=descend, page=page)
    canvas_w, canvas_h, _nodes, _depth = _layout(root)
    # A shallow tree does not need the full stage.
    stage_h = min(int(height) if height else 780, canvas_h + 84)
    if root.parents:
        key += '<span class="how">The wider the branch, the larger the share expected {}</span>'.format(
            "from " + html.escape(root.name) if descend else "in " + html.escape(root.name))
    page_html = _viewer_html(
        svg, (canvas_w, canvas_h), stage_h, root.py, descend, trail_key, key)
    if hasattr(st, "iframe"):
        st.iframe(page_html, height=stage_h)
    else:  # Streamlit before st.iframe
        import streamlit.components.v1 as components

        components.html(page_html, height=stage_h, scrolling=False)


def partner_strip_html(
    rows: List[dict],
    selected: Optional[str] = None,
    focus_slug: Optional[str] = None,
    link_key: str = "cross",
    page: str = "0_Dossier",
) -> str:
    """Clickable opposite-pool hybrid partner cards."""
    if not rows:
        return '<p class="muted">No commercial opposite-pool hybrids disclosed.</p>'
    page = (page or "0_Dossier").lstrip("/")
    bits = ['<div class="ft-partners">']
    for rec in rows:
        slug = rec.get("slug") or ""
        sel = " ft-picked" if slug and slug == selected else ""
        pool = rec.get("pool") or ""
        name = html.escape(rec.get("display_name") or "?")
        het = html.escape(rec.get("heterotic_primary") or "")
        st = STATUS_TEXT.get(rec.get("protection_status"), "").capitalize()
        n = int(rec.get("n_hybrids") or 0)
        if link_key == "slug" and slug:
            href = "?slug={}".format(html.escape(slug, quote=True))
        else:
            q = []
            if focus_slug:
                q.append("slug={}".format(html.escape(focus_slug, quote=True)))
            if slug:
                q.append("cross={}".format(html.escape(slug, quote=True)))
            href = "?" + "&".join(q) if q else "#"
        bits.append(
            '<a class="ft-hy{sel} {klass}" href="{href}" target="_self">'
            '<span class="ft-name">{name}</span>'
            '<span class="ft-meta">{het} · {n}<br>{st}</span>'
            "</a>".format(
                sel=sel,
                klass=group_class(pool, rec.get("heterotic_primary")),
                href=href,
                name=name,
                het=het or html.escape(pool),
                n="{} hybrid{}".format(n, "" if n == 1 else "s"),
                st=st,
            )
        )
    bits.append("</div>")
    return "".join(bits)
