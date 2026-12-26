#!/usr/bin/env python3
"""Read the description forms in USDA's PVP certificates into data/curated/pvp_traits.csv.

    python scripts/read_pvp_certificates.py fetch FOLDER    # hours: downloads, reads, deletes each PDF
    python scripts/read_pvp_certificates.py extract FOLDER  # minutes: writes the list from the readings
    python scripts/read_pvp_certificates.py add FOLDER      # the same, but only adds what the list lacks

Use "add" on the present list: its days and heat units have since been marked by what they count
from (scripts/check_day_counts.py), and "extract" would write them without those marks.

"fetch" needs tesseract, pypdfium2, numpy, pillow and scipy, which the app does not. It keeps the
text and a black-and-white picture of each form page in FOLDER and can be stopped and started again.
The certificates are scans, so every form page is read in two ways: the whole page several times, and
each answer's digits cut out of the picture on their own. cornpedia/ingest/pvp_form.py compares them.
"""

from __future__ import annotations

import csv
import difflib
import io
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cornpedia.config import DB_PATH, ROOT  # noqa: E402
from cornpedia.ingest.day_counts import start_of_count  # noqa: E402
from cornpedia.ingest.pvp_form import lone_maturity, read_certificate  # noqa: E402
from cornpedia.names import OWNERS  # noqa: E402

URL = "https://apps.ams.usda.gov/CMS/AdobeImages/{}.pdf"
CSV_PATH = ROOT / "data" / "curated" / "pvp_traits.csv"
CHECKED_PATH = ROOT / "data" / "curated" / "pvp_flowering_checked.csv"  # read by eye off the page
FIELDS = ("certificate", "line", "trait", "value", "basis", "page")
FORM_WORDS = re.compile(
    r"ear height|height \(?to|kernel (?:length|rows|width|thickness)|50% of plants|leaf blight|50% silk|leaf feeding|"
    r"tassel (?:length|tip)|peduncle|cob diam|shank length|husk ext|internode|smut|stalk rot|corn borer|dropped ears|"
    r"stay ?green", re.I)
BOXED_WORDS = re.compile(r"KERNEL MOISTURE|1 ?= ?NONE|HEIGHT .To tassel|1 ?= ?STRAIGHT|FEEDING ON|Borer|LEAF BLIGHT  ")
DIGITS = "tessedit_char_whitelist=0123456789"
# the words beside each set of boxes on the 1974 form, and how many boxes there are
BESIDE = {
    "days_to_silk": ("DAYSFROMEMERGENCETO50OFPLANTSINSILK", 2),
    "days_to_edible": ("DAYSFROM50SILKTOOPTIMUMEDIBLEQUALITY", 2),
    "days_to_harvest": ("DAYSFROM50SILKTOHARVESTAT25KERNELMOISTURE", 2),
    "heat_units": ("HEATUNITS", 4), "plant_height": ("CMHEIGHTTOTASSELTIP", 3),
    "ear_height": ("CMEARHEIGHTTOBASEOFTOPEAR", 3), "internode_length": ("CMLENGTHOFTOPEARINTERNODE", 2),
    "leaf_width": ("CMWIDESTPOINTOFEARNODELEAF", 2), "leaf_length": ("CMEARNODELEAF", 3),
    "leaf_number": ("NUMBEROFLEAVESPERMATUREPLANT", 2), "tassel_branches": ("NUMBEROFLATERALBRANCHES", 2),
    "tassel_peduncle_length": ("CMFROMTOPLEAFTOBASALBRANCHES", 2), "ear_length": ("CMLENGTH", 2),
    "ear_diameter": ("MMMIDPOINT", 2), "ear_weight": ("GMWEIGHT", 3), "kernel_rows": ("NUMBER", 2),
    "shank_length": ("CMLONG", 2), "shank_internodes": ("NOOFINTERNODES", 2), "kernel_length": ("MMLONG", 2),
    "kernel_width": ("MMWIDE", 2), "kernel_thickness": ("MMTHICK", 2),
    "kernel_weight_100": ("GMWEIGHT100SEEDSUNSIZEDSAMPLE", 2), "cob_diameter": ("MMDIAMETERATMIDPOINT", 2),
}
EITHER_WIDTH = ("ear_weight", "kernel_weight_100")
TYPED_LABEL = re.compile(
    r"rust|smut|eyespot|wilt|leaf spot|leaf bl|necrosis|mosaic|stalk rot|ear (?:and kernel )?rot|plant height|ear height|"
    r"length of top|width of ear|length of ear|number of|tassel length|peduncle|central spike|husk (?:ext|leaf)|"
    r"ear length|ear diam|ear weight|shank length|kernel (?:len|wid|thi)|weight per|cob diam|fr[oa]\w emerg|"
    r"fr[oa]\w plant", re.I)


