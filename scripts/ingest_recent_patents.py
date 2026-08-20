#!/usr/bin/env python3
"""Harvest US field-corn inbred + hybrid patents from the last 5 years.

Covers Pioneer, Syngenta/GH, and Monsanto/Bayer title conventions via
FreePatentsOnline title search. New grants are inserted with pedigree
edges when the origin/breeding-history text names both parents, then
progeny / hybrid counts are recomputed.
"""

from __future__ import annotations

import argparse
import random
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import PATENT_CACHE  # noqa: E402
from cornpedia.db import connect, ensure_columns  # noqa: E402
from cornpedia.ingest.build import Catalog, compute_status_and_metrics  # noqa: E402
from cornpedia.names import (  # noqa: E402
    canonicalize_org,
    display_name,
    name_key,
    slugify,
)
from cornpedia.pedigree import parse_pedigree  # noqa: E402

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
FPO_SEARCH = (
    "https://www.freepatentsonline.com/result.html?p={page}&srch=xpr"
    "&query_txt={query}&uspat=on&date_range={rng}"
    "&stemming=on&sort=chron&search=Search"
)
FPO_HTML = "https://www.freepatentsonline.com/{}.html"

# Title searches covering the three commercial houses.
INBRED_QUERIES = (
    'TTL/"Plants and seeds of corn variety"',   # Monsanto / Bayer
    'TTL/"Maize inbred"',                       # Pioneer
    'TTL/"Inbred maize variety"',               # Pioneer
    'TTL/"Inbred maize line"',                  # Pioneer
    'TTL/"Corn line"',                          # Syngenta
    'TTL/"Variety corn line"',                  # Syngenta
    'TTL/"Inbred corn line"',                   # Syngenta / others
)
HYBRID_QUERIES = (
    'TTL/"Plants and seeds of hybrid corn variety"',  # Monsanto
    'TTL/"Maize hybrid"',                             # Pioneer
    'TTL/"Hybrid corn variety"',                      # Monsanto / others
)

