"""Transparent hybrid pair scorer — five inspectable signals, no fake PHG.

Weights are fixed and shown on every card. Commercial hybrid_links exclude G2F.
"""

from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

import pandas as pd

from cornpedia.config import NSS_FOUNDERS, SS_FOUNDERS
from cornpedia.names import company_fold, name_key as _name_key

# Transparent mix. Relatives-of-winners is the largest term on purpose.
WEIGHTS = {
    "pool_founder": 0.22,
    "rm_nick": 0.12,
    "relatives": 0.36,
    "fto_role": 0.12,
    "kinship_comp": 0.10,
    "trait_fit": 0.08,
}

FTO_SCORE = {
    "ex-pvp": 1.0,
    "off-patent": 1.0,
    "never-protected": 0.82,
    "no-record": 0.35,
    "pending-pvp": 0.40,
    "on-pvp": 0.22,
    "on-patent": 0.12,
}

SS_FOUNDER_KEYS = {_name_key(n) for n in SS_FOUNDERS}
NSS_FOUNDER_KEYS = {_name_key(n) for n in NSS_FOUNDERS}
CAPTURE_NOTES = {
    "PHG29": "P3737 Iodent parent",
    "PHP02": "P3751 Iodent female",
    "PHG47": "P3737 and P3751 Oh43-type male",
    "PHW52": "P3180 SS female",
    "PHG39": "P3358 SS female (G39)",
    "PHR03": "Pioneer Midland NSS",
    "LH123": "self of Pioneer 3535 · Lancaster",
}
G2F_TESTERS = ("LH195", "LH244", "PHZ51", "PHP02")

_CACHE: Dict[int, dict] = {}


