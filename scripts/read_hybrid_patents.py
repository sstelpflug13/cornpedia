#!/usr/bin/env python3
"""Fetch corn patents from the USPTO and read their table pages, keeping where each word stands.

    python scripts/read_hybrid_patents.py LIST OUT_FOLDER

LIST has one patent number per word. Each patent becomes OUT_FOLDER/NUMBER.json.gz, which
scripts/read_hybrid_trials.py turns into results; its PDF is deleted once read. Safe to stop and
start again. Needs tesseract, pypdfium2 and Pillow; 100 patents take about 10 minutes on four cores.
"""

from __future__ import annotations

import gzip
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

URL = "https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/{}"
WIDTH, WHOLE = 3400, 2560
TABLE = re.compile(
    r"\bTABLE ?\S{1,3}\b|(?i:selected hybrid|blup value|commercial hybrids|variety ?# ?\d|hybrid comparison|description information"
    r"|morphological (?:traits|and phys\w+ \w+) (?:for|of)|performance comparison|characteristic +value)")
SCALE = re.compile(
    r"(?i)1 ?(?:to|-|–|through) ?9|scale|9 ?(?:=|being|is|equal)|1 ?(?:=|being)|higher (?:score|number|rating)"
    r"|\binch|centimet|feet|bushel|hectare")


def words(image) -> list:
    """Lines of words as [left, width, bottom, confidence, text]; long lines of plain prose are left out."""
    png = io.BytesIO()
    image.save(png, "PNG", compress_level=1)
    said = subprocess.run(
        ["tesseract", "-", "-", "--psm", "6", "--dpi", "300", "-c", "preserve_interword_spaces=1", "tsv"],
        input=png.getvalue(), capture_output=True, timeout=240, env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout.decode("utf8", "replace")
    lines: dict = {}
    for row in said.split("\n")[1:]:
        c = row.split("\t")
        if len(c) == 12 and c[0] == "5" and c[11].strip():
            lines.setdefault(tuple(c[2:5]), []).append([int(c[6]), int(c[8]), int(c[7]) + int(c[9]), int(float(c[10])), c[11].strip()])
    return [line for line in lines.values() if len(line) < 7 or sum(any(ch.isdigit() for ch in w[4]) for w in line) >= 2
            or any(w[4].isupper() and len(w[4]) > 3 for w in line)]


def read(pdf: Path, out: Path) -> None:
    """The whole page always (W) and, where it has a table, each half by itself (L, R); D holds lines about scales."""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf))
    found: dict = {"n": out.name.split(".")[0], "pages": len(doc), "W": {}, "D": {}, "L": {}, "R": {}}
    for i in range(1, len(doc)):
        image = doc[i].render(scale=WIDTH / doc[i].get_width(), grayscale=True).to_pil()
        w, h = image.size
        lines = words(image.resize((WHOLE, round(h * WHOLE / w))))
        text = [" ".join(x[4] for x in line) for line in lines]
        near = sorted({j for a, line in enumerate(text) if SCALE.search(line) for j in (a - 1, a, a + 1) if 0 <= j < len(text)})
        if near:
            found["D"][i] = [text[j] for j in near]
        if TABLE.search("\n".join(text)):
            found["W"][i] = lines
            found["L"][i] = words(image.crop((0, 0, int(w * 0.525), h)))
            found["R"][i] = words(image.crop((int(w * 0.475), 0, w, h)))
    part = out.with_suffix(".tmp")
    part.write_bytes(gzip.compress(json.dumps(found).encode()))
    part.rename(out)
    pdf.unlink()


def main() -> None:
    numbers, folder = Path(sys.argv[1]).read_text().split(), Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    waiting: list = []
    missed = 0
    with ProcessPoolExecutor(4) as pool:
        for n in numbers:
            out, pdf = folder / f"{n}.json.gz", folder / f"{n}.pdf"
            if out.exists():
                continue
            if shutil.disk_usage(folder).free < 3e8:
                sys.exit("Stopped: the disk is nearly full.")
            while sum(not job.done() for _, job in waiting) >= 6:
                time.sleep(1)
            try:
                body = urllib.request.urlopen(URL.format(n), timeout=90).read()
                if body[:5] != b"%PDF-":
                    raise ValueError("not a PDF")
            except (OSError, ValueError) as error:
                print(n, error)
                missed += 1
                if missed >= 5:  # five in a row: the office is refusing, so stop asking
                    break
                time.sleep(15)
                continue
            missed = 0
            pdf.write_bytes(body)
            waiting.append((n, pool.submit(read, pdf, out)))
            time.sleep(0.3)
    for n, job in waiting:
        if job.exception():
            print(n, "could not be read:", job.exception())


if __name__ == "__main__":
    main()