_TITLE_INBRED = [
    re.compile(r"(?i)plants and seeds of corn variety\s+([A-Z0-9][-A-Z0-9]+)"),
    re.compile(r"(?i)maize inbred(?: variety| line)?\s+([A-Z0-9][-A-Z0-9]+)"),
    re.compile(r"(?i)inbred maize (?:variety|line)\s+([A-Z0-9][-A-Z0-9]+)"),
    re.compile(r"(?i)inbred corn (?:line|plant)\s+([A-Z0-9][-A-Z0-9]+)"),
    re.compile(r"(?i)variety corn line\s+([A-Z0-9][-A-Z0-9]+)"),
    re.compile(r"(?i)corn line\s+([A-Z0-9][-A-Z0-9]+)"),
]
_TITLE_HYBRID = [
    re.compile(r"(?i)plants and seeds of hybrid corn variety\s+([A-Z0-9][-A-Z0-9]+)"),
    re.compile(r"(?i)hybrid corn variety\s+([A-Z0-9][-A-Z0-9]+)"),
    re.compile(r"(?i)maize hybrid\s+([A-Z0-9][-A-Z0-9]+)"),
]
_SKIP_TITLE = re.compile(
    r"(?i)\b(method|sorghum|soybean|wheat|rice|cotton|peanut|waxy|"
    r"sweet corn|popcorn|event |transformation|editing)\b"
)
# Variety-code-ish token. Requires a house prefix or a digit so OCR
# English ("reference", "herein") cannot become a parent name.
_VAR = (
    r"(?:PH[A-Z0-9I]{3,10}|CV[A-Z0-9]{4,12}|1P[A-Z0-9]{3,10}"
    r"|NP[A-Z0-9]{3,12}|LH[A-Z0-9]{2,10}"
    r"|(?:DK|NK|ZM|GH|KW|KI|LR|TP|SG)[A-Z0-9]{2,12}"
    r"|AN\d[A-Z0-9]{1,10}"
    r"|[1-9][A-Z]{2,5}[A-Z0-9]{2,10}"
    r"|[A-Z]{1,4}\d[A-Z0-9-]{1,12})"
)
_PARENT_PATS = [
    re.compile(
        r"(?i)derived from a cross between(?: the lines?)?\s+"
        r"(" + _VAR + r")\s+and\s+(" + _VAR + r")"
    ),
    re.compile(
        r"(?i)a cross was made between(?: inbred(?: maize)?(?: variety| line)?)?\s+"
        r"(" + _VAR + r")\s+and(?: inbred(?: maize)?(?: variety| line)?)?\s+"
        r"(" + _VAR + r")"
    ),
    re.compile(
        r"(?i)crossing inbred(?: maize)?(?: variety| line)?\s+"
        r"(" + _VAR + r")\s+(?:with|and)\s+inbred(?: maize)?(?: variety| line)?\s+"
        r"(" + _VAR + r")"
    ),
    re.compile(
        r"(?i)produced by crossing\s+(" + _VAR + r")\s+(?:with|and)\s+(" + _VAR + r")"
    ),
    re.compile(
        r"(?i)hybrid.{0,40}(?:was )?(?:produced|made) by crossing\s+"
        r"(" + _VAR + r")\s+(?:with|and)\s+(" + _VAR + r")"
    ),
    # Syngenta origin blocks often read "X was derived from the cross Y/Z"
    re.compile(
        r"(?i)derived from(?: the)? cross(?: of| between)?\s+"
        r"(" + _VAR + r")\s*/\s*(" + _VAR + r")"
    ),
    # OCR-garbled Pioneer: "inbred line PHIDF8 and inbred line PHIMJS5"
    re.compile(
        r"(?i)inbred(?: maize)?(?: variety| line)\s+(" + _VAR + r")"
        r"\s+and\s+inbred(?: maize)?(?: variety| line)\s+(" + _VAR + r")"
    ),
]
_CROSS_ANCHOR = re.compile(
    r"(?i)(?:a cross was made|derived from a cross|produced by crossing|"
    r"developed by crossing|originated from a cross|from the cross of)"
)
_GENERIC_TOK = {
    "THE", "AND", "WAS", "FROM", "CROSS", "BETWEEN", "LINES", "LINE",
    "INBRED", "MAIZE", "VARIETY", "CORN", "PLANT", "PLANTS", "SEEDS",
    "HYBRID", "FOLLOWING", "METHOD", "DEVELOPED", "DERIVED", "PRODUCED",
    "WITH", "MADE", "SELFING", "GENERATION", "HISTORY", "BREEDING",
    "PLANTING", "RESULTING", "USING", "EAR", "ROW", "PEDIGREE",
    "SELECTION", "HOMOZYGOUS", "REPRODUCED", "FOR", "THIS", "THAT",
    "WHICH", "THEIR", "THESE", "THOSE", "ALSO", "THAN", "THEN",
    "ANOTHER", "ANCE", "OTHER", "OTHERS", "EXAMPLE", "FIGURE",
    "TABLE", "CLAIM", "CLAIMS", "SAID", "SUCH", "EACH", "BOTH",
}
# Pioneer / Bayer / Syngenta / public-prefix codes, plus OCR I-for-1 PH*
_CODEISH = re.compile(
    r"(?i)\b("
    r"PH[A-Z0-9I]{3,10}"
    r"|CV[A-Z0-9]{4,12}"
    r"|1P[A-Z0-9]{3,10}"
    r"|NP[A-Z0-9]{3,12}"
    r"|LH[A-Z0-9]{2,10}"
    r"|(?:DK|NK|ZM|GH|KW|KI|LR|TP|SG)[A-Z0-9]{2,12}"
    r"|AN\d[A-Z0-9]{1,10}"
    r"|[1-9][A-Z]{2,5}[A-Z0-9]{2,10}"
    r")\b"
)


def html_text(html: str) -> str:
    blob = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", html)
    blob = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", blob)
    blob = re.sub(r"<[^>]+>", " ", blob)
    return re.sub(r"\s+", " ", blob)


def parse_title(title: str):
    t = re.sub(r"\s+", " ", title or "").strip()
    if _SKIP_TITLE.search(t):
        return None, None
    hybrid = bool(re.search(r"(?i)\bhybrid\b", t))
    regs = _TITLE_HYBRID if hybrid else _TITLE_INBRED
    for rx in regs:
        m = rx.search(t)
        if m:
            return ("hybrid" if hybrid else "inbred"), m.group(1).strip(" .")
    return None, None


