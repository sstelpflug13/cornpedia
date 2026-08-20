#!/usr/bin/env python3
"""Fetch USDA-AMS PVP Exhibit C PDFs for every patented inbred and ingest traits.

Covers the whole patented set (no top-N cutoff). Cached PDFs are re-parsed so
extractor improvements land without re-downloading. New files are ingested
every ``--commit-every`` downloads.

Exhibit C is the objective description (plant/ear height, kernel rows, cob
diameter, unique morphology). Unique traits stay on their own codes.
"""

from __future__ import annotations

import argparse
import random
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import PVP_EXHIBIT_CACHE  # noqa: E402
from cornpedia.db import connect  # noqa: E402
from cornpedia.traits import extract_traits_from_pdf  # noqa: E402

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
AMS = "https://apps.ams.usda.gov/CMS/AdobeImages/{}.pdf"


def digits(value) -> str:
    return re.sub(r"\D", "", str(value or ""))


def pvp_stems(number: str) -> list:
    raw = digits(number)
    if not raw:
        return []
    stems = [raw]
    if len(raw) < 9:
        stems.append(raw.zfill(9))
    return list(dict.fromkeys(stems))


def patented_pvp_inbreds(conn) -> dict:
    """PVP stem -> [(inbred_id, display_name, source_ref), ...] ordered by gap then impact."""
    rows = conn.execute(
        """
        SELECT p.number, p.application_no, i.id AS inbred_id, i.display_name,
               (IFNULL(i.n_patented_progeny,0) + IFNULL(i.n_commercial_hybrids,0)) AS impact,
               CASE WHEN EXISTS (
                   SELECT 1 FROM traits t
                   WHERE t.inbred_id = i.id AND t.trait_code != 'relative_maturity'
               ) THEN 1 ELSE 0 END AS has_agro
        FROM protection p
        JOIN inbreds i ON i.id = p.inbred_id
        WHERE p.kind = 'pvp'
          AND i.is_stub = 0
          AND i.id IN (SELECT inbred_id FROM protection WHERE kind = 'patent')
        ORDER BY has_agro ASC, impact DESC, i.display_name
        """
    ).fetchall()
    by = defaultdict(list)
    order = []
    seen_pair = set()
    for r in rows:
        refs = []
        for cand in (r["number"], r["application_no"]):
            for stem in pvp_stems(cand):
                if stem not in refs:
                    refs.append(stem)
        if not refs:
            continue
        # Prefer the 9-digit AMS image name as the cache key.
        key = next((s for s in refs if len(s) >= 9), refs[0])
        pair = (key, int(r["inbred_id"]))
        if pair in seen_pair:
            continue
        seen_pair.add(pair)
        if key not in by:
            order.append(key)
        by[key].append((int(r["inbred_id"]), r["display_name"], "PVP{}".format(key)))
    return {k: by[k] for k in order}


def fetch_one(session: requests.Session, stem: str, dest: Path) -> bool:
    tried = pvp_stems(stem)
    if stem not in tried:
        tried.insert(0, stem)
    for name in tried:
        url = AMS.format(name)
        try:
            r = session.get(url, timeout=45)
        except requests.RequestException:
            continue
        if r.status_code == 200 and r.content[:5] == b"%PDF-" and len(r.content) > 8000:
            dest.write_bytes(r.content)
            return True
    return False


def source_id(conn) -> int:
    row = conn.execute("SELECT id FROM sources WHERE code='ams_pvp_exhibit'").fetchone()
    if row:
        return int(row["id"])
    conn.execute(
        "INSERT INTO sources (code, name) VALUES "
        "('ams_pvp_exhibit', 'USDA-AMS PVP Exhibit C (objective description)')"
    )
    return int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])


