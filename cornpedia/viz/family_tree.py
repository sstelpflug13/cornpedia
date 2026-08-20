"""Generational family-tree layout and SVG (Family Tree app)."""

from __future__ import annotations

import html
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from cornpedia.queries import unique_parents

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

ROLE_SHORT = {
    "female": "♀",
    "male": "♂",
    "recurrent": "rec",
    "donor": "donor",
    "derived": "der",
    "capture": "cap",
    "constituent": "3w",
}

ROLE_COLOR = {
    "female": "#C6F54A",
    "male": "#3EE0C5",
    "recurrent": "#F5C14A",
    "donor": "#A78BFA",
    "derived": "#E7D7A5",
    "capture": "#F5C14A",
    "constituent": "#FF8A00",
}

STATUS_DOT = {
    "on-patent": "#FF6B3D",
    "on-pvp": "#F5C14A",
    "off-patent": "#86EFAC",
    "ex-pvp": "#5EEAD4",
    "never-protected": "#8B978C",
    "pending-pvp": "#A78BFA",
}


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
    parents: List["FTNode"] = field(default_factory=list)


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
            walk(child, depth + 1, trail)
            kids.append(child)
        node.parents = kids

    walk(root, 0, set())
    _pack_leaves(root, [0.0])
    return root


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


