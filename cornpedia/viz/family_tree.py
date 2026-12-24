"""Generational family-tree layout and SVG (Family Tree app)."""

from __future__ import annotations

import html
import json
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from cornpedia.queries import is_curated_edge, unique_children, unique_parents
from cornpedia.viz.scale import NOT_RECORDED, colour_of, step_colours, step_labels

CARD_W = 208
CARD_H = 82
ROW_H = 124
H_GAP = 22
LABEL_W = 78
PAD_X = 18
PAD_Y = 16

GEN_LABEL = {
    0: "this",
    1: "parents",
    2: "GPs",
    3: "great",
    4: "2×g",
    5: "3×g",
    6: "4×g",
    7: "5×g",
}

GEN_LABEL_DOWN = {0: "this", 1: "children", 2: "grandch.", 3: "great", 4: "2×g"}

ROLE_SHORT = {
    "female": "♀",
    "male": "♂",
    "recurrent": "rec",
    "donor": "donor",
    "derived": "der",
    "capture": "cap",
    "constituent": "3w",
}

LINK_COLOR = "#7d7488"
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
    rm: Optional[float] = None
    pedigree_raw: Optional[str] = None
    role: str = "unknown"
    contrib: Optional[float] = None
    x: float = 0.0
    y: float = 0.0
    # Next generation away from the focus: parents in an ancestor tree,
    # children in a descendant tree.
    parents: List["FTNode"] = field(default_factory=list)
    curated: bool = False  # link to the focus side is our reading, not published
    note: str = ""
    hybrid_share: float = 0.0  # expected share from named commercial hybrids
    tint: str = ""      # colour of the trait shown on the tree, if one is
    reading: str = ""   # that trait's value in words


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
        rm=rec.get("maturity_rm"),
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
        rm=focus.get("maturity_rm"),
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
    _pack_leaves(root, [0.0])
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
    _pack_leaves(root, [0.0])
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
    ("#e0a51c", "Stiff Stalk"), ("#ec6486", "Iodent"), ("#5b9ee6", "Other Non-Stiff Stalk"),
    ("#968d82", "Not placed"),
])


def _pack_leaves(node: FTNode, counter: List[float], depth: int = 0) -> None:
    """Give every founder its own column so cards do not sit on top of each other."""
    node.y = float(depth)
    if not node.parents:
        node.x = counter[0]
        counter[0] += 1.0
        return
    for p in node.parents:
        _pack_leaves(p, counter, depth + 1)
    node.x = sum(p.x for p in node.parents) / len(node.parents)


def _collect(node: FTNode, acc: List[FTNode]) -> None:
    acc.append(node)
    for p in node.parents:
        _collect(p, acc)


def _max_depth(node: FTNode) -> int:
    if not node.parents:
        return 0
    return 1 + max(_max_depth(p) for p in node.parents)


def _canvas_size(root: FTNode) -> Tuple[int, int, List[FTNode], int]:
    nodes: List[FTNode] = []
    _collect(root, nodes)
    depth = _max_depth(root)
    n_leaves = max(1, sum(1 for n in nodes if not n.parents))
    width = int(max(880, n_leaves * (CARD_W + H_GAP) + LABEL_W + 48))
    height = int((depth + 1) * ROW_H + PAD_Y * 2 + 8)
    return width, height, nodes, depth


def tree_nodes(root: FTNode) -> List[FTNode]:
    acc: List[FTNode] = []
    _collect(root, acc)
    return acc


def _x_scale(root: FTNode, width: int) -> Callable[[FTNode], float]:
    """Card centre in pixels. Half a card is kept clear at both ends."""
    xs = [n.x for n in tree_nodes(root)]
    lo, span = min(xs), max(xs) - min(xs)
    left = LABEL_W + PAD_X + CARD_W / 2.0
    right = width - PAD_X - CARD_W / 2.0
    if span <= 0:
        return lambda n: (left + right) / 2.0
    return lambda n: left + (n.x - lo) / span * (right - left)