def _g2f_src(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT id FROM sources WHERE code='g2f'").fetchone()
    return int(row["id"]) if row else -1


def _cosine(a: Dict[int, float], b: Dict[int, float]) -> float:
    if not a or not b:
        return 0.0
    keys = set(a) | set(b)
    dot = sum(a.get(k, 0.0) * b.get(k, 0.0) for k in keys)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na <= 0 or nb <= 0:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def rm_kernel(delta: Optional[float], female_rm=None, male_rm=None) -> Tuple[float, str]:
    """Empirical nick score. Commercial pairs concentrate at ΔRM 0–6."""
    if delta is None:
        return 0.45, "RM unknown"
    d = abs(float(delta))
    # σ ≈ 3.5 from the commercial histogram; Δ12 is a red flag
    score = math.exp(-0.5 * (d / 3.5) ** 2)
    if d <= 6:
        band = "inside 80% of commercial pairs"
    elif d <= 10:
        band = "long nick — uncommon"
    else:
        band = "red flag unless G2F says otherwise"
    note = "ΔRM {:.0f} ({})".format(d, band)
    if female_rm is not None and male_rm is not None and female_rm < male_rm:
        score = min(1.0, score + 0.06)
        note += "; female earlier than male"
    elif female_rm is not None and male_rm is not None and female_rm > male_rm + 3:
        score = max(0.0, score - 0.08)
        note += "; female later than male"
    return score, note


def _load_graph(conn: sqlite3.Connection) -> dict:
    key = id(conn)
    if key in _CACHE:
        return _CACHE[key]
    g2f = _g2f_src(conn)
    pairs = defaultdict(int)
    partners = defaultdict(lambda: defaultdict(int))
    for r in conn.execute(
        """
        SELECT l.inbred_id, l.other_parent_id
        FROM hybrid_links l
        WHERE l.other_parent_id IS NOT NULL AND IFNULL(l.source_id, -1) != ?
        """,
        (g2f,),
    ):
        a, b = int(r["inbred_id"]), int(r["other_parent_id"])
        if a == b:
            continue
        pairs[(a, b)] += 1
        partners[a][b] += 1
    founders = defaultdict(dict)
    founder_names = {}
    for r in conn.execute(
        """
        SELECT c.inbred_id, c.founder_id, c.contribution, f.display_name, f.pool
        FROM founder_contributions c
        JOIN inbreds f ON f.id = c.founder_id
        WHERE c.method='pedigree_path' AND c.contribution >= 0.02
        """
    ):
        founders[int(r["inbred_id"])][int(r["founder_id"])] = float(r["contribution"])
        founder_names[int(r["founder_id"])] = (r["display_name"], r["pool"])
    lines = {}
    for r in conn.execute(
        """
        SELECT id, display_name, slug, pool, usage, protection_status, heterotic_primary,
               maturity_rm, n_commercial_hybrids, n_patented_progeny, g2f_typed,
               g2f_context, admixture, ss_frac, nss_frac, germplasm_origin
        FROM inbreds WHERE is_stub=0
        """
    ):
        rec = dict(r)
        rec["company"] = company_fold(rec.get("germplasm_origin"))
        lines[int(r["id"])] = rec
    traits = defaultdict(dict)
    for r in conn.execute(
        """
        SELECT inbred_id, trait_code, AVG(value_num) AS val
        FROM traits
        WHERE value_num IS NOT NULL
          AND trait_code IN (
            'root_lodging','stalk_lodging','brittle_snap','green_snap',
            'plant_height','test_weight','ear_length','goss_wilt'
          )
        GROUP BY 1, 2
        """
    ):
        traits[int(r["inbred_id"])][r["trait_code"]] = float(r["val"])
    testers = {}
    for name in G2F_TESTERS:
        row = conn.execute("SELECT id FROM inbreds WHERE display_name=?", (name,)).fetchone()
        if row:
            testers[name] = int(row["id"])
    graph = {
        "pairs": pairs,
        "partners": partners,
        "founders": founders,
        "founder_names": founder_names,
        "lines": lines,
        "traits": traits,
        "testers": testers,
        "g2f": g2f,
    }
    _CACHE[key] = graph
    return graph


def clear_recommend_cache() -> None:
    _CACHE.clear()


def _subvec(vec: Dict[int, float], founder_names: dict, pool: str) -> Dict[int, float]:
    out = {}
    for fid, val in vec.items():
        rec = founder_names.get(fid)
        if rec and rec[1] == pool:
            out[fid] = val
    return out


def _capture_flags(vec: Dict[int, float], founder_names: dict) -> List[str]:
    flags = []
    by_name = {}
    for fid, val in vec.items():
        rec = founder_names.get(fid)
        if rec:
            by_name[rec[0]] = val
    phg47 = by_name.get("PHG47", 0.0)
    for code, iodent in (("P3737", "PHG29"), ("P3751", "PHP02")):
        val = by_name.get(iodent, 0.0)
        if val >= 0.2 and phg47 >= 0.2:
            flags.append(
                "{} self / capture ({:.0%} {} + {:.0%} PHG47)".format(code, val, iodent, phg47)
            )
    for name, note in CAPTURE_NOTES.items():
        val = by_name.get(name, 0.0)
        if val >= 0.25:
            flags.append("{} {:.0%} ({})".format(name, val, note))
    return flags


def _pool_founder_term(src, partner, src_vec, p_vec, founder_names) -> Tuple[float, str]:
    sp, pp = src.get("pool"), partner.get("pool")
    if sp in {"SS", "NSS"} and pp in {"SS", "NSS"}:
        opp = 1.0 if sp != pp else 0.18
        label = "{} × {}".format(sp, pp)
        if sp != pp:
            label += " (traditional SS × NSS)"
        else:
            label += " — unusual same-pool"
    else:
        opp = 0.45
        label = "pool {} × {}".format(sp or "?", pp or "?")
    sh, ph = src.get("heterotic_primary"), partner.get("heterotic_primary")
    if sh == "Iodent" or ph == "Iodent":
        label += "; Iodent is NSS even as female"
    overlap = 0.0
    if sp in {"SS", "NSS"}:
        overlap = _cosine(_subvec(src_vec, founder_names, sp), _subvec(p_vec, founder_names, sp))
    leak = float(partner.get("admixture") or 0.0) if pp != sp else 0.0
    score = opp * (1.0 - 0.55 * overlap) * (1.0 - 0.45 * min(leak, 0.5))
    bits = [label]
    if overlap >= 0.25:
        bits.append("same-pool founder overlap {:.2f}".format(overlap))
    if leak >= 0.05:
        bits.append("partner opposite-pool admixture {:.0%}".format(leak))
    return max(0.0, min(1.0, score)), "; ".join(bits)


def _fto_term(src, partner) -> Tuple[float, str]:
    st = partner.get("protection_status") or "no-record"
    score = FTO_SCORE.get(st, 0.35)
    bits = ["partner {}".format(st)]
    src_st = src.get("protection_status")
    if src_st in {"ex-pvp", "off-patent", "never-protected"} and st in {"ex-pvp", "off-patent"}:
        score = min(1.0, score + 0.08)
        bits.append("protection ended on both")
    su = (src.get("usage") or "").upper()
    pu = (partner.get("usage") or "").upper()
    if src.get("pool") == "SS" and (pu.startswith("MALE") or partner.get("pool") == "NSS"):
        score = min(1.0, score + 0.08)
        bits.append("production slots SS female × NSS male")
    elif src.get("pool") == "NSS" and partner.get("pool") == "SS":
        bits.append("NSS male × SS female — still SS × NSS")
    elif src.get("pool") == "NSS" and pu.startswith("FEM") and partner.get("pool") == "NSS":
        bits.append("NSS used as female — still NSS × SS")
    elif su.startswith("MALE") and pu.startswith("MALE") and src.get("pool") == partner.get("pool"):
        score *= 0.7
        bits.append("both listed as males")
    return score, "; ".join(bits)


def _relatives_term(graph, fid: int, pid: int, src_pool: Optional[str]) -> Tuple[float, str, int, float]:
    pairs = graph["pairs"]
    founders = graph["founders"]
    lines = graph["lines"]
    exact = pairs.get((fid, pid), 0) + pairs.get((pid, fid), 0)
    src_vec = founders.get(fid, {})
    sim_f = []
    sim_p = []
    p_vec = founders.get(pid, {})
    for oid, line in lines.items():
        if oid in {fid, pid} or line.get("g2f_context"):
            continue
        if src_pool and line.get("pool") and line.get("pool") != src_pool:
            # similar on the focal side should be same pool
            pass
        kf = _cosine(src_vec, founders.get(oid, {}))
        if kf >= 0.45 and (not src_pool or line.get("pool") == src_pool):
            sim_f.append((oid, kf))
        kp = _cosine(p_vec, founders.get(oid, {}))
        opp = "NSS" if src_pool == "SS" else "SS" if src_pool == "NSS" else None
        if kp >= 0.45 and (not opp or line.get("pool") == opp or line.get("pool") == lines.get(pid, {}).get("pool")):
            sim_p.append((oid, kp))
    sim_f = sorted(sim_f, key=lambda x: -x[1])[:16]
    sim_p = sorted(sim_p, key=lambda x: -x[1])[:16]
    neighbor = 0.0
    for oid, kf in sim_f:
        neighbor += (pairs.get((oid, pid), 0) + pairs.get((pid, oid), 0)) * kf
    for oid, kp in sim_p:
        neighbor += (pairs.get((fid, oid), 0) + pairs.get((oid, fid), 0)) * kp
    for a, kf in sim_f[:6]:
        for b, kp in sim_p[:6]:
            neighbor += (pairs.get((a, b), 0) + pairs.get((b, a), 0)) * kf * kp * 0.2
    raw = exact * 4.0 + neighbor
    score = math.log1p(raw) / math.log1p(24.0)
    score = max(0.0, min(1.0, score))
    note = (
        "{} patented/disclosed hybrid(s) of this exact pair; "
        "{:.1f} on progeny / half-sibs of proven partners"
    ).format(exact, neighbor)
    return score, note, exact, neighbor


def _trait_fit(graph, fid: int, pid: int) -> Tuple[float, str]:
    """Additive mid-parent vetoes: bad×bad roots, tall×tall, low TW×low TW."""
    ta = graph.get("traits", {}).get(fid, {})
    tb = graph.get("traits", {}).get(pid, {})
    if not ta and not tb:
        return 0.55, "no quantitative traits on file"
    vetoes = ("root_lodging", "stalk_lodging", "plant_height", "test_weight")
    snap = ("brittle_snap", "green_snap")
    if not any(c in ta and c in tb for c in vetoes) and not (
        any(c in ta for c in snap) and any(c in tb for c in snap)
    ):
        return 0.55, "no trait measured on both lines"
    hits = []
    score = 1.0

    def both(code, kind):
        va, vb = ta.get(code), tb.get(code)
        if va is None or vb is None:
            return None
        return va, vb

    roots = both("root_lodging", "high")
    if roots and roots[0] >= 8 and roots[1] >= 8:
        score -= 0.45
        hits.append("bad roots × bad roots ({:.0f}/{:.0f}%)".format(*roots))
    stalk = both("stalk_lodging", "high")
    if stalk and stalk[0] >= 8 and stalk[1] >= 8:
        score -= 0.35
        hits.append("stalk lodge × stalk lodge")
    snap_a = ta.get("brittle_snap", ta.get("green_snap"))
    snap_b = tb.get("brittle_snap", tb.get("green_snap"))
    if snap_a is not None and snap_b is not None and snap_a >= 8 and snap_b >= 8:
        score -= 0.40
        hits.append("greensnap × greensnap")
    ht = both("plant_height", "high")
    if ht and ht[0] >= 280 and ht[1] >= 280:
        score -= 0.25
        hits.append("tall × tall ({:.0f}/{:.0f} cm)".format(*ht))
    tw = both("test_weight", "low")
    if tw and tw[0] <= 54 and tw[1] <= 54:
        score -= 0.30
        hits.append("low TW × low TW")
    if not hits:
        return 0.72, "no additive red flags on file"
    return max(0.05, score), "; ".join(hits)


def _g2f_pair_stats(conn: sqlite3.Connection, fid: int, pid: int, testers: dict, founders: dict) -> dict:
    row = conn.execute(
        """
        SELECT COUNT(*) n, ROUND(AVG(yield_bu),1) yld,
               ROUND(AVG(silk_days - anthesis_days), 2) asi
        FROM g2f_plots
        WHERE (female_id=? AND male_id=?) OR (female_id=? AND male_id=?)
        """,
        (fid, pid, pid, fid),
    ).fetchone()
    out = {"n": int(row["n"] or 0), "yield": row["yld"], "asi": row["asi"], "via": None}
    if out["n"]:
        out["via"] = "this pair"
        return out
    # Tester neighborhood: if focal is close to a G2F tester, use tester × partner plots
    src_vec = founders.get(fid, {})
    best = None
    for name, tid in testers.items():
        if tid in {fid, pid}:
            key = tid
        else:
            if _cosine(src_vec, founders.get(tid, {})) < 0.5:
                continue
            key = tid
        row = conn.execute(
            """
            SELECT COUNT(*) n, ROUND(AVG(yield_bu),1) yld,
                   ROUND(AVG(silk_days - anthesis_days), 2) asi
            FROM g2f_plots
            WHERE (female_id=? AND male_id=?) OR (female_id=? AND male_id=?)
            """,
            (key, pid, pid, key),
        ).fetchone()
        n = int(row["n"] or 0)
        if n and (best is None or n > best[0]):
            best = (n, row["yld"], row["asi"], name)
    if best:
        out = {"n": best[0], "yield": best[1], "asi": best[2], "via": "tester {}".format(best[3])}
    return out


def _candidates(graph, fid: int, src) -> List[int]:
    lines = graph["lines"]
    partners = graph["partners"].get(fid, {})
    src_pool = src.get("pool")
    opp = "NSS" if src_pool == "SS" else "SS" if src_pool == "NSS" else None
    ranked = []
    for oid, rec in lines.items():
        if oid == fid or rec.get("g2f_context"):
            continue
        if opp and rec.get("pool") not in {opp, None, "unknown", "mixed"}:
            if rec.get("pool") == src_pool and rec.get("heterotic_primary") != "Iodent":
                continue
        score = 0
        score += 8 if oid in partners else 0
        score += min(6, int(rec.get("n_commercial_hybrids") or 0) / 5)
        if rec.get("protection_status") in {"ex-pvp", "off-patent"}:
            score += 4
        if rec.get("maturity_rm") is not None and src.get("maturity_rm") is not None:
            score += 1
        if rec.get("pool") == opp:
            score += 3
        ranked.append((score, oid))
    ranked.sort(reverse=True)
    picked = [oid for _, oid in ranked[:180]]
    for oid in partners:
        if oid in lines and oid not in picked and not lines[oid].get("g2f_context"):
            picked.append(oid)
    return picked


def score_pair(conn: sqlite3.Connection, female_id: int, male_id: int) -> Optional[Dict]:
    """Score one ordered pair. Used by tests and the card builder."""
    graph = _load_graph(conn)
    return _score(conn, graph, female_id, male_id)


def _score(conn, graph, fid: int, pid: int) -> Optional[Dict]:
    lines = graph["lines"]
    src, partner = lines.get(fid), lines.get(pid)
    if not src or not partner:
        return None
    src_vec = graph["founders"].get(fid, {})
    p_vec = graph["founders"].get(pid, {})
    pf, pf_note = _pool_founder_term(src, partner, src_vec, p_vec, graph["founder_names"])
    frm, prm = src.get("maturity_rm"), partner.get("maturity_rm")
    delta = None if frm is None or prm is None else abs(float(frm) - float(prm))
    # production nick: treat SS as female RM when possible
    if src.get("pool") == "NSS" and partner.get("pool") == "SS":
        rm_s, rm_note = rm_kernel(delta, female_rm=prm, male_rm=frm)
    else:
        rm_s, rm_note = rm_kernel(delta, female_rm=frm, male_rm=prm)
    rel_s, rel_note, exact, neighbor = _relatives_term(graph, fid, pid, src.get("pool"))
    fto_s, fto_note = _fto_term(src, partner)
    kin = _cosine(src_vec, p_vec)
    kin_s = 1.0 - kin if (src_vec and p_vec) else 0.50
    kin_note = "founder kinship {:.2f}".format(kin) if (src_vec or p_vec) else "no founder path"
    tr_s, tr_note = _trait_fit(graph, fid, pid)
    terms = {
        "pool_founder": pf,
        "rm_nick": rm_s,
        "relatives": rel_s,
        "fto_role": fto_s,
        "kinship_comp": kin_s,
        "trait_fit": tr_s,
    }
    score = sum(WEIGHTS[k] * terms[k] for k in WEIGHTS)
    src_co = src.get("company")
    p_co = partner.get("company")
    proven = exact >= 1
    speculative = (not proven) and bool(src_co and p_co and src_co != p_co)
    g2f = _g2f_pair_stats(conn, fid, pid, graph["testers"], graph["founders"])
    flags = _capture_flags(p_vec, graph["founder_names"])
    if src.get("heterotic_primary") == "Iodent" or partner.get("heterotic_primary") == "Iodent":
        flags.append("Iodent remains NSS × SS")
    conf = 0.28
    if exact:
        conf += 0.22
    if exact >= 3:
        conf += 0.12
    if frm is not None and prm is not None:
        conf += 0.10
    if src_vec and p_vec:
        conf += 0.08
    if g2f["n"] >= 8:
        conf += 0.08
    if partner.get("protection_status") in {"on-patent", "on-pvp"}:
        conf -= 0.08
    conf = max(0.15, min(0.88, conf))
    return {
        "focal_id": fid,
        "partner_id": pid,
        "focal": src["display_name"],
        "partner": partner["display_name"],
        "partner_slug": partner["slug"],
        "focal_pool": src.get("pool"),
        "partner_pool": partner.get("pool"),
        "focal_het": src.get("heterotic_primary"),
        "partner_het": partner.get("heterotic_primary"),
        "partner_status": partner.get("protection_status"),
        "focal_status": src.get("protection_status"),
        "focal_rm": frm,
        "partner_rm": prm,
        "delta_rm": delta,
        "score": round(score, 4),
        "terms": {k: round(v, 3) for k, v in terms.items()},
        "weights": WEIGHTS,
        "notes": {
            "pool_founder": pf_note,
            "rm_nick": rm_note,
            "relatives": rel_note,
            "fto_role": fto_note,
            "kinship_comp": kin_note,
            "trait_fit": tr_note,
        },
        "historical_hybrids": exact,
        "proven": proven,
        "speculative": speculative,
        "focal_company": src_co,
        "partner_company": p_co,
        "neighbor_hybrids": round(neighbor, 2),
        "kinship": round(kin, 3),
        "admixture": partner.get("admixture"),
        "flags": flags,
        "g2f": g2f,
        "confidence": round(conf, 3),
    }


def rank_partners(conn: sqlite3.Connection, inbred_id: int, limit: int = 8) -> pd.DataFrame:
    cards = breeding_cards(conn, inbred_id, n_partners=max(limit, 8))
    if not cards:
        return pd.DataFrame()
    rows = []
    for c in cards:
        rows.append(
            {
                "partner": c["partner"],
                "slug": c["partner_slug"],
                "pool": c["partner_pool"],
                "group": c["partner_het"],
                "status": c["partner_status"],
                "score": c["score"],
                "pool_founder": c["terms"]["pool_founder"],
                "rm_nick": c["terms"]["rm_nick"],
                "relatives": c["terms"]["relatives"],
                "fto_role": c["terms"]["fto_role"],
                "kinship_comp": c["terms"]["kinship_comp"],
                "kind": "proven" if c.get("proven") else ("speculative" if c.get("speculative") else "guess"),
                "historical_hybrids": c["historical_hybrids"],
                "neighbor_hybrids": c["neighbor_hybrids"],
                "kinship": c["kinship"],
                "delta_rm": c["delta_rm"],
                "confidence": c["confidence"],
            }
        )
    return pd.DataFrame(rows).head(limit)


def adaptation_zones(
    conn: sqlite3.Connection, female_id: int, male_id: int, top_n: int = 3
) -> List[Dict]:
    rows = conn.execute(
        """
        SELECT env_name, env_key, predicted_value, confidence
        FROM predictions
        WHERE female_id=? AND male_id=? AND trait='yield'
        ORDER BY predicted_value DESC
        LIMIT ?
        """,
        (female_id, male_id, top_n),
    ).fetchall()
    if not rows:
        # try swapped
        rows = conn.execute(
            """
            SELECT env_name, env_key, predicted_value, confidence
            FROM predictions
            WHERE female_id=? AND male_id=? AND trait='yield'
            ORDER BY predicted_value DESC
            LIMIT ?
            """,
            (male_id, female_id, top_n),
        ).fetchall()
    return [dict(r) for r in rows]


def breeding_cards(conn: sqlite3.Connection, inbred_id: int, n_partners: int = 5) -> List[Dict]:
    graph = _load_graph(conn)
    src = graph["lines"].get(int(inbred_id))
    if src is None:
        return []
    scored = []
    for pid in _candidates(graph, int(inbred_id), src):
        rec = _score(conn, graph, int(inbred_id), int(pid))
        if rec is not None:
            scored.append(rec)
    scored.sort(key=lambda r: (-r["score"], -r["historical_hybrids"]))
    cards = []
    for rec in scored[:n_partners]:
        rec = dict(rec)
        rec["male"] = rec["partner"]
        rec["female"] = rec["focal"]
        rec["zones"] = adaptation_zones(conn, rec["focal_id"], rec["partner_id"], top_n=3)
        rec["rationale"] = _card_rationale(rec)
        cards.append(rec)
    return cards


def _card_rationale(rec: Dict) -> str:
    bits = [
        rec["notes"]["pool_founder"],
        rec["notes"]["rm_nick"],
        rec["notes"]["relatives"],
        rec["notes"]["kinship_comp"],
        rec["notes"]["fto_role"],
        rec["notes"].get("trait_fit") or "",
    ]
    if rec.get("proven"):
        bits.insert(0, "PROVEN patented/disclosed hybrid")
    elif rec.get("speculative"):
        bits.insert(0, "SPECULATIVE {} × {}".format(rec.get("focal_company") or "?", rec.get("partner_company") or "?"))
    if rec.get("admixture"):
        bits.append("opp-pool admixture {:.0%}".format(float(rec["admixture"])))
    g2f = rec.get("g2f") or {}
    if g2f.get("n"):
        asi = "ASI {:+.1f} d".format(g2f["asi"]) if g2f.get("asi") is not None else "ASI n/a"
        yld = "{} bu".format(g2f["yield"]) if g2f.get("yield") is not None else "yield n/a"
        bits.append("G2F {} · {} ({}, n={})".format(yld, asi, g2f.get("via") or "plots", g2f["n"]))
    bits.extend(rec.get("flags") or [])
    return " · ".join(bits)


def heterotic_matrix(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT COALESCE(a.heterotic_primary, 'Unknown') AS female_group,
               COALESCE(b.heterotic_primary, 'Unknown') AS male_group,
               COUNT(*) AS n_hybrids
        FROM hybrids h
        JOIN inbreds a ON a.id = h.female_id
        JOIN inbreds b ON b.id = h.male_id
        GROUP BY 1, 2
        ORDER BY n_hybrids DESC
        """,
        conn,
    )


def bottleneck(conn: sqlite3.Connection) -> pd.DataFrame:
    """Share of non-stub inbreds with ≥5% pedigree contribution from each founder."""
    return pd.read_sql_query(
        """
        SELECT f.display_name AS founder, f.slug,
               COUNT(*) AS n_descendants,
               ROUND(AVG(c.contribution), 3) AS mean_contribution,
               ROUND(SUM(CASE WHEN i.protection_status IN ('on-patent','on-pvp') THEN 1 ELSE 0 END) * 1.0
                     / COUNT(*), 3) AS frac_still_protected
        FROM founder_contributions c
        JOIN inbreds f ON f.id = c.founder_id
        JOIN inbreds i ON i.id = c.inbred_id
        WHERE c.contribution >= 0.05 AND i.is_stub = 0 AND c.method = 'pedigree_path'
        GROUP BY f.id
        ORDER BY n_descendants DESC
        """,
        conn,
    )