def _flatten_ocr(text: str) -> str:
    """Join hyphenated line-breaks and collapse whitespace so regexes see one line."""
    blob = re.sub(r"-\s*\n\s*", "", text or "")
    blob = re.sub(r"\s+", " ", blob).strip()
    # Tesseract often splits Pioneer codes: "PH1 K8A" / "PH17 KB"
    # and reads the leading 1 as ], |, I, or l: "PH] DAM" → PH1DAM
    blob = re.sub(r"\bPH[\|\]I!l]\s*", "PH1", blob, flags=re.I)
    blob = re.sub(
        r"\b(PH|CV|NP|LH|1P)\s*(\d{1,3})\s+([A-Z0-9]{1,8})\b",
        r"\1\2\3",
        blob,
        flags=re.I,
    )
    return blob


def _ok_pair(a: str, b: str):
    if not a or not b:
        return None
    a, b = a.strip(" .,:;"), b.strip(" .,:;")
    if a.upper() == b.upper() or len(a) < 3 or len(b) < 3:
        return None
    if a.upper() in _GENERIC_TOK or b.upper() in _GENERIC_TOK:
        return None
    return a, b


def extract_parents(text: str, exclude=None):
    if not text:
        return None
    ban = {e.upper() for e in (exclude or []) if e}
    flat = _flatten_ocr(text)
    for rx in _PARENT_PATS:
        m = rx.search(flat)
        if not m:
            continue
        pair = _ok_pair(m.group(1), m.group(2))
        if pair and pair[0].upper() not in ban and pair[1].upper() not in ban:
            return pair
    # Window fallback ONLY on Pioneer breeding-history cue. Broader
    # "derived from" / "produced by crossing" hits hybrid recipes.
    for m in re.finditer(r"(?i)a cross was made", flat):
        window = flat[m.start() : m.start() + 280]
        names = []
        for tok in _CODEISH.findall(window):
            u = tok.upper()
            if u in _GENERIC_TOK or u in ban or u in {n.upper() for n in names}:
                continue
            names.append(tok)
            if len(names) == 2:
                pair = _ok_pair(names[0], names[1])
                if pair:
                    return pair
                break
    return None


def extract_assignee(text: str):
    m = re.search(
        r"(?i)Assignee:\s*([A-Z][A-Za-z0-9 ,./&-]{3,80}?)(?:\s{2,}|Inventor|Appl)",
        text,
    )
    return canonicalize_org(m.group(1)) if m else None


def list_fpo(session: requests.Session, query: str, pages: int, rng: str):
    seen = []
    have = set()
    for p in range(1, pages + 1):
        url = FPO_SEARCH.format(page=p, query=quote(query), rng=rng)
        try:
            r = session.get(url, timeout=45)
        except requests.RequestException as exc:
            print("  list FAIL", query, p, exc, flush=True)
            break
        if r.status_code != 200:
            print("  list HTTP", r.status_code, query, p, flush=True)
            break
        rows = re.findall(r'href="/(\d+)\.html"[^>]*>\s*([^<]{8,180})', r.text)
        fresh = 0
        for num, title in rows:
            if num in have:
                continue
            have.add(num)
            seen.append((num, re.sub(r"\s+", " ", title).strip()))
            fresh += 1
        print("  [{} p{}] +{} (total {})".format(query, p, fresh, len(seen)), flush=True)
        if fresh == 0:
            break
        time.sleep(0.35 + random.random() * 0.15)
    return seen