def tree_svg(
    root: FTNode,
    query_key: str = "slug",
    page: str = "0_Dossier",
    wrap: bool = True,
    descend: bool = False,
) -> str:
    """SVG family tree; older lines are always above younger ones. Cards are links.

    ``descend`` puts the focus at the top with its descendants below it.
    """
    width, height, nodes, depth = _canvas_size(root)
    px = _x_scale(root, width)

    def py(n: FTNode) -> float:
        return PAD_Y + (n.y if descend else depth - n.y) * ROW_H

    parts = [
        '<svg class="ft-svg" viewBox="0 0 {} {}" width="{}" height="{}" '
        'xmlns="http://www.w3.org/2000/svg" role="img">'.format(
            int(width), int(height), int(width), int(height)
        )
    ]
    for g in range(depth + 1):
        yy = PAD_Y + (g if descend else depth - g) * ROW_H
        parts.append(
            '<rect x="0" y="{:.1f}" width="{}" height="{}" fill="{}" />'.format(
                yy, width, ROW_H,
                "rgba(245,239,227,0.03)" if g % 2 == 0 else "none",
            )
        )
        parts.append(
            '<text x="10" y="{:.1f}" fill="#b4aca0" font-family="Figtree,sans-serif" '
            'font-size="13">{}</text>'.format(
                yy + CARD_H / 2.0 + 4, html.escape((GEN_LABEL_DOWN if descend else GEN_LABEL).get(g, "g{}".format(g)))
            )
        )
    for n in nodes:
        for p in n.parents:
            older, younger = (n, p) if descend else (p, n)
            x0, y0 = px(older), py(older)
            x1, y1 = px(younger), py(younger)
            mid = (y0 + CARD_H + y1) / 2.0
            parts.append(
                '<path d="M {x0:.1f} {y0:.1f} C {x0:.1f} {m:.1f}, {x1:.1f} {m:.1f}, {x1:.1f} {y1:.1f}" '
                'fill="none" stroke="{c}" stroke-width="1.8"{dash}/>'.format(
                    dash=' stroke-dasharray="7 6"' if p.curated else "",
                    x0=x0, y0=y0 + CARD_H, x1=x1, y1=y1, m=mid, c=LINK_COLOR
                )
            )
    page = (page or "0_Dossier").lstrip("/")
    for n in nodes:
        cx, cy = px(n) - CARD_W / 2.0, py(n)
        focus = n.role == "focus"
        pool = n.pool or ""
        klass = "ft-card"
        if focus:
            klass += " ft-focus"
        if n.role == "more":
            klass += " ft-more"
        klass += " " + (
            group_class(pool, n.het) if not n.tint
            else "ft-trait ft-blank" if n.tint == NOT_RECORDED else "ft-trait")
        if n.slug and not focus:
            # Relative query keeps us on the current Streamlit page
            # (iframe target=_top still works if the zoom view is embedded).
            href = "?{}={}".format(query_key, html.escape(n.slug, quote=True))
        else:
            href = "#"
        meta = " · ".join(
            filter(
                None,
                [
                    pool or None,
                    n.het,
                    "RM {:.0f}".format(n.rm) if n.rm is not None else None,
                ],
            )
        )
        role = ""
        if n.role not in {"focus", "unknown", "more"}:
            short = ROLE_SHORT.get(n.role, n.role)
            if n.contrib is not None and abs(float(n.contrib) - 0.5) > 0.02:
                role = "{} {:.0%}".format(short, float(n.contrib))
            else:
                role = short
        hybrid = ""
        if n.hybrid_share > 0:
            hybrid = '<span class="ft-hyb">hybrid {:.0%}</span>'.format(n.hybrid_share)
        tip = n.pedigree_raw or n.name
        if n.status in STATUS_TEXT:
            tip += "\n" + STATUS_TEXT[n.status].capitalize()
        if n.curated:
            tip += "\nCurated link, not in the published pedigree: " + n.note
        inner = (
            '<a class="{klass}"{tint} href="{href}" target="_top" title="{title}">'
            '<span class="ft-name">{name}</span>'
            '{meta}{role}</a>'
        ).format(
            klass=klass,
            tint=' style="--g:{}"'.format(n.tint) if n.tint else "",
            href=href,
            title=html.escape(tip),
            name=html.escape(n.name),
            meta="" if n.role == "more" else (
                '<span class="ft-meta">{}</span>'.format(html.escape(n.reading or meta))),
            role='<span class="ft-role">{}{}</span>'.format(html.escape(role), hybrid)
            if role or hybrid else "",
        )
        parts.append(
            '<foreignObject x="{x:.1f}" y="{y:.1f}" width="{w}" height="{h}">'
            '<div xmlns="http://www.w3.org/2000/xhtml" class="ft-fo">{inner}</div>'
            "</foreignObject>".format(x=cx, y=cy, w=CARD_W, h=CARD_H, inner=inner)
        )
    parts.append("</svg>")
    svg = "".join(parts)
    if wrap:
        return '<div class="ft-wrap">{}</div>'.format(svg)
    return svg