def upsert_traits(conn, inbred_id: int, ref: str, traits, src: int) -> int:
    n = 0
    for t in traits:
        exists = conn.execute(
            """
            SELECT 1 FROM traits
            WHERE inbred_id=? AND trait_code=? AND source_ref=?
              AND ROUND(IFNULL(value_num,0), 3)=ROUND(?, 3)
            """,
            (inbred_id, t["trait_code"], ref, float(t["value_num"])),
        ).fetchone()
        if exists:
            continue
        conn.execute(
            """
            INSERT INTO traits (
                inbred_id, trait_code, trait_name, value_num, value_text,
                unit, category, excerpt, confidence, source_kind, source_ref, source_id
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                inbred_id, t["trait_code"], t["trait_name"], t["value_num"],
                t["value_text"], t["unit"], t["category"], t.get("excerpt"),
                t.get("confidence"), "pvp", ref, src,
            ),
        )
        n += 1
    return n


def already_ingested(conn, recs) -> bool:
    for iid, _name, ref in recs:
        row = conn.execute(
            "SELECT 1 FROM traits WHERE inbred_id=? AND source_ref=? LIMIT 1",
            (iid, ref),
        ).fetchone()
        if not row:
            return False
    return True


def ingest_files(conn, by_stem: dict, paths) -> int:
    src = source_id(conn)
    n = 0
    for i, path in enumerate(paths, 1):
        recs = by_stem.get(path.stem) or []
        if not recs:
            # padded / unpadded stem mismatch
            raw = digits(path.stem)
            recs = by_stem.get(raw) or by_stem.get(raw.zfill(9)) or []
        if not recs:
            continue
        if already_ingested(conn, recs):
            continue
        traits = extract_traits_from_pdf(path, recs[0][1])
        if not traits:
            continue
        for iid, _name, ref in recs:
            n += upsert_traits(conn, iid, ref, traits, src)
        if i % 25 == 0:
            conn.commit()
            print("  parsed {}/{} +{} rows".format(i, len(paths), n), flush=True)
    conn.commit()
    return n


def coverage(conn) -> tuple:
    patented = conn.execute(
        """
        SELECT COUNT(DISTINCT i.id) FROM inbreds i
        JOIN protection p ON p.inbred_id=i.id AND p.kind='patent'
        WHERE i.is_stub=0
        """
    ).fetchone()[0]
    with_ag = conn.execute(
        """
        SELECT COUNT(DISTINCT inbred_id) FROM traits
        WHERE inbred_id IN (SELECT inbred_id FROM protection WHERE kind='patent')
          AND trait_code != 'relative_maturity'
        """
    ).fetchone()[0]
    pvp_rows = conn.execute(
        "SELECT COUNT(*) FROM traits WHERE source_kind='pvp'"
    ).fetchone()[0]
    return patented, with_ag, pvp_rows


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--limit", type=int, default=0,
        help="Max NEW Exhibit C PDFs to fetch (0 = entire remaining set)",
    )
    p.add_argument("--sleep", type=float, default=0.35)
    p.add_argument("--commit-every", type=int, default=15)
    p.add_argument("--fetch-only", action="store_true")
    p.add_argument("--ingest-only", action="store_true")
    args = p.parse_args()
    PVP_EXHIBIT_CACHE.mkdir(parents=True, exist_ok=True)
    conn = connect()
    by_stem = patented_pvp_inbreds(conn)
    stems = list(by_stem.keys())
    cached = list(PVP_EXHIBIT_CACHE.glob("*.pdf"))
    print(
        "patented inbreds with PVP", len(stems),
        "exhibit-c cache", len(cached),
        flush=True,
    )

    if not args.ingest_only:
        have = {p.stem for p in cached}
        have |= {digits(s).zfill(9) for s in have} | {digits(s).lstrip("0") or "0" for s in have}
        todo = [s for s in stems if s not in have and s.zfill(9) not in have]
        if args.limit:
            todo = todo[: args.limit]
        print("fetch remaining", len(todo), flush=True)
        sess = requests.Session()
        sess.headers.update({"User-Agent": UA, "Accept": "application/pdf,*/*;q=0.8"})
        ok = fail = 0
        batch = []
        for i, stem in enumerate(todo, 1):
            dest = PVP_EXHIBIT_CACHE / "{}.pdf".format(stem.zfill(9) if len(stem) < 9 else stem)
            name = by_stem[stem][0][1]
            if dest.exists() or fetch_one(sess, stem, dest):
                ok += 1
                batch.append(dest)
                print("[{}/{}] {} {} ok".format(i, len(todo), dest.stem, name), flush=True)
            else:
                fail += 1
                print("[{}/{}] {} {} FAIL".format(i, len(todo), stem, name), flush=True)
            if batch and len(batch) >= args.commit_every and not args.fetch_only:
                added = ingest_files(conn, by_stem, batch)
                print("  ingest +{} rows".format(added), flush=True)
                batch = []
            time.sleep(args.sleep + random.random() * 0.15)
        print("fetched ok", ok, "fail", fail, flush=True)
        if batch and not args.fetch_only:
            added = ingest_files(conn, by_stem, batch)
            print("  ingest +{} rows".format(added), flush=True)

    if args.fetch_only:
        return
    added = ingest_files(conn, by_stem, sorted(PVP_EXHIBIT_CACHE.glob("*.pdf")))
    print("full-cache ingest +{} rows".format(added), flush=True)
    pat, with_ag, pvp_rows = coverage(conn)
    print(
        "coverage patented_inbreds={} with_agronomic_traits={} ({:.0%}) pvp_rows={}".format(
            pat, with_ag, (with_ag / pat) if pat else 0, pvp_rows
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