def tesseract(image, *options: str) -> str:
    buffer = io.BytesIO()
    image.save(buffer, "PNG", compress_level=1)
    done = subprocess.run(["tesseract", "-", "-", "--dpi", "300", *options], input=buffer.getvalue(),
                          capture_output=True, timeout=180)
    return done.stdout.decode("utf8", "replace")


def picture(ink):
    import numpy as np
    from PIL import Image
    return Image.fromarray(np.where(ink, 0, 255).astype("uint8"))


def runs(ink, n: int, slack: int = 1):
    """The parts of each row that lie in an unbroken stretch of at least n dark dots."""
    import numpy as np
    total = np.zeros((ink.shape[0], ink.shape[1] + 1), np.int32)
    np.cumsum(ink, 1, out=total[:, 1:])
    full = (total[:, n:] - total[:, :-n]) >= n - slack
    edge = np.zeros_like(total)
    edge[:, :full.shape[1]] += full
    edge[:, n:n + full.shape[1]] -= full
    return np.cumsum(edge, 1)[:, :-1] > 0


def without_rules(ink):
    return ink & ~runs(ink, 75, 2) & ~runs(ink.T, 48, 2).T


def read_digits(strips: list, extra: str) -> list:
    """Each strip read twice, as it is and softened at three quarters of the size."""
    from PIL import Image, ImageFilter
    if not strips:
        return []
    with tempfile.TemporaryDirectory() as folder:
        names = []
        for i, strip in enumerate(strips):
            soft = strip.filter(ImageFilter.GaussianBlur(1.3)).resize(
                (strip.width * 3 // 4, strip.height * 3 // 4), Image.LANCZOS)
            for j, version in enumerate((strip, soft)):
                names.append(f"{folder}/{i}_{j}.png")
                version.save(names[-1], compress_level=1)
        listing = Path(folder, "list.txt")
        listing.write_text("\n".join(names) + "\n")
        text = subprocess.run(["tesseract", str(listing), "-", "--dpi", "300", "--psm", "7", "-c", DIGITS + extra],
                              capture_output=True).stdout.decode("utf8", "replace")
    read = [re.sub(r"\s", "", t) for t in text.split("\f")][:len(names)]
    return [[read[2 * i], read[2 * i + 1]] for i in range(len(strips))]


def find_boxes(ink):
    """Sets of touching answer boxes, each a list of (left, top, right, bottom), and the lines that draw them."""
    import numpy as np
    from scipy import ndimage
    fat = ndimage.binary_dilation(ink, np.ones((3, 3)))
    lines = runs(fat, 48) | runs(fat.T, 44).T
    labels, _ = ndimage.label(~ndimage.binary_dilation(lines, np.ones((5, 5))))
    cells = []
    for i, (rows, cols) in enumerate(ndimage.find_objects(labels), 1):
        tall, wide = rows.stop - rows.start, cols.stop - cols.start
        if 40 <= tall <= 95 and 40 <= wide <= 110 and (labels[rows, cols] == i).mean() > 0.6:
            cells.append((cols.start, rows.start, cols.stop, rows.stop))
    cells.sort()
    used, sets = set(), []
    for i, cell in enumerate(cells):
        if i in used:
            continue
        group = [cell]
        used.add(i)
        while True:
            last = group[-1]
            following = [j for j, c in enumerate(cells) if j not in used and -2 <= c[0] - last[2] <= 22
                         and abs((c[1] + c[3]) - (last[1] + last[3])) < 36]
            if not following:
                break
            used.add(following[0])
            group.append(cells[following[0]])
        sets.append(group)
    return sets, lines


def digit_in(ink, lines, cell):
    """The dark shape inside a box, or None when it is empty."""
    import numpy as np
    from scipy import ndimage
    x0, y0, x1, y1 = cell
    window = slice(max(0, y0 - 9), y1 + 9), slice(max(0, x0 - 6), x1 + 6)
    inside = ink[window] & ~ndimage.binary_dilation(lines[window], np.ones((3, 3)))
    labels, _ = ndimage.label(inside, np.ones((3, 3)))
    keep = np.zeros_like(inside)
    for i, where in enumerate(ndimage.find_objects(labels), 1):
        part = labels[where] == i
        tall, wide = part.shape
        beside_edge = where[1].stop <= 9 or where[1].start >= inside.shape[1] - 9
        if part.sum() >= 25 and tall >= 10 and not (beside_edge and wide < 9):
            keep[where] |= part
    if keep.sum() < 60:
        return None
    ys, xs = np.nonzero(keep)
    shape = keep[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return shape if shape.shape[0] >= 20 else None


def boxed_rows(ink) -> list:
    """[boxes, which are filled, digit strip, words beside, best and next match, place] for each set."""
    import numpy as np
    sets, lines = find_boxes(ink)
    base, out = without_rules(ink), []
    for group in sets:
        if len(group) < 2:
            continue
        shapes = [digit_in(ink, lines, cell) for cell in group]
        found = [s for s in shapes if s is not None]
        if not found:
            continue
        right, middle = group[-1][2], int(np.mean([(c[1] + c[3]) / 2 for c in group]))
        nearest = min([g[0][0] for g in sets if g[0][0] > right + 10
                       and abs((g[0][1] + g[0][3]) / 2 - middle) < 45] or [right + 1000])
        beside = base[max(0, middle - 48):middle + 48, right + 14:min(nearest - 14, right + 1000)]
        words = tesseract(picture(np.pad(beside, 20)), "--psm", "6")
        plain = re.sub("[^A-Z0-9]", "", words.upper())
        scores = sorted(((difflib.SequenceMatcher(None, plain[:len(text) + 4], text, False).ratio(), code)
                         for code, (text, boxes) in BESIDE.items()
                         if boxes == len(group) or code in EITHER_WIDTH and len(group) in (2, 3)), reverse=True)
        tall = max(s.shape[0] for s in found)
        strip = np.zeros((tall + 50, sum(s.shape[1] + 16 for s in found) + 60), bool)
        x = 30
        for s in found:
            strip[25 + tall - s.shape[0]:25 + tall, x:x + s.shape[1]] = s
            x += s.shape[1] + 16
        match = [round(scores[0][0], 2), scores[0][1], round(scores[1][0], 2), scores[1][1]] if len(scores) > 1 else None
        out.append([len(group), "".join("." if s is None else "x" for s in shapes), picture(strip),
                    words.replace("\n", " ")[:60], match, [group[0][0], group[0][1], right, group[-1][3]]])
    return out


def typed_rows(ink) -> list:
    """[label, pattern of digits, digit strip, place] for each line whose answer stands before its label."""
    import numpy as np
    from scipy import ndimage
    lines: dict = {}
    for row in tesseract(picture(without_rules(ink)), "--psm", "6", "tsv").splitlines()[1:]:
        row = row.split("\t")
        if len(row) == 12 and row[11].strip():
            lines.setdefault(tuple(row[2:5]), []).append((*map(int, row[6:10]), row[11]))
    out = []
    for words in lines.values():
        text, starts = "", []
        for word in words:
            starts.append(len(text))
            text += word[4] + " "
        m = TYPED_LABEL.search(text)
        if not m:
            continue
        i = max(j for j, start in enumerate(starts) if start <= m.start())
        if words[i][0] > ink.shape[1] * 0.45:
            continue
        middle, first = words[i][1] + words[i][3] / 2, i
        # step left over the unit and any earlier word of the label
        while first > 0 and re.fullmatch(r"[A-Za-z]{2,}\.?|m", words[first - 1][4]) and (
                words[first][0] - words[first - 1][0] - words[first - 1][2] < 40):
            first -= 1
        x = words[first][0] - 4
        if x < 30:
            continue
        top, bottom = int(max(0, middle - 40)), int(middle + 40)
        answer = ink[top:bottom, max(0, x - 560):x]
        answer = answer & ~runs(answer, 26) | (answer & runs(answer.T, 11).T)  # drop the dashes under digits
        labels, _ = ndimage.label(answer, np.ones((3, 3)))
        parts = []
        for k, (rows, cols) in enumerate(ndimage.find_objects(labels), 1):
            part = labels[rows, cols] == k
            tall, wide = part.shape
            if 19 <= tall <= 52 and 3 <= wide <= 44 and abs((rows.start + rows.stop) / 2 - (middle - top)) < 24:
                parts.append((cols.start, cols.stop, rows.stop, part, "9"))
            elif 4 <= tall <= 12 and 4 <= wide <= 12 and part.sum() > 18:
                parts.append((cols.start, cols.stop, rows.stop, part, "."))
        digits = [p for p in parts if p[4] == "9"]
        if not digits:
            continue
        foot, usual = np.median([p[2] for p in digits]), np.median([p[3].shape[0] for p in digits])
        parts = sorted((p for p in parts if (p[4] == "9" and p[3].shape[0] > usual * 0.75)
                        or (p[4] == "." and abs(p[2] - foot) < 8 and p[0] > digits[0][0])), key=lambda p: p[0])
        ground = max(p[3].shape[0] for p in parts) + 30
        strip = np.zeros((ground + 30, sum(p[3].shape[1] + 14 for p in parts) + 80), bool)
        at, pattern, last = 30, "", None
        for start, stop, _, part, sign in parts:
            tall, wide = part.shape
            pattern += " " if last is not None and start - last > 70 else ""
            strip[ground - tall:ground, at:at + wide] = part
            at += wide + (12 if sign == "9" else 10)
            pattern += sign
            last = stop
        out.append([text[m.start():m.start() + 60].strip(), pattern, picture(strip), [max(0, x - 560), top, x + 500, bottom]])
    return out


def cut_out(ink) -> dict:
    """Second reading of a form page: each answer's digits on their own."""
    rows, kind = boxed_rows(ink), "boxed"
    if len(rows) < 3:
        rows, kind = typed_rows(ink), "typed"
    for row, readings in zip(rows, read_digits([r[2] for r in rows], "" if kind == "boxed" else ".")):
        row[2] = readings
    return {"kind": kind, "rows": rows}


def read_pdf(pdf: Path, number: str, folder: Path) -> None:
    import numpy as np
    import pypdfium2
    layout = "--psm", "6", "-c", "preserve_interword_spaces=1"
    doc = pypdfium2.PdfDocument(str(pdf))
    out: dict = {"n": number, "pages": len(doc), "text": {}, "layer": {}, "form": {}, "cuts": {}}
    for i in range(min(len(doc), 60)):
        page = doc[i]
        layer = page.get_textpage().get_text_range()
        if len(layer) > 40:
            out["layer"][i] = layer
        wide, tall = page.get_size()
        image = page.render(scale=min(300 / 72, 3400 / max(wide, 1), 4400 / max(tall, 1))).to_pil().convert("L")
        raw = out["text"][i] = tesseract(image, *layout)
        if len({w.lower() for w in FORM_WORDS.findall(raw)}) < 3:
            continue
        clean = picture(without_rules(np.asarray(image) < 140))
        forms = out["form"][i] = {
            "clean": tesseract(clean, *layout),
            "left": tesseract(clean.crop((0, 0, int(clean.width * 0.62), clean.height)), *layout)}
        if BOXED_WORDS.search(raw):
            forms["right"] = tesseract(clean.crop((int(clean.width * 0.44), 0, clean.width, clean.height)), *layout)
        ink = np.asarray(image) <= 150
        picture(ink).convert("1").save(folder / f"{number}-{i:02d}.png")
        out["cuts"][i] = cut_out(ink)
    (folder / f"{number}.json").write_text(json.dumps(out))
    pdf.unlink()


def fetch(folder: Path, numbers: list) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    misses = 0
    with ProcessPoolExecutor(4) as pool:
        waiting = []
        for number in numbers:
            if (folder / f"{number}.json").exists():
                continue
            pdf = folder / f"{number}.pdf"
            try:
                body = urllib.request.urlopen(URL.format(number.zfill(9)), timeout=90).read()
            except urllib.error.URLError as error:
                body = b""
                print(number, error)
            if not body.startswith(b"%PDF-"):
                misses += 1
                if misses >= 25:
                    sys.exit("25 certificates in a row could not be downloaded; stopping")
                continue
            misses = 0
            pdf.write_bytes(body)
            waiting.append((number, pool.submit(read_pdf, pdf, number, folder)))
            while len(waiting) >= 12:
                done, job = waiting.pop(0)
                if job.exception():
                    print(done, job.exception())
            time.sleep(0.3)


def named_in(name: str, readings: list) -> bool:
    """Whether the certificate carries the line's name, allowing one misread sign in longer names."""
    def plain(text: str) -> str:
        return re.sub(r"[^A-Z0-9]", "", text.upper()).translate(str.maketrans("OILQSZB", "0110528"))

    wanted = plain(re.sub(r"^NP(?=\d)", "", name))  # Northrup King's forms leave the NP off
    for text in readings:
        if wanted in plain(text):
            return True
        for word in {plain(w) for w in re.findall(r"[\w.\-]{4,16}", text)} if len(wanted) >= 5 else ():
            if abs(len(word) - len(wanted)) > 1:
                continue
            same = difflib.SequenceMatcher(None, wanted, word, False)
            if sum(m.size for m in same.get_matching_blocks()) >= max(len(word), len(wanted)) - 1:
                return True
    return False


def same_line(values: dict, printed: dict) -> bool:
    """Whether the certificate's values are the ones a line's patent prints, for certificates
    filed under another name (Monsanto's 2014 to 2017 lines, such as T1595 for CV701635)."""
    both = [(v[0] / 10 if t in ("ear_diameter", "cob_diameter") else v[0], printed[t]) for t, v in values.items() if t in printed]
    same = sum(any(abs(v - q) < 0.006 * max(q, 1) for q in quoted) for v, quoted in both)
    return same >= 5 and same >= 0.6 * len(both)


def from_patents(conn: sqlite3.Connection) -> dict:
    out: dict = {}
    for line, trait, value in conn.execute(
            """SELECT i.display_name, t.trait_code, t.value_num FROM traits t JOIN inbreds i ON i.id = t.inbred_id
               WHERE t.source_kind = 'utility_patent' AND t.environment IS NULL AND t.value_num IS NOT NULL"""):
        out.setdefault(line, {}).setdefault(trait, set()).add(value)
    return out


def lone_flowering(read: dict, checked: dict = {}) -> dict:
    """Days and heat units from pages read only once, for certificates where something confirms them.

    That is the PDF's own text giving the same, or the same pair of days and heat units printed
    elsewhere: lines grown in one nursery flower on the same few dates, so a misread digit gives a
    pair that no other line has. ``read`` holds lone_maturity's answer for each certificate.
    ``checked`` holds the values looked up on the page by eye, which stand over the program's.
    """
    printed: dict = {}
    pairs = {}
    for number, (_page, raw, _layer, beside) in read.items():
        for stage in ("silk", "pollen"):
            if "days_to_" + stage in raw and "gdu_" + stage in raw:
                pair = pairs[number, stage] = raw["days_to_" + stage][0], raw["gdu_" + stage][0]
                printed.setdefault(pair, set()).add((number, stage))
        for pair in beside:
            printed.setdefault(pair, set()).add((number, "beside"))
    out: dict = {}
    for (number, stage), pair in pairs.items():
        page, raw, layer, _beside = read[number]
        codes = "days_to_" + stage, "gdu_" + stage
        own = tuple(layer[c][0] for c in codes if c in layer)
        if own == pair or not own and len(printed[pair]) > 1:
            out.setdefault(number, {}).update({c: (*raw[c], page) for c in codes})
    for number in checked.keys() & read.keys():
        page, raw, _layer, _beside = read[number]
        _value, start = next(iter(raw.values()))  # both rows of the form say the same start
        out[number] = {c: (value, start, page) for c, value in checked[number].items()}
    return out


def checked_by_eye() -> dict:
    with open(CHECKED_PATH, newline="") as f:
        return {r.pop("certificate"): {c: float(v) for c, v in r.items()} for r in csv.DictReader(f)}


def extract(folder: Path, names: dict, printed: dict = {}, aliases: dict = {}) -> list:
    rows, alone, texts_of = [], {}, {}
    for number in sorted(names):
        path = folder / f"{number}.json"
        if not path.exists():
            continue
        doc = json.loads(path.read_text())
        texts, forms, layers, cuts = ({int(p): v for p, v in doc.get(k, {}).items()}
                                      for k in ("text", "form", "layer", "cuts"))
        got = read_certificate(texts, forms, layers, cuts)
        lone = lone_maturity(texts, forms, layers)
        for line in names[number]:
            said = [*texts.values(), *layers.values(), *(t for f in forms.values() for t in f.values())]
            named = any(named_in(name, said) for name in [line, *aliases.get(line, ())])
            if not named and not same_line(got["values"], printed.get(line, {})):
                print(f"{number}: {line} is not named on the certificate, left out")
                continue
            if lone[0] is not None and not any(c.startswith("gdu_") for c in got["values"]):
                alone[number] = lone
                texts_of.setdefault(number, []).append(line)
            for trait, (value, basis, page) in sorted(got["values"].items()):
                rows.append((number, line, trait, f"{value:g}", basis, "" if page is None else page + 1))
    have = {(number, line, trait) for number, line, trait, *_ in rows}
    for number, values in lone_flowering(alone, checked_by_eye()).items():
        rows += [(number, line, trait, f"{value:g}", basis, page + 1) for line in texts_of[number]
                 for trait, (value, basis, page) in sorted(values.items()) if (number, line, trait) not in have]
    return sorted(rows)


def add(folder: Path, rows: list, family: dict) -> list:
    """The rows that the present list lacks, their days and heat units marked by what they count from."""
    with open(CSV_PATH, newline="") as f:
        old = [tuple(r[k] for k in FIELDS) for r in csv.DictReader(f)]
    have = {r[:3] for r in old}
    new = [tuple(map(str, r)) for r in rows if tuple(r[:3]) not in have]
    counts: dict = {}
    for number, _line, trait, value, basis, _page in new:
        if trait.startswith(("days_to_", "gdu_")):
            counts.setdefault(number, {})[trait] = float(value)
    marked = []
    for number, line, trait, value, basis, page in new:
        if trait in counts.get(number, {}):
            text = "\n".join(json.loads((folder / f"{number}.json").read_text())["text"].values())
            basis = start_of_count(basis, text, counts[number], number, family.get(line, False))
        marked.append((number, line, trait, value, basis, page))
    return sorted(old + marked)


def certificates(conn: sqlite3.Connection) -> dict:
    """Certificate number: the lines filed under it, for issued certificates."""
    names: dict = {}
    for number, line in conn.execute(
            """SELECT DISTINCT p.number, i.display_name FROM protection p JOIN inbreds i ON i.id = p.inbred_id
               WHERE p.kind = 'pvp' AND p.number IS NOT NULL AND p.certification_date IS NOT NULL
                 AND p.abandoned = 0 AND i.is_stub = 0"""):
        number = re.sub(r"\D", "", number).lstrip("0")
        if line not in names.setdefault(number, []):
            names[number].append(line)
    return names


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[1] not in ("fetch", "extract", "add"):
        sys.exit(__doc__)
    folder = Path(sys.argv[2])
    conn = sqlite3.connect(DB_PATH)
    names = certificates(conn)
    if sys.argv[1] == "fetch":
        fetch(folder, sorted(names))
        return
    aliases: dict = {}
    for line, alias in conn.execute("SELECT i.display_name, a.alias FROM aliases a JOIN inbreds i ON i.id = a.inbred_id"):
        if re.fullmatch(r"(?=.*[A-Z])[A-Z0-9]{5,}", alias):
            aliases.setdefault(line, []).append(alias)
    rows = extract(folder, names, from_patents(conn), aliases)
    if sys.argv[1] == "add":
        rows = add(folder, rows, {line: any(name in (origin or "") for name in OWNERS["Bayer"]) for line, origin in conn.execute(
            "SELECT display_name, germplasm_origin FROM inbreds")})
    with open(CSV_PATH, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS)
        writer.writerows(rows)
    print(len(rows), "values from", len({r[0] for r in rows}), "certificates")


if __name__ == "__main__":
    main()
