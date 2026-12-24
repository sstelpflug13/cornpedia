"""Assign SS (female) vs NSS (male) pools.

Traditional Corn Belt pattern: female = stiff stalk (BSSS), male = non-stiff stalk
(Lancaster, Iodent, W153R, Midland/Oh7, etc.).

Bare "SS" is not used as a substring token — it matches NON-BSSS.
Unclassified lines are filled from pedigree relatives (not hybrid partners).
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict

from cornpedia.config import NSS_FOUNDERS, SS_FOUNDERS
from cornpedia.names import name_key
from cornpedia.pedigree import opposite_admixture

SS_HET = {"BSSS", "STIFF STALK", "STIFFSTALK", "STIFF-STALK"}
NSS_HET = {
    "LANCASTER", "IODENT", "W153R", "NON-BSSS", "NONBSSS", "NSS",
    "MIDLAND", "OH7", "OH07", "LANC",
    "TROPICAL", "SUWAN", "AMARILLO",
}

FOUNDER_HET = {
    "B73": "BSSS", "B74": "BSSS", "B14": "BSSS", "B37": "BSSS",
    "A632": "BSSS", "A634": "BSSS", "PHG39": "BSSS", "PHJ40": "BSSS",
    "LH132": "BSSS", "PHW52": "BSSS",
    "PHG29": "Iodent", "PHP02": "Iodent", "PH207": "Iodent",
    "Mo17": "Lancaster", "C103": "Lancaster", "Oh43": "Lancaster",
    "PHG47": "Lancaster", "PHZ51": "Lancaster",
    "PHR03": "Lancaster", "Oh7": "Lancaster", "Oh07": "Lancaster",
    "LH82": "W153R",
    "LH195": "BSSS", "LH244": "BSSS", "LH119": "BSSS", "PB80": "BSSS",
    "207": "Iodent", "LH51": "Lancaster", "LH59": "Lancaster",
    "LH123": "Lancaster", "LH123HT": "Lancaster", "LH185": "Lancaster",
    "LH38": "Lancaster", "PHR25": "Lancaster",
    "PA2121": "Tropical", "M37AZ-25": "Tropical", "BA208": "Tropical",
    "M3ZN-1": "Tropical", "PZ7012": "Tropical",
}


def _pool_from_het(het_primary, het_group) -> str:
    blob = " ".join(x for x in (het_primary or "", het_group or "")).upper().replace("_", " ")
    if not blob.strip():
        return "unknown"
    if "NON-BSSS" in blob or "NON BSSS" in blob or "NONBSSS" in blob:
        return "NSS"
    # Tokenize so bare SS cannot match inside other words
    toks = set(blob.replace("-", " ").replace("/", " ").split())
    has_ss = bool(toks & {"BSSS", "STIFFSTALK", "STIFF"}) or "STIFF STALK" in blob
    has_nss = bool(toks & NSS_HET)
    if "IODENT" in blob:
        has_nss = True
    if has_ss and has_nss:
        if blob.strip().startswith("BSSS") or blob.strip().startswith("STIFF"):
            return "SS"
        if "IODENT" in blob or "LANC" in blob:
            return "NSS"
        return "mixed"
    if has_ss:
        return "SS"
    if has_nss:
        return "NSS"
    return "unknown"


def assign_pools(conn: sqlite3.Connection) -> None:
    ss_keys = {name_key(n) for n in SS_FOUNDERS}
    nss_keys = {name_key(n) for n in NSS_FOUNDERS}
    rows = conn.execute(
        "SELECT id, canonical_name, heterotic_primary, heterotic_group, usage FROM inbreds"
    ).fetchall()
    for r in rows:
        pool = None
        if r["canonical_name"] in ss_keys:
            pool = "SS"
        elif r["canonical_name"] in nss_keys:
            pool = "NSS"
        else:
            pool = _pool_from_het(r["heterotic_primary"], r["heterotic_group"])
        usage = r["usage"]
        if not usage:
            if pool == "SS":
                usage = "FEMALE"
            elif pool == "NSS":
                usage = "MALE"
        conn.execute("UPDATE inbreds SET pool=?, usage=? WHERE id=?", (pool, usage, r["id"]))


def impute_from_kinship(conn: sqlite3.Connection) -> dict:
    """Fill missing pool / heterotic_primary from pedigree relatives + founder blood.

    Hybrid partners are not used for pool (they are the opposite pool).
    Founder mix is copied from ancestors when a line has no pedigree_path row.
    """
    ss_keys = {name_key(n) for n in SS_FOUNDERS}
    nss_keys = {name_key(n) for n in NSS_FOUNDERS}
    founder_het = {name_key(k): v for k, v in FOUNDER_HET.items()}

    parents = defaultdict(list)
    children = defaultdict(list)
    for r in conn.execute(
        "SELECT child_id, parent_id, contribution, role FROM pedigree_edges "
        "WHERE parent_id IS NOT NULL AND role IN "
        "('female','male','recurrent','donor','derived','capture')"
    ):
        w = float(r["contribution"]) if r["contribution"] is not None else 0.5
        parents[int(r["child_id"])].append((int(r["parent_id"]), w))
        children[int(r["parent_id"])].append((int(r["child_id"]), w))

    lines = {}
    for r in conn.execute(
        "SELECT id, pool, usage, heterotic_primary, ss_frac, nss_frac FROM inbreds WHERE is_stub=0"
    ):
        lines[int(r["id"])] = {
            "pool": r["pool"] or "unknown",
            "usage": r["usage"],
            "het": r["heterotic_primary"],
            "ss": float(r["ss_frac"]) if r["ss_frac"] is not None else None,
            "nss": float(r["nss_frac"]) if r["nss_frac"] is not None else None,
        }

    def classified(pid):
        p = lines.get(pid, {}).get("pool")
        return p if p in {"SS", "NSS"} else None

    n_pool = 0
    for _round in range(8):
        changed = 0
        for iid, rec in lines.items():
            if rec["pool"] in {"SS", "NSS"}:
                continue
            guess = None
            if rec["ss"] is not None or rec["nss"] is not None:
                ss, nss = rec["ss"] or 0.0, rec["nss"] or 0.0
                if ss + nss >= 0.05:
                    guess = "SS" if ss >= nss else "NSS"
            if guess is None:
                votes = defaultdict(float)
                for pid, w in parents.get(iid, []):
                    pl = classified(pid)
                    if pl:
                        votes[pl] += w
                if votes:
                    guess = max(votes, key=votes.get)
            if guess is None:
                votes = defaultdict(float)
                for cid, w in children.get(iid, []):
                    pl = classified(cid)
                    if pl:
                        votes[pl] += 0.35 * w
                if votes:
                    guess = max(votes, key=votes.get)
            if guess is None:
                usage = (rec["usage"] or "").upper()
                if usage.startswith("FEM"):
                    guess = "SS"
                elif usage.startswith("MALE"):
                    guess = "NSS"
            if guess in {"SS", "NSS"}:
                rec["pool"] = guess
                changed += 1
                n_pool += 1
                usage = rec["usage"]
                if not usage:
                    usage = "FEMALE" if guess == "SS" else "MALE"
                conn.execute(
                    "UPDATE inbreds SET pool=?, usage=? WHERE id=?",
                    (guess, usage, iid),
                )
        if changed == 0:
            break

    # Heterotic group from dominant founder
    founder_name = {}
    for r in conn.execute(
        "SELECT id, display_name FROM inbreds WHERE display_name IN ({})".format(
            ",".join("?" * len(FOUNDER_HET))
        ),
        list(FOUNDER_HET.keys()),
    ):
        founder_name[int(r["id"])] = r["display_name"]

    n_het = 0
    for iid, rec in lines.items():
        if rec["het"]:
            continue
        best = None
        best_v = 0.0
        for r in conn.execute(
            "SELECT founder_id, contribution FROM founder_contributions "
            "WHERE inbred_id=? AND method IN ('pedigree_path','kinship_imputed')",
            (iid,),
        ):
            fname = founder_name.get(int(r["founder_id"]))
            if not fname:
                continue
            if float(r["contribution"]) > best_v:
                best_v = float(r["contribution"])
                best = FOUNDER_HET.get(fname)
        if best:
            rec["het"] = best
            n_het += 1
            conn.execute(
                "UPDATE inbreds SET heterotic_primary=?, heterotic_group=COALESCE(heterotic_group, ?) WHERE id=?",
                (best, best, iid),
            )

    n_found = _impute_founder_blood(conn, parents, ss_keys, nss_keys)
    return {"pool": n_pool, "het": n_het, "founder": n_found}


def _impute_founder_blood(conn, parents, ss_keys, nss_keys) -> int:
    have = {
        int(r["inbred_id"])
        for r in conn.execute(
            "SELECT DISTINCT inbred_id FROM founder_contributions WHERE method='pedigree_path'"
        )
    }
    vecs = defaultdict(dict)
    founder_key = {}
    for r in conn.execute(
        """
        SELECT c.inbred_id, c.founder_id, c.contribution, f.canonical_name
        FROM founder_contributions c
        JOIN inbreds f ON f.id = c.founder_id
        WHERE c.method='pedigree_path'
        """
    ):
        vecs[int(r["inbred_id"])][int(r["founder_id"])] = float(r["contribution"])
        founder_key[int(r["founder_id"])] = r["canonical_name"]

    conn.execute("DELETE FROM founder_contributions WHERE method='kinship_imputed'")
    n = 0
    missing = [
        int(r["id"])
        for r in conn.execute("SELECT id FROM inbreds WHERE is_stub=0")
        if int(r["id"]) not in have
    ]
    for iid in missing:
        acc = defaultdict(float)
        wsum = 0.0
        stack = [(pid, w, 1) for pid, w in parents.get(iid, [])]
        seen = {iid}
        while stack:
            nid, w, dist = stack.pop()
            if nid in seen or dist > 4:
                continue
            seen.add(nid)
            if nid in vecs:
                for fid, val in vecs[nid].items():
                    acc[fid] += w * (0.5 ** (dist - 1)) * val
                wsum += w * (0.5 ** (dist - 1))
            else:
                for pid, pw in parents.get(nid, []):
                    stack.append((pid, w * pw, dist + 1))
        if wsum <= 0 or not acc:
            continue
        ss = nss = 0.0
        for fid, val in acc.items():
            frac = val / wsum
            if frac < 0.02:
                continue
            conn.execute(
                "INSERT OR REPLACE INTO founder_contributions "
                "(inbred_id, founder_id, contribution, method) VALUES (?,?,?,'kinship_imputed')",
                (iid, fid, round(frac, 4)),
            )
            key = founder_key.get(fid)
            if key in ss_keys:
                ss += frac
            elif key in nss_keys:
                nss += frac
        pool_row = conn.execute("SELECT pool FROM inbreds WHERE id=?", (iid,)).fetchone()
        pool = pool_row["pool"] if pool_row else None
        adm = opposite_admixture(pool, ss, nss)
        conn.execute(
            "UPDATE inbreds SET ss_frac=?, nss_frac=?, admixture=? WHERE id=?",
            (
                round(ss, 4) if ss else 0.0,
                round(nss, 4) if nss else 0.0,
                None if adm is None else round(float(adm), 4),
                iid,
            ),
        )
        n += 1
    return n