def tree_svg(
    root: FTNode,
    query_key: str = "slug",
    page: str = "0_Dossier",
    wrap: bool = True,
) -> str:
    """SVG family tree: founders at the top, focus at the bottom. Cards are links."""
    width, height, nodes, depth = _canvas_size(root)
    xs = [n.x for n in nodes] or [0.5]
    xspan = max(xs) - min(xs) if len(xs) > 1 else 1.0
    xmin = min(xs)

    def px(n: FTNode) -> float:
        if xspan <= 0:
            return LABEL_W + (width - LABEL_W) / 2.0
        return LABEL_W + PAD_X + ((n.x - xmin) / max(xspan, 1e-6)) * (width - LABEL_W - PAD_X * 2)

    def py(n: FTNode) -> float:
        return PAD_Y + (depth - n.y) * ROW_H

    parts = [
        '<svg class="ft-svg" viewBox="0 0 {} {}" width="{}" height="{}" '
        'xmlns="http://www.w3.org/2000/svg" role="img">'.format(
            int(width), int(height), int(width), int(height)
        )
    ]
    for g in range(depth + 1):
        yy = PAD_Y + (depth - g) * ROW_H
        parts.append(
            '<rect x="0" y="{:.1f}" width="{}" height="{}" fill="{}" />'.format(
                yy, width, ROW_H,
                "rgba(198,245,74,0.035)" if g % 2 == 0 else "rgba(62,224,197,0.03)",
            )
        )
        parts.append(
            '<text x="10" y="{:.1f}" fill="#9AAB9C" font-family="IBM Plex Mono,monospace" '
            'font-size="12" letter-spacing="1.2">{}</text>'.format(
                yy + CARD_H / 2.0 + 4, html.escape(GEN_LABEL.get(g, "g{}".format(g)))
            )
        )
    for n in nodes:
        x1, y1 = px(n), py(n)
        for p in n.parents:
            x0, y0 = px(p), py(p)
            color = ROLE_COLOR.get(p.role, "#6B7280")
            mid = (y0 + CARD_H + y1) / 2.0
            parts.append(
                '<path d="M {x0:.1f} {y0:.1f} C {x0:.1f} {m:.1f}, {x1:.1f} {m:.1f}, {x1:.1f} {y1:.1f}" '
                'fill="none" stroke="{c}" stroke-width="2.1" opacity="0.9"/>'.format(
                    x0=x0, y0=y0 + CARD_H, x1=x1, y1=y1, m=mid, c=color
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
        if pool == "SS":
            klass += " ft-ss"
        elif pool == "NSS":
            klass += " ft-nss"
        if n.slug and not focus:
            # Relative query keeps us on the current Streamlit page
            # (iframe target=_top still works if the zoom view is embedded).
            href = "?{}={}".format(query_key, html.escape(n.slug, quote=True))
        else:
            href = "#"
        status = n.status or ""
        dot = STATUS_DOT.get(status, "#8B978C")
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
        if n.role not in {"focus", "unknown"}:
            short = ROLE_SHORT.get(n.role, n.role)
            if n.contrib is not None and abs(float(n.contrib) - 0.5) > 0.02:
                role = "{} {:.0%}".format(short, float(n.contrib))
            else:
                role = short
        inner = (
            '<a class="{klass}" href="{href}" target="_top" title="{title}">'
            '<span class="ft-name">{name}</span>'
            '<span class="ft-meta"><i style="background:{dot}"></i>{meta}</span>'
            '{role}</a>'
        ).format(
            klass=klass,
            href=href,
            title=html.escape(n.pedigree_raw or n.name),
            name=html.escape(n.name),
            dot=dot,
            meta=html.escape(meta),
            role='<span class="ft-role">{}</span>'.format(html.escape(role)) if role else "",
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


def _viewer_html(svg: str, canvas_w: int, canvas_h: int, stage_h: int) -> str:
    """Self-contained pan/zoom stage. Card links rewrite onto the parent page URL."""
    return """<!DOCTYPE html>
<html><head><meta charset="utf-8"/>
<style>
  html, body {{ margin: 0; padding: 0; background: transparent; overflow: hidden;
    font-family: "Space Grotesk", "IBM Plex Sans", sans-serif; }}
  .stage {{
    position: relative;
    height: {sh}px;
    border-radius: 18px;
    border: 1px solid rgba(198,245,74,0.28);
    background:
      radial-gradient(900px 420px at 8% 0%, rgba(198,245,74,0.07), transparent 55%),
      radial-gradient(700px 380px at 100% 100%, rgba(62,224,197,0.06), transparent 50%),
      linear-gradient(180deg, #0A100E 0%, #070B09 100%);
    box-shadow: inset 0 0 0 1px rgba(62,224,197,0.05), 0 18px 48px rgba(0,0,0,0.35);
    overflow: hidden;
  }}
  .toolbar {{
    position: absolute; top: 10px; right: 10px; z-index: 5;
    display: flex; gap: 4px; align-items: center;
    padding: 4px 6px 4px 10px;
    border-radius: 999px;
    background: rgba(8,12,10,0.88);
    border: 1px solid rgba(198,245,74,0.28);
    backdrop-filter: blur(8px);
  }}
  .toolbar button {{
    font-family: "IBM Plex Mono", monospace;
    font-size: 13px; letter-spacing: 0.04em;
    color: #EAF6DC; background: #1A3F2A;
    border: 1px solid rgba(198,245,74,0.28);
    border-radius: 999px; height: 28px; min-width: 32px;
    padding: 0 10px; cursor: pointer;
  }}
  .toolbar button:hover {{ border-color: #C6F54A; color: #F8FFE6; }}
  .toolbar .readout {{
    font-family: "IBM Plex Mono", monospace;
    font-size: 11px; color: #C6F54A; min-width: 40px; text-align: center;
  }}
  .hint {{
    position: absolute; left: 12px; bottom: 10px; z-index: 5;
    font-family: "IBM Plex Mono", monospace;
    font-size: 10px; letter-spacing: 0.08em; text-transform: uppercase;
    color: #7C8A7E; pointer-events: none;
  }}
  .vp {{ width: 100%; height: 100%; overflow: hidden; cursor: grab; touch-action: none; }}
  .vp.drag {{ cursor: grabbing; }}
  .world {{ transform-origin: 0 0; will-change: transform; }}
  svg.ft-svg {{ display: block; width: {cw}px; height: {ch}px; }}
  .ft-fo {{ width: 100%; height: 100%; }}
  a.ft-card {{
    display: flex; flex-direction: column; justify-content: center;
    height: 100%; box-sizing: border-box;
    padding: 0.45rem 0.58rem 0.4rem;
    border-radius: 12px; text-decoration: none;
    background: rgba(10,16,14,0.96);
    border: 1px solid rgba(198,245,74,0.22);
    color: #E7F0E8;
    box-shadow: 0 6px 16px rgba(0,0,0,0.28);
  }}
  a.ft-card:hover {{
    border-color: #C6F54A;
    box-shadow: 0 0 0 1px rgba(198,245,74,0.3), 0 10px 28px rgba(0,0,0,0.4);
  }}
  a.ft-ss {{ border-left: 4px solid #C6F54A; }}
  a.ft-nss {{ border-left: 4px solid #3EE0C5; }}
  a.ft-focus {{
    border-color: #C6F54A;
    box-shadow: 0 0 0 2px rgba(198,245,74,0.4), 0 0 28px rgba(198,245,74,0.16);
    background: linear-gradient(180deg, rgba(36,52,18,0.98), rgba(10,16,14,0.98));
  }}
  .ft-name {{
    font-family: "Space Grotesk", sans-serif;
    font-size: 15px; font-weight: 600; color: #F4F7F2;
    line-height: 1.15; margin-bottom: 0.16rem;
  }}
  .ft-meta {{
    font-family: "IBM Plex Mono", monospace;
    font-size: 11px; color: #8B978C;
    display: flex; align-items: center; gap: 0.28rem;
  }}
  .ft-meta i {{
    width: 8px; height: 8px; border-radius: 99px; display: inline-block; flex: 0 0 8px;
  }}
  .ft-role {{
    font-family: "IBM Plex Mono", monospace;
    font-size: 11px; color: #C6F54A; margin-top: 0.1rem;
  }}
</style></head><body>
<div class="stage">
  <div class="toolbar">
    <button type="button" data-act="out" title="Zoom out">−</button>
    <span class="readout" id="readout">100%</span>
    <button type="button" data-act="in" title="Zoom in">+</button>
    <button type="button" data-act="fit" title="Fit tree in view">Fit</button>
    <button type="button" data-act="reset" title="Actual size">1:1</button>
  </div>
  <div class="hint">scroll to zoom  ·  drag to pan  ·  click a card</div>
  <div class="vp" id="vp"><div class="world" id="world">{svg}</div></div>
</div>
<script>
(function() {{
  const vp = document.getElementById("vp");
  const world = document.getElementById("world");
  const readout = document.getElementById("readout");
  const cw = {cw}, ch = {ch};
  let scale = 1, tx = 18, ty = 16;
  const MIN = 0.35, MAX = 2.4;
  function apply() {{
    world.style.transform = "translate(" + tx + "px," + ty + "px) scale(" + scale + ")";
    readout.textContent = Math.round(scale * 100) + "%";
  }}
  function fit() {{
    const r = vp.getBoundingClientRect();
    const s = Math.min((r.width - 36) / cw, (r.height - 36) / ch, 1.15);
    scale = Math.max(MIN, s);
    tx = Math.max(12, (r.width - cw * scale) / 2);
    ty = Math.max(12, (r.height - ch * scale) / 2);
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
        q.forEach((v, k) => parent.searchParams.set(k, v));
        window.parent.location.href = parent.toString();
      }} catch (err) {{
        window.top.location.search = href;
      }}
    }});
  }});
  apply();
}})();
</script>
</body></html>""".format(svg=svg, cw=int(canvas_w), ch=int(canvas_h), sh=int(stage_h))


def render_zoomable_tree(
    root: FTNode,
    query_key: str = "slug",
    page: str = "0_Dossier",
    height: Optional[int] = None,
) -> None:
    """Full-stage family tree with wheel zoom, drag pan, and clickable cards."""
    import streamlit.components.v1 as components

    canvas_w, canvas_h, _nodes, _depth = _canvas_size(root)
    svg = tree_svg(root, query_key=query_key, page=page, wrap=False)
    stage_h = int(height) if height else 780
    components.html(
        _viewer_html(svg, canvas_w, canvas_h, stage_h),
        height=stage_h,
        scrolling=False,
    )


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
        st = html.escape(rec.get("protection_status") or "")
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
            '<a class="ft-hy{sel} {pool}" href="{href}">'
            '<span class="ft-name">{name}</span>'
            '<span class="ft-meta">{pool} {het} · {n} hybrid(s) · {st}</span>'
            "</a>".format(
                sel=sel,
                pool="ft-ss" if pool == "SS" else "ft-nss" if pool == "NSS" else "",
                href=href,
                name=name,
                het=het,
                n=n,
                st=st,
            )
        )
    bits.append("</div>")
    return "".join(bits)