def _viewer_html(
    svg: str,
    canvas_w: int,
    canvas_h: int,
    stage_h: int,
    focus_x: float = 0.0,
    focus_y: float = 0.0,
    reach: float = CARD_W / 2.0,
    trail_key: Optional[str] = None,
    key: str = GROUP_KEY,
) -> str:
    """Self-contained pan/zoom stage. Card links rewrite onto the parent page URL."""
    return """<!DOCTYPE html>
<html><head><meta charset="utf-8"/>
<style>
  @import url("https://fonts.googleapis.com/css2?family=Figtree:wght@400;600&display=swap");
  html, body {{ margin: 0; padding: 0; background: transparent; overflow: hidden;
    font-family: Figtree, system-ui, sans-serif; color: #f5efe3; }}
  .stage {{ position: relative; height: {sh}px; box-sizing: border-box; border-radius: 14px;
    border: 1px solid #322e38; background: #100e14; overflow: hidden; }}
  .toolbar {{ position: absolute; top: 12px; right: 12px; z-index: 5; display: flex; gap: 6px;
    align-items: center; }}
  .toolbar button {{ font: 500 15px Figtree, sans-serif; color: #f5efe3; background: #15131a;
    border: 1px solid #57505f; border-radius: 99px; height: 36px; min-width: 40px; padding: 0 13px;
    cursor: pointer; }}
  .toolbar button:hover {{ background: #2a2631; border-color: #f5efe3; }}
  .toolbar button:focus-visible, a.ft-card:focus-visible {{ outline: 3px solid #5b9ee6; outline-offset: 2px; }}
  .toolbar .readout {{ font-size: 14px; color: #b4aca0; min-width: 40px; text-align: center; }}
  .hint {{ position: absolute; left: 14px; bottom: 12px; z-index: 5; font-size: 14px; color: #b4aca0;
    pointer-events: none; display: flex; flex-wrap: wrap; gap: 2px 16px; background: #100e14; }}
  .hint i {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; }}
  .hint b {{ flex-basis: 100%; color: #f5efe3; font-weight: 600; }}
  .vp {{ width: 100%; height: 100%; overflow: hidden; cursor: grab; touch-action: none; }}
  .vp.drag {{ cursor: grabbing; }}
  .world {{ transform-origin: 0 0; will-change: transform; }}
  svg.ft-svg {{ display: block; width: {cw}px; height: {ch}px; }}
  .ft-fo {{ width: 100%; height: 100%; }}
  a.ft-card {{ --g: #968d82; display: flex; flex-direction: column; justify-content: center;
    height: 100%; box-sizing: border-box; padding: 6px 11px; border-radius: 10px;
    text-decoration: none; background: #1b1820; border: 1px solid #3d3845; color: #f5efe3; }}
  a.ft-card:hover {{ border-color: #f5efe3; background: #2a2631; }}
  a.ft-ss {{ --g: #e0a51c; }}
  a.ft-nss {{ --g: #5b9ee6; }}
  a.ft-iodent {{ --g: #ec6486; }}
  a.ft-focus {{ border: 2px solid var(--g); background: #2a2631; }}
  .ft-name {{ font-size: 16px; font-weight: 600; line-height: 1.2; white-space: nowrap; }}
  .ft-name::before {{ content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 50%;
    background: var(--g); margin-right: 7px; }}
  .ft-more .ft-name::before {{ display: none; }}
  .ft-meta {{ font-size: 13px; color: #b4aca0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .ft-role {{ font-size: 13px; color: #b4aca0; display: flex; gap: 8px; align-items: center; }}
  .ft-hyb {{ color: #17141c; background: #f0c23c; border-radius: 99px; padding: 0 8px; }}
  a.ft-trait {{ border-color: var(--g); background: color-mix(in srgb, var(--g) 34%, #15131a); }}
  a.ft-trait .ft-name::before {{ display: none; }}
  a.ft-trait .ft-meta {{ color: #f5efe3; font-weight: 600; }}
  a.ft-blank {{ border-color: #3d3845; background: #1b1820; }}
  a.ft-blank .ft-meta {{ color: #b4aca0; font-weight: 400; }}
  a.ft-more {{ border-style: dashed; pointer-events: none; }}
</style></head><body>
<div class="stage">
  <div class="toolbar">
    <button type="button" data-act="out" title="Zoom out">−</button>
    <span class="readout" id="readout">100%</span>
    <button type="button" data-act="in" title="Zoom in">+</button>
    <button type="button" data-act="fit" title="Fit tree in view">Fit</button>
    <button type="button" data-act="reset" title="Actual size">1:1</button>
  </div>
  <div class="hint">{key}</div>
  <div class="vp" id="vp"><div class="world" id="world">{svg}</div></div>
</div>
<script>
(function() {{
  const vp = document.getElementById("vp");
  const world = document.getElementById("world");
  const readout = document.getElementById("readout");
  const cw = {cw}, ch = {ch};
  let scale = 1, tx = 18, ty = 16;
  const MIN = 0.12, MAX = 2.4;
  const READABLE = 0.8;  // below this the names are small
  const LEGIBLE = 0.5;   // never open below this, even if a parent is off to the side
  const focus = {{ x: {fx}, y: {fy}, reach: {reach} }};
  const trailKey = {trail};
  function apply() {{
    world.style.transform = "translate(" + tx + "px," + ty + "px) scale(" + scale + ")";
    readout.textContent = Math.round(scale * 100) + "%";
  }}
  const TOP = 56, FOOT = document.querySelector(".hint").offsetHeight + 16;  // kept clear for the buttons and the hint
  // Middle of the free height, or as close to the focus as a tall tree allows.
  function placeY(h) {{
    const free = h - TOP - FOOT - ch * scale;
    if (free >= 0) return TOP + free / 2;
    return Math.min(TOP, Math.max(TOP + free, h / 2 - focus.y * scale));
  }}
  function fit() {{
    const r = vp.getBoundingClientRect();
    const s = Math.min((r.width - 36) / cw, (r.height - TOP - FOOT) / ch, 1.15);
    scale = Math.max(MIN, s);
    tx = Math.max(12, (r.width - cw * scale) / 2);
    ty = placeY(r.height);
    apply();
  }}
  // Open with the whole tree in view. When that is too small to read, centre on
  // the focus, zoomed so that its closest relatives still show.
  function start() {{
    fit();
    if (scale >= READABLE) return;
    const r = vp.getBoundingClientRect();
    scale = Math.max(scale, LEGIBLE, Math.min(READABLE, (r.width / 2 - 12) / focus.reach));
    tx = r.width / 2 - focus.x * scale;
    ty = placeY(r.height);
    apply();
  }}
  function zoomAt(cx, cy, factor) {{
    const next = Math.min(MAX, Math.max(MIN, scale * factor));
    const r = vp.getBoundingClientRect();
    const x = cx - r.left, y = cy - r.top;
    tx = x - (x - tx) * (next / scale);
    ty = y - (y - ty) * (next / scale);
    scale = next;
    apply();
  }}
  document.querySelectorAll("[data-act]").forEach(btn => {{
    btn.addEventListener("click", (e) => {{
      e.stopPropagation();
      const act = btn.getAttribute("data-act");
      if (act === "in") zoomAt(vp.clientWidth / 2, vp.clientHeight / 2, 1.18);
      else if (act === "out") zoomAt(vp.clientWidth / 2, vp.clientHeight / 2, 1 / 1.18);
      else if (act === "fit") fit();
      else if (act === "reset") {{ scale = 1; tx = 18; ty = 16; apply(); }}
    }});
  }});
  vp.addEventListener("wheel", (e) => {{
    e.preventDefault();
    zoomAt(e.clientX, e.clientY, e.deltaY < 0 ? 1.12 : 1 / 1.12);
  }}, {{ passive: false }});
  let drag = null;
  vp.addEventListener("pointerdown", (e) => {{
    if (e.target.closest("a.ft-card")) return;
    drag = {{ x: e.clientX, y: e.clientY, tx, ty }};
    vp.classList.add("drag");
    vp.setPointerCapture(e.pointerId);
  }});
  vp.addEventListener("pointermove", (e) => {{
    if (!drag) return;
    tx = drag.tx + (e.clientX - drag.x);
    ty = drag.ty + (e.clientY - drag.y);
    apply();
  }});
  const end = () => {{ drag = null; vp.classList.remove("drag"); }};
  vp.addEventListener("pointerup", end);
  vp.addEventListener("pointercancel", end);
  document.querySelectorAll("a.ft-card").forEach(a => {{
    a.addEventListener("click", (ev) => {{
      const href = a.getAttribute("href") || "";
      if (!href.startsWith("?")) return;
      ev.preventDefault();
      try {{
        const parent = new URL(window.parent.location.href);
        const q = new URLSearchParams(href.slice(1));
        if (trailKey && parent.searchParams.get("slug")) {{
          const trail = (parent.searchParams.get(trailKey) || "").split(",").filter(Boolean);
          trail.push(parent.searchParams.get("slug"));
          parent.searchParams.set(trailKey, trail.slice(-20).join(","));
          parent.searchParams.delete("cross");
        }}
        q.forEach((v, k) => parent.searchParams.set(k, v));
        // The iframe sandbox forbids navigating the page from in here, so let a
        // link that belongs to the page do it.
        const link = window.parent.document.createElement("a");
        link.href = parent.toString();
        window.parent.document.body.appendChild(link);
        link.click();
        link.remove();
      }} catch (err) {{
        window.top.location.search = href;
      }}
    }});
  }});
  start();
}})();
</script>
</body></html>""".format(
        svg=svg, cw=int(canvas_w), ch=int(canvas_h), sh=int(stage_h),
        fx=round(focus_x, 1), fy=round(focus_y, 1), reach=round(reach, 1), trail=json.dumps(trail_key), key=key,
    )


def render_zoomable_tree(
    root: FTNode,
    query_key: str = "slug",
    page: str = "0_Dossier",
    height: Optional[int] = None,
    descend: bool = False,
    trail_key: Optional[str] = None,
    key: str = GROUP_KEY,
) -> None:
    """Full-stage family tree with wheel zoom, drag pan, and clickable cards.

    With ``trail_key``, clicking a card also records the line it left in that
    query parameter, so the page can offer a way back.
    """
    import streamlit as st

    canvas_w, canvas_h, _nodes, depth = _canvas_size(root)
    px = _x_scale(root, canvas_w)
    svg = tree_svg(root, query_key=query_key, page=page, wrap=False, descend=descend)
    # A shallow tree does not need the full stage.
    stage_h = min(int(height) if height else 780, canvas_h + 96)
    page_html = _viewer_html(
        svg, canvas_w, canvas_h, stage_h,
        focus_x=px(root),
        focus_y=PAD_Y + (0 if descend else depth) * ROW_H + CARD_H / 2.0,
        reach=CARD_W / 2.0 + max((abs(px(n) - px(root)) for n in root.parents), default=0.0),
        trail_key=trail_key,
        key=key,
    )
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
            '<a class="ft-hy{sel} {klass}" href="{href}">'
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
