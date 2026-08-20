"""Ingest Genomes to Fields (G2F) public phenotype + genotype keys.

The 437k VCF is 3.6 GB and is not vendored. Lines listed in
key_inbreds_G2F_2014-2023.txt are flagged g2f_typed=1 so the H-matrix
can use genomic G where it exists and pedigree A everywhere else.

G2F tester crosses are stored on hybrid_links with source=g2f for plot
linkage only. They must never enter commercial hybrid / partner counts.
Experimental G2F genotypes (g2f_context=1) stay in the G training panel
as kinship context for the ex-PVP / off-patent lines they were crossed to.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Optional

from cornpedia.config import G2F_DIR
from cornpedia.names import name_key


def _num(value):
    try:
        if value is None or str(value).strip() in {"", "NA", "na", ".", "nan"}:
            return None
        return float(str(value).replace(",", ""))
    except ValueError:
        return None


def _col(row, *names):
    lower = {k.lower().strip().lstrip("\ufeff"): k for k in row}
    for name in names:
        key = lower.get(name.lower())
        if key is not None:
            return row.get(key)
    return None


def load_typed_names(path: Optional[Path] = None):
    path = Path(path or (G2F_DIR / "key_inbreds_G2F_2014-2023.txt"))
    if not path.exists():
        return []
    rows = []
    with path.open(newline="", encoding="utf-8", errors="replace") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        for rec in reader:
            name = (rec.get("Cultivar") or "").strip()
            if not name:
                continue
            alt = (rec.get("Alternative name") or "").strip()
            rows.append({
                "name": name,
                "alt": alt or None,
                "dataset": rec.get("Dataset"),
                "source": rec.get("SourceName"),
                "biosample": rec.get("BioSample"),
            })
    return rows


def iter_pheno_rows(pheno_dir: Optional[Path] = None):
    folder = Path(pheno_dir or (G2F_DIR / "pheno"))
    if not folder.exists():
        return
    for path in sorted(folder.glob("g2f_*clean*.csv")):
        with path.open(newline="", encoding="utf-8", errors="replace") as fh:
            reader = csv.DictReader(fh)
            for rec in reader:
                rec["_source_file"] = path.name
                yield rec


def split_pedigree(ped):
    if not ped:
        return None, None
    text = str(ped).strip()
    if "/" in text:
        left, right = text.split("/", 1)
        return left.strip() or None, right.strip() or None
    if " x " in text.lower():
        parts = text.replace(" X ", " x ").split(" x ", 1)
        return parts[0].strip(), parts[1].strip()
    return None, None


def ingest_g2f(cat, src_id: int) -> dict:
    typed = load_typed_names()
    n_typed = 0
    for rec in typed:
        iid = cat.ensure(rec["name"], is_stub=0, notes="G2F genotyped inbred (PHG 2014-2023 key).", source_id=src_id)
        if iid is None:
            continue
        if rec["alt"]:
            cat.add_alias(iid, rec["alt"], src_id)
        cat.conn.execute("UPDATE inbreds SET g2f_typed=1 WHERE id=?", (iid,))
        n_typed += 1

    n_plots = 0
    seen_links = set()
    for rec in iter_pheno_rows() or []:
        ped = _col(rec, "Pedigree")
        tester = _col(rec, "Tester")
        fem, male = split_pedigree(ped)
        if tester and fem and (not male or name_key(male) == name_key(tester)):
            male = tester
        if tester and male and (not fem or name_key(fem) == name_key(tester)):
            # tester listed as female in some files
            pass
        fem_id = cat.ensure(fem, is_stub=1, source_id=src_id) if fem else None
        male_id = cat.ensure(male, is_stub=1, source_id=src_id) if male else None
        year = _num(_col(rec, "Year"))
        cat.conn.execute(
            """
            INSERT INTO g2f_plots (
                year, location, state, pedigree, female_id, male_id, tester,
                yield_bu, moisture, test_weight, root_lodging, stalk_lodging,
                green_snap, anthesis_days, silk_days, plant_height, ear_height,
                source_file
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                int(year) if year else None,
                _col(rec, "Field-Location", "Field_Location"),
                _col(rec, "State"),
                ped,
                fem_id, male_id, tester,
                _num(_col(rec, "Grain Yield (bu/A)", "Grain Yield [bu/A]")),
                _num(_col(rec, "Grain Moisture [%]")),
                _num(_col(rec, "Test Weight [lbs]", "Test Weight [lbs/bu]")),
                _num(_col(rec, "Root Lodging [# of plants]", "Root Lodging [plants]")),
                _num(_col(rec, "Stalk Lodging [# of plants]", "Stalk Lodging [plants]")),
                _num(_col(rec, "Snap [# of plants]")),
                _num(_col(rec, "Anthesis [days]", "Pollen DAP [days]")),
                _num(_col(rec, "Silking [days]", "Silk DAP [days]")),
                _num(_col(rec, "Plant Height [cm]")),
                _num(_col(rec, "Ear Height [cm]")),
                rec.get("_source_file"),
            ),
        )
        n_plots += 1
        if fem_id and male_id:
            key = (fem_id, male_id, ped or "")
            if key not in seen_links:
                seen_links.add(key)
                cat.conn.execute(
                    """
                    INSERT INTO hybrid_links (
                        inbred_id, hybrid_name, other_parent_id, other_parent_name, slot, source_id
                    ) VALUES (?,?,?,?,?,?)
                    """,
                    (fem_id, ped or "g2f", male_id, male, 0, src_id),
                )
                cat.conn.execute(
                    """
                    INSERT INTO hybrid_links (
                        inbred_id, hybrid_name, other_parent_id, other_parent_name, slot, source_id
                    ) VALUES (?,?,?,?,?,?)
                    """,
                    (male_id, ped or "g2f", fem_id, fem, 0, src_id),
                )
    return {"typed": n_typed, "plots": n_plots}