def fetch_html(session: requests.Session, number: str) -> Path | None:
    PATENT_CACHE.mkdir(parents=True, exist_ok=True)
    dest = PATENT_CACHE / "{}.html".format(number)
    if dest.exists() and dest.stat().st_size > 4000:
        return dest
    urls = (
        FPO_HTML.format(number),
        "https://patents.google.com/patent/US{}/en".format(number),
        "https://patents.google.com/patent/US{}B2/en".format(number),
        "https://patents.google.com/patent/US{}B1/en".format(number),
    )
    for url in urls:
        try:
            r = session.get(url, timeout=45)
        except requests.RequestException:
            continue
        if r.status_code == 200 and len(r.content) > 4000 and b"<html" in r.content[:500].lower():
            dest.write_bytes(r.content)
            return dest
    # Official USPTO PDF as last resort (image-only grants still store the file).
    try:
        r = session.get(
            "https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/{}".format(number),
            timeout=60,
        )
    except requests.RequestException:
        r = None
    if r is not None and r.status_code == 200 and r.content[:5] == b"%PDF-":
        pdf = PATENT_CACHE.parent / "patent_pdfs" / "{}.pdf".format(number)
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(r.content)
        try:
            from cornpedia.traits import _pdf_to_text
            text = _pdf_to_text(pdf)
        except Exception:
            text = ""
        if text and len(text) > 200:
            dest.write_text("<html><body><pre>{}</pre></body></html>".format(text), encoding="utf-8")
            return dest
    return dest if dest.exists() else None


def load_catalog(conn) -> Catalog:
    cat = Catalog(conn)
    for r in conn.execute("SELECT id, canonical_name FROM inbreds"):
        if r["canonical_name"]:
            cat.key_to_id[r["canonical_name"]] = int(r["id"])
    for r in conn.execute("SELECT inbred_id, alias_key FROM aliases"):
        cat.key_to_id.setdefault(r["alias_key"], int(r["inbred_id"]))
    return cat


def source_id(conn) -> int:
    row = conn.execute("SELECT id FROM sources WHERE code='uspto_recent'").fetchone()
    if row:
        return int(row["id"])
    conn.execute(
        "INSERT INTO sources (code, name) VALUES "
        "('uspto_recent', 'USPTO recent field-corn patents (FPO last-5-years harvest)')"
    )
    return int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])


def attach_pedigree(cat: Catalog, iid: int, pedigree: str, src: int) -> None:
    parsed = parse_pedigree(pedigree)
    cat.conn.execute(
        "UPDATE inbreds SET pedigree_raw=?, pedigree_parse_ok=? WHERE id=?",
        (pedigree, 1 if parsed.ok else 0, iid),
    )
    # drop prior edges we added for this child so re-runs stay clean
    cat.conn.execute("DELETE FROM pedigree_edges WHERE child_id=? AND source_id=?", (iid, src))
    fem_id = male_id = None
    for pref in parsed.parents:
        pid = cat.ensure(pref.name, is_stub=1, source_id=src)
        if pref.role == "female":
            fem_id = pid
        elif pref.role == "male":
            male_id = pid
        cat.conn.execute(
            """
            INSERT INTO pedigree_edges (
                child_id, parent_id, parent_name, role, contribution, generation,
                source_id, raw_token
            ) VALUES (?,?,?,?,?,?,?,?)
            """,
            (iid, pid, pref.name, pref.role, pref.contribution, 1, src, pref.raw_token),
        )
    if fem_id or male_id:
        cat.conn.execute(
            "UPDATE inbreds SET female_parent_id=?, male_parent_id=? WHERE id=?",
            (fem_id, male_id, iid),
        )


def upsert_inbred_patent(cat: Catalog, src: int, number: str, name: str, html: str, origin: str):
    text = html_text(html)
    parents = extract_parents(text)
    pedigree = "{} / {}".format(parents[0], parents[1]) if parents else None
    assignee = extract_assignee(text) or origin
    iid = cat.ensure(
        name, origin=assignee, pedigree=pedigree, is_stub=0,
        notes="Added from US{} (recent patent harvest).".format(number),
        source_id=src,
    )
    if not iid:
        return False, pedigree
    exists = cat.conn.execute(
        "SELECT id FROM protection WHERE inbred_id=? AND kind='patent' AND number=?",
        (iid, number),
    ).fetchone()
    if not exists:
        cat.conn.execute(
            """
            INSERT INTO protection (inbred_id, kind, number, assignee, source_id, is_active)
            VALUES (?,?,?,?,?,1)
            """,
            (iid, "patent", number, assignee, src),
        )
    if pedigree:
        attach_pedigree(cat, iid, pedigree, src)
    return True, pedigree


