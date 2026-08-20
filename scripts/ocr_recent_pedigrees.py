#!/usr/bin/env python3
"""Attach pedigrees to recent grants via USPTO PDF + Tesseract OCR.

Used when FPO / Google Patents HTML is rate-limited. Downloads the official
USPTO grant PDF, OCRs left/right columns of the early pages (Monsanto origin)
and late pages (Pioneer breeding history), then writes pedigree edges.
OCR text is cached under data/processed/ocr_cache/ so reruns are cheap.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cornpedia.config import PATENT_PDF_CACHE  # noqa: E402
from cornpedia.db import connect, ensure_columns  # noqa: E402
from cornpedia.ingest.build import Catalog, compute_status_and_metrics  # noqa: E402
from cornpedia.names import name_key  # noqa: E402
from scripts.ingest_recent_patents import (  # noqa: E402
    attach_pedigree,
    extract_parents,
    load_catalog,
    source_id,
)

TESS = "/opt/homebrew/bin/tesseract"
USPTO_PDF = "https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/{}"
OCR_CACHE = ROOT / "data" / "processed" / "ocr_cache"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def download_pdf(session: requests.Session, number: str) -> Path | None:
    PATENT_PDF_CACHE.mkdir(parents=True, exist_ok=True)
    dest = PATENT_PDF_CACHE / "{}.pdf".format(number)
    if dest.exists() and dest.stat().st_size > 8000:
        return dest
    try:
        r = session.get(USPTO_PDF.format(number), timeout=90)
    except requests.RequestException:
        return None
    if r.status_code == 200 and r.content[:5] == b"%PDF-":
        dest.write_bytes(r.content)
        return dest
    return None


def ocr_one(img: Path, psm: int = 4) -> str:
    r = subprocess.run(
        [TESS, str(img), "stdout", "--psm", str(psm)],
        capture_output=True, text=True, timeout=90,
    )
    return r.stdout or ""


def cache_path(number: str, page: int, crop: str, scale: float) -> Path:
    return OCR_CACHE / number / "p{:02d}_{}_s{:.1f}.txt".format(page, crop, scale)


def ocr_crop(pdf_path: Path, page_i: int, crop: str, scale: float) -> str:
    """OCR one page crop. `crop` is full / left / right. Pages are 0-indexed."""
    dest = cache_path(pdf_path.stem, page_i + 1, crop, scale)
    if dest.exists() and dest.stat().st_size > 20:
        return dest.read_text(encoding="utf-8", errors="replace")
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf_path))
    n = len(doc)
    if page_i < 0 or page_i >= n:
        return ""
    pil = doc[page_i].render(scale=scale).to_pil()
    w, h = pil.size
    if crop == "right":
        pil = pil.crop((int(w * 0.46), 0, w, h))
    elif crop == "left":
        pil = pil.crop((0, 0, int(w * 0.54), h))
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        img = Path(td) / "p.png"
        pil.save(img)
        text = ocr_one(img, 4)
    dest.write_text(text, encoding="utf-8")
    return text


def crop_plan(name: str, n_pages: int):
    """Yield (page_index, crop, scale) in house-specific priority order."""
    upper = (name or "").upper()
    pioneer = upper.startswith(("PH", "1P"))
    monsanto = upper.startswith(("CV", "CH"))
    late = list(range(max(0, n_pages - 5), n_pages))
    early = list(range(min(5, n_pages)))
    mid = [n_pages // 2] if n_pages > 12 else []
    if pioneer:
        pages = late + early + mid
    elif monsanto:
        pages = early + late + mid
    else:
        pages = early + late + mid
    seen = set()
    # Right column first — Pioneer breeding history lives there.
    for scale in (2.4,):
        for crop in ("right", "left"):
            for i in pages:
                key = (i, crop, scale)
                if key in seen:
                    continue
                seen.add(key)
                yield i, crop, scale


def house_ok(child: str, a: str, b: str) -> bool:
    """Reject mixed-house pairs (usually hybrid partners, not origin)."""
    def tag(n: str) -> str:
        u = (n or "").upper()
        if u.startswith("PH") or u.startswith("1P"):
            return "pioneer"
        if u.startswith("CV") or u.startswith("CH"):
            return "monsanto"
        if u.startswith(("NP", "GH", "KW", "KI", "LR", "TP")):
            return "syngenta"
        return "other"

    ca, ta, tb = tag(child), tag(a), tag(b)
    if ca == "other":
        return ta == tb
    return ta == ca and tb == ca


def normalize_parent(raw: str, known: dict) -> str:
    name = raw.strip().upper().replace(" ", "")
    # OCR often reads the Pioneer '1' as 'I' (PHIDF8 → PH1DF8).
    name = re.sub(r"^PHI", "PH1", name)
    name = name.replace("PH1I", "PH1")
    if name_key(name) in known:
        return known[name_key(name)]
    key = name_key(name) or name
    if key in known:
        return known[key]
    best = None
    best_mm = 99
    for k, disp in known.items():
        if abs(len(k) - len(key)) > 2:
            continue
        if k[:3] != key[:3] and k[:4] != key[:4]:
            continue
        mismatch = sum(1 for a, b in zip(k, key) if a != b) + abs(len(k) - len(key))
        if mismatch < best_mm and mismatch <= 2:
            best, best_mm = disp, mismatch
    return best or name


def rebuild_todo(conn) -> list:
    rows = conn.execute(
        """
        SELECT i.display_name AS name, p.number
        FROM inbreds i
        JOIN protection p ON p.inbred_id = i.id AND p.kind = 'patent'
        WHERE p.source_id = (SELECT id FROM sources WHERE code = 'uspto_recent')
          AND (i.pedigree_raw IS NULL OR i.pedigree_raw NOT LIKE '%/%')
        ORDER BY p.number
        """
    ).fetchall()
    return [{"kind": "inbred", "number": r["number"], "name": r["name"]} for r in rows]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--todo", default=str(ROOT / "data/processed/recent_patents_todo.json"))
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--sleep", type=float, default=0.08)
    p.add_argument("--from-db", action="store_true",
                   help="Rebuild the work list from inbreds still missing a pedigree")
    args = p.parse_args()

    conn = connect()
    ensure_columns(conn)
    if args.from_db or not Path(args.todo).exists():
        todo = rebuild_todo(conn)
        Path(args.todo).parent.mkdir(parents=True, exist_ok=True)
        Path(args.todo).write_text(json.dumps(todo, indent=1))
        print("rebuilt todo from DB", len(todo), flush=True)
    else:
        todo = json.loads(Path(args.todo).read_text())
    if args.limit:
        todo = todo[: args.limit]
    cat = load_catalog(conn)
    src = source_id(conn)
    known = {}
    for r in conn.execute("SELECT canonical_name, display_name FROM inbreds"):
        if r["canonical_name"]:
            known[r["canonical_name"]] = r["display_name"]

    sess = requests.Session()
    sess.headers.update({"User-Agent": UA, "Accept": "application/pdf,*/*"})
    OCR_CACHE.mkdir(parents=True, exist_ok=True)

    ok = ped_n = fail = skip = 0
    for i, rec in enumerate(todo, 1):
        name, num = rec["name"], rec["number"]
        if rec.get("kind") == "hybrid" or len(name) < 3:
            skip += 1
            continue
        row = conn.execute(
            "SELECT id, pedigree_raw FROM inbreds WHERE display_name=? OR canonical_name=?",
            (name, name_key(name)),
        ).fetchone()
        if row and row["pedigree_raw"] and "/" in row["pedigree_raw"]:
            skip += 1
            continue
        pdf = download_pdf(sess, num)
        if not pdf:
            fail += 1
            print("[{}/{}] {} {} PDF-FAIL".format(i, len(todo), num, name), flush=True)
            time.sleep(args.sleep)
            continue
        import pypdfium2 as pdfium
        n_pages = len(pdfium.PdfDocument(str(pdf)))
        parents = None
        used = None
        blob_parts = []
        cue_hits = 0
        for page_i, crop, scale in crop_plan(name, n_pages):
            chunk = ocr_crop(pdf, page_i, crop, scale)
            if not chunk:
                continue
            blob_parts.append(chunk)
            low = chunk.lower()
            if "cross was made" in low or "between the lines" in low:
                cue_hits += 1
            exclude = [name]
            parents = (
                extract_parents(chunk, exclude=exclude)
                or extract_parents("\n".join(blob_parts[-6:]), exclude=exclude)
            )
            if parents:
                used = "p{}-{}".format(page_i + 1, crop)
                break
            # Monsanto/Syngenta: if the first 6 crops have no origin cue, stop.
            if (
                not name.upper().startswith(("PH", "1P"))
                and len(blob_parts) >= 6
                and cue_hits == 0
            ):
                break
        if not parents:
            fail += 1
            print("[{}/{}] {} {} no-pedigree ({} pp)".format(
                i, len(todo), num, name, n_pages), flush=True)
            continue
        a = normalize_parent(parents[0], known)
        b = normalize_parent(parents[1], known)
        if not house_ok(name, a, b):
            fail += 1
            print("[{}/{}] {} {} reject {} / {} (house)".format(
                i, len(todo), num, name, a, b), flush=True)
            continue
        pedigree = "{} / {}".format(a, b)
        iid = cat.ensure(name, pedigree=pedigree, is_stub=0, source_id=src)
        if iid:
            attach_pedigree(cat, iid, pedigree, src)
            known[name_key(a) or a] = a
            known[name_key(b) or b] = b
            ped_n += 1
            ok += 1
            print("[{}/{}] {} {} {}  [{}]".format(
                i, len(todo), num, name, pedigree, used), flush=True)
        else:
            fail += 1
        if i % 8 == 0:
            conn.commit()
        time.sleep(args.sleep + random.random() * 0.04)

    conn.commit()
    print("ocr attached={} fail/no-ped={} skip={}".format(ped_n, fail, skip), flush=True)
    print("recomputing counts…", flush=True)
    compute_status_and_metrics(conn)
    conn.commit()
    for nm in ("CV093813", "PH1V5T", "PH1DF8", "PH1MJ5", "PH2TS3"):
        r = conn.execute(
            "SELECT display_name, pedigree_raw, n_patented_progeny, "
            "n_patented_hybrids, n_commercial_hybrids "
            "FROM inbreds WHERE display_name=?",
            (nm,),
        ).fetchone()
        print(nm, dict(r) if r else None)


if __name__ == "__main__":
    main()
