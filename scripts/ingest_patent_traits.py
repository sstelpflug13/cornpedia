#!/usr/bin/env python3
"""Fetch EVERY inbred utility patent and load unified trait columns.

Default is the full patented-inbred set (no top-N cutoff). Cached HTML is
re-parsed with the table-aware extractor. New files are ingested every
``--commit-every`` downloads so coverage grows during a long run.
"""

from __future__ import annotations

import argparse
import random
import re
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import PATENT_CACHE, PATENT_PDF_CACHE  # noqa: E402
from cornpedia.db import connect  # noqa: E402
from cornpedia.traits import extract_traits_from_html, extract_traits_from_pdf  # noqa: E402

UA = (
    "Cornpedia/0.1 (open-source maize pedigree project; "
    "research use of published USPTO patents)"
)
FPO = "https://www.freepatentsonline.com/{}.html"
GP = "https://patents.google.com/patent/US{}/en"
USPTO_PDF = "https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/{}"


def digits(value) -> str:
    return re.sub(r"\D", "", str(value or ""))


def patent_inbreds(conn) -> dict:
    """patent digits -> [(inbred_id, display_name), ...] (one patent can name several lines)."""
    rows = conn.execute(
        """
        SELECT p.number, i.id AS inbred_id, i.display_name,
               (IFNULL(i.n_patented_progeny,0) + IFNULL(i.n_commercial_hybrids,0)) AS impact
        FROM protection p
        JOIN inbreds i ON i.id = p.inbred_id
        WHERE p.kind='patent' AND p.number IS NOT NULL AND i.is_stub=0
        ORDER BY impact DESC, i.display_name
        """
    ).fetchall()
    by = defaultdict(list)
    seen_pair = set()
    order = []
    for r in rows:
        num = digits(r["number"])
        if not num:
            continue
        key = (num, int(r["inbred_id"]))
        if key in seen_pair:
            continue
        seen_pair.add(key)
        if num not in by:
            order.append(num)
        by[num].append((int(r["inbred_id"]), r["display_name"]))
    return {n: by[n] for n in order}


def fetch_one(session: requests.Session, number: str, dest: Path):
    """Return the cached Path on success (HTML or USPTO PDF), else None."""
    for url in (FPO.format(number), GP.format(number)):
        try:
            r = session.get(url, timeout=45)
        except requests.RequestException:
            continue
        if r.status_code == 200 and len(r.content) > 4000:
            dest.write_bytes(r.content)
            return dest
    # Very new grants (often <2 weeks old) are on USPTO image-ppubs before FPO/Google.
    PATENT_PDF_CACHE.mkdir(parents=True, exist_ok=True)
    pdf_dest = PATENT_PDF_CACHE / "{}.pdf".format(number)
    try:
        r = session.get(
            USPTO_PDF.format(number),
            timeout=60,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/126.0.0.0 Safari/537.36"
                ),
                "Accept": "application/pdf,*/*;q=0.8",
            },
        )
    except requests.RequestException:
        return None
    if r.status_code == 200 and r.content[:5] == b"%PDF-" and len(r.content) > 8000:
        pdf_dest.write_bytes(r.content)
        return pdf_dest
    return None


def upsert_traits(conn, inbred_id: int, number: str, traits, source_id: int) -> int:
    n = 0
    ref = "US{}".format(number)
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
                t.get("confidence"), "utility_patent", ref, source_id,
            ),
        )
        n += 1
    return n


def source_id(conn) -> int:
    row = conn.execute("SELECT id FROM sources WHERE code='uspto_fpo'").fetchone()
    if row:
        return int(row["id"])
    conn.execute(
        "INSERT INTO sources (code, name) VALUES ('uspto_fpo', 'USPTO via FreePatentsOnline')"
    )
    return int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])


def ingest_files(conn, by_number: dict, paths) -> int:
    src = source_id(conn)
    n = 0
    for path in paths:
        num = digits(path.stem)
        recs = by_number.get(num) or []
        if not recs:
            continue
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            traits = extract_traits_from_pdf(path, recs[0][1])
        else:
            html = path.read_text(errors="replace")
            traits = extract_traits_from_html(html, recs[0][1])
        if not traits:
            continue
        for iid, _name in recs:
            n += upsert_traits(conn, iid, num, traits, src)
    for attempt in range(6):
        try:
            conn.commit()
            break
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() or attempt == 5:
                raise
            time.sleep(2 * (attempt + 1))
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
    rows = conn.execute(
        "SELECT COUNT(*) FROM traits WHERE trait_code != 'relative_maturity'"
    ).fetchone()[0]
    return patented, with_ag, rows


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--limit", type=int, default=0,
        help="Max NEW patents to fetch (0 = entire remaining set)",
    )
    p.add_argument("--sleep", type=float, default=0.22)
    p.add_argument("--commit-every", type=int, default=25)
    p.add_argument("--fetch-only", action="store_true")
    p.add_argument("--ingest-only", action="store_true")
    args = p.parse_args()
    PATENT_CACHE.mkdir(parents=True, exist_ok=True)
    PATENT_PDF_CACHE.mkdir(parents=True, exist_ok=True)
    conn = connect()
    by_number = patent_inbreds(conn)
    numbers = list(by_number.keys())
    print(
        "patented inbred patents", len(numbers),
        "cache", len(list(PATENT_CACHE.glob('*.html'))),
        "pdf", len(list(PATENT_PDF_CACHE.glob('*.pdf'))),
        flush=True,
    )

    if not args.ingest_only:
        todo = [
            n for n in numbers
            if not (PATENT_CACHE / "{}.html".format(n)).exists()
            and not (PATENT_PDF_CACHE / "{}.pdf".format(n)).exists()
        ]
        if args.limit:
            todo = todo[: args.limit]
        print("fetch remaining", len(todo), flush=True)
        sess = requests.Session()
        sess.headers.update({"User-Agent": UA, "Accept": "text/html"})
        ok = fail = 0
        batch = []
        for i, num in enumerate(todo, 1):
            dest = PATENT_CACHE / "{}.html".format(num)
            name = by_number[num][0][1]
            got = fetch_one(sess, num, dest)
            if got:
                ok += 1
                batch.append(got)
                print("[{}/{}] {} {} ok".format(i, len(todo), num, name), flush=True)
            else:
                fail += 1
                print("[{}/{}] {} {} FAIL".format(i, len(todo), num, name), flush=True)
            if batch and len(batch) >= args.commit_every and not args.fetch_only:
                added = ingest_files(conn, by_number, batch)
                print("  ingest +{} rows".format(added), flush=True)
                batch = []
            time.sleep(args.sleep + random.random() * 0.10)
        print("fetched ok", ok, "fail", fail, flush=True)
        if batch and not args.fetch_only:
            added = ingest_files(conn, by_number, batch)
            print("  ingest +{} rows".format(added), flush=True)

    if args.fetch_only:
        return
    # Full pass over the cache so older files pick up extractor improvements.
    cached = list(sorted(PATENT_CACHE.glob("*.html"))) + list(sorted(PATENT_PDF_CACHE.glob("*.pdf")))
    added = ingest_files(conn, by_number, cached)
    print("full-cache ingest +{} rows".format(added), flush=True)
    pat, with_ag, rows = coverage(conn)
    print(
        "coverage patented_inbreds={} with_agronomic_traits={} ({:.0%}) non_rm_rows={}".format(
            pat, with_ag, (with_ag / pat) if pat else 0, rows
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