def upsert_hybrid_patent(cat: Catalog, src: int, number: str, name: str, html: str, origin: str):
    text = html_text(html)
    parents = extract_parents(text)
    fem = parents[0] if parents else None
    male = parents[1] if parents else None
    fem_id = cat.ensure(fem, is_stub=1, source_id=src) if fem else None
    male_id = cat.ensure(male, is_stub=1, source_id=src) if male else None
    key = name_key(name)
    row = cat.conn.execute("SELECT id FROM hybrids WHERE name_key=?", (key,)).fetchone()
    if row:
        hid = int(row["id"])
        if fem_id or male_id:
            cat.conn.execute(
                "UPDATE hybrids SET female_id=COALESCE(female_id,?), male_id=COALESCE(male_id,?), "
                "female_name=COALESCE(female_name,?), male_name=COALESCE(male_name,?), "
                "patent_no=COALESCE(patent_no,?) WHERE id=?",
                (fem_id, male_id, fem, male, number, hid),
            )
    else:
        slug = slugify(name) or (key or "hybrid")
        base, n = slug, 2
        while cat.conn.execute("SELECT 1 FROM hybrids WHERE slug=?", (slug,)).fetchone():
            slug = "{}-{}".format(base, n)
            n += 1
        cur = cat.conn.execute(
            """
            INSERT INTO hybrids (
                name, slug, name_key, pedigree_raw, female_id, male_id,
                female_name, male_name, assignee, patent_no, source_kind
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                display_name(name) or name, slug, key,
                "{} / {}".format(fem, male) if parents else None,
                fem_id, male_id, fem, male,
                extract_assignee(text) or origin, number, "uspto_recent",
            ),
        )
        hid = int(cur.lastrowid)
    exists = cat.conn.execute(
        "SELECT id FROM protection WHERE hybrid_id=? AND kind='patent' AND number=?",
        (hid, number),
    ).fetchone()
    if not exists:
        cat.conn.execute(
            """
            INSERT INTO protection (hybrid_id, kind, number, assignee, source_id, is_active)
            VALUES (?,?,?,?,?,1)
            """,
            (hid, "patent", number, extract_assignee(text) or origin, src),
        )
    # parent hybrid_links so commercial / patented hybrid counts see the new crosses
    for iid, other, other_id in (
        (fem_id, male, male_id),
        (male_id, fem, fem_id),
    ):
        if not iid:
            continue
        exists_l = cat.conn.execute(
            "SELECT 1 FROM hybrid_links WHERE inbred_id=? AND hybrid_name=?",
            (iid, display_name(name) or name),
        ).fetchone()
        if not exists_l:
            cat.conn.execute(
                """
                INSERT INTO hybrid_links (
                    inbred_id, hybrid_id, hybrid_name, other_parent_id, other_parent_name, source_id
                ) VALUES (?,?,?,?,?,?)
                """,
                (iid, hid, display_name(name) or name, other_id, other, src),
            )
    return True, "{} / {}".format(fem, male) if parents else None


def known_patents(conn) -> set:
    nums = set()
    for (n,) in conn.execute("SELECT number FROM protection WHERE kind='patent' AND number IS NOT NULL"):
        d = re.sub(r"\D", "", str(n))
        if d:
            nums.add(d)
    return nums


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--pages", type=int, default=15, help="FPO pages per query (50 hits/page)")
    p.add_argument("--range", dest="rng", default="last5", help="FPO date_range: last5 / last20")
    p.add_argument("--sleep", type=float, default=0.28)
    p.add_argument("--list-only", action="store_true")
    p.add_argument("--resume-listing", action="store_true",
                   help="Reuse data/processed/recent_patent_listing.json")
    args = p.parse_args()

    conn = connect()
    ensure_columns(conn)
    cat = load_catalog(conn)
    src = source_id(conn)
    have = known_patents(conn)
    sess = requests.Session()
    sess.headers.update({"User-Agent": UA, "Accept": "text/html"})

    listing_path = ROOT / "data" / "processed" / "recent_patent_listing.json"
    listing_path.parent.mkdir(parents=True, exist_ok=True)
    listings = []
    if args.resume_listing and listing_path.exists():
        import json
        raw = json.loads(listing_path.read_text())
        listings = [(r["number"], r["title"], r["kind"]) for r in raw]
        print("resumed listing", len(listings), "from", listing_path, flush=True)
    else:
        print("listing inbred queries", flush=True)
        for q in INBRED_QUERIES:
            for num, title in list_fpo(sess, q, args.pages, args.rng):
                listings.append((num, title, "inbred"))
            time.sleep(2.0)
        print("listing hybrid queries", flush=True)
        for q in HYBRID_QUERIES:
            for num, title in list_fpo(sess, q, args.pages, args.rng):
                listings.append((num, title, "hybrid"))
            time.sleep(2.0)
        import json
        listing_path.write_text(json.dumps(
            [{"number": n, "title": t, "kind": k} for n, t, k in listings], indent=1
        ))
        print("wrote listing", listing_path, "n", len(listings), flush=True)

    # de-dupe by number, prefer explicit hybrid tag
    by_num = {}
    for num, title, kind in listings:
        parsed_kind, name = parse_title(title)
        if not name:
            continue
        kind = parsed_kind or kind
        by_num[num] = (title, kind, name)

    print("unique titled patents", len(by_num), "already in DB",
          sum(1 for n in by_num if n in have), flush=True)
    todo = [(n, t, k, name) for n, (t, k, name) in sorted(by_num.items()) if n not in have]
    print("new to fetch", len(todo), flush=True)
    if args.list_only:
        for n, t, k, name in todo[:30]:
            print(" ", k, n, name, "|", t)
        return

    added_i = added_h = ped_i = ped_h = fail = 0
    for i, (num, title, kind, name) in enumerate(todo, 1):
        path = fetch_html(sess, num)
        if not path:
            fail += 1
            print("[{}/{}] {} {} {} FAIL".format(i, len(todo), kind, num, name), flush=True)
            time.sleep(args.sleep)
            continue
        html = path.read_text(errors="replace")
        origin = "Pioneer" if kind == "inbred" and name.upper().startswith(("PH", "1P")) else None
        if name.upper().startswith("CV") or name.upper().startswith("CH"):
            origin = "Monsanto / Bayer"
        if re.match(r"(?i)(NP|NP[A-Z]|KW|KI|LR|TP|NP)", name):
            origin = origin or "Syngenta"
        try:
            if kind == "hybrid":
                ok, ped = upsert_hybrid_patent(cat, src, num, name, html, origin or "Unknown")
                added_h += 1 if ok else 0
                ped_h += 1 if ped else 0
            else:
                ok, ped = upsert_inbred_patent(cat, src, num, name, html, origin or "Unknown")
                added_i += 1 if ok else 0
                ped_i += 1 if ped else 0
            print(
                "[{}/{}] {} {} {} {} {}".format(
                    i, len(todo), kind, num, name, "ok",
                    ("ped="+ped) if ped else "no-pedigree",
                ),
                flush=True,
            )
        except Exception as exc:
            fail += 1
            print("[{}/{}] {} {} {} ERR {}".format(i, len(todo), kind, num, name, exc), flush=True)
        if i % 20 == 0:
            conn.commit()
        time.sleep(args.sleep + random.random() * 0.12)

    conn.commit()
    print(
        "inserted inbreds={} ({} with pedigree) hybrids={} ({} with parents) fail={}".format(
            added_i, ped_i, added_h, ped_h, fail
        ),
        flush=True,
    )
    print("recomputing progeny / hybrid counts…", flush=True)
    compute_status_and_metrics(conn)
    conn.commit()
    row = conn.execute(
        """
        SELECT
          (SELECT COUNT(*) FROM inbreds WHERE is_stub=0) AS real_inbreds,
          (SELECT COUNT(*) FROM hybrids) AS hybrids,
          (SELECT n_patented_progeny FROM inbreds WHERE display_name='CV093813') AS cv_prog,
          (SELECT n_commercial_hybrids FROM inbreds WHERE display_name='CV093813') AS cv_hy,
          (SELECT n_patented_progeny FROM inbreds WHERE display_name='PH1V5T') AS ph_prog,
          (SELECT n_commercial_hybrids FROM inbreds WHERE display_name='PH1V5T') AS ph_hy
        """
    ).fetchone()
    print("after: real_inbreds={} hybrids={}".format(row[0], row[1]))
    print("CV093813 progeny={} hybrids={}".format(row[2], row[3]))
    print("PH1V5T progeny={} hybrids={}".format(row[4], row[5]))


if __name__ == "__main__":
    main()
