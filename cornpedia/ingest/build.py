"""Build the Cornpedia SQLite database from the seed workbook + public sources."""

from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import pandas as pd

from cornpedia.config import (
    AMS_PVP_FIELD_CSV,
    AS_OF,
    CORE_FOUNDERS,
    DB_PATH,
    PATENT_CACHE,
    SEED_XLSX,
)
from cornpedia.db import connect, init_schema, rebuild_fts, set_meta, table_count, upsert_source
from cornpedia.ingest.captures import apply_captures
from cornpedia.ingest.cpis_import import ingest_cpis_exports
from cornpedia.ingest.founders import FOUNDERS
from cornpedia.ingest.g2f import ingest_g2f
from cornpedia.ingest.pool import assign_pools, impute_from_kinship
from cornpedia.names import (
    canonicalize_org,
    clean_text,
    display_name,
    heterotic_primary,
    is_missing,
    is_public_origin,
    name_key,
    parse_maturity_rm,
    slugify,
)
from cornpedia.pedigree import founder_contributions, opposite_admixture, parse_pedigree
from cornpedia.status import (
    abandoned_flag,
    classify_protection,
    iso,
    parse_date,
    patent_expiry,
    pvp_is_pending,
)
from cornpedia.traits import extract_claims, extract_traits_from_html, html_to_text


def _na(value: object) -> Optional[str]:
    return clean_text(value)


def _hybrid_slot_cols(columns: Iterable[str]) -> List[Tuple[int, str, str]]:
    out = []
    for col in columns:
        if col.startswith("Hybrid_") and col[7:].isdigit():
            n = int(col[7:])
            other = "Other_Parent_{}".format(n)
            out.append((n, col, other))
    return sorted(out)


class Catalog:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.key_to_id: Dict[str, int] = {}

    def get_id(self, name: object) -> Optional[int]:
        key = name_key(name)
        if not key:
            return None
        return self.key_to_id.get(key)

    def ensure(
        self,
        name: object,
        *,
        other_id: Optional[str] = None,
        het: Optional[str] = None,
        origin: Optional[str] = None,
        pedigree: Optional[str] = None,
        maturity: Optional[str] = None,
        usage: Optional[str] = None,
        is_stub: int = 0,
        notes: Optional[str] = None,
        alias: Optional[str] = None,
        source_id: Optional[int] = None,
        pool: Optional[str] = None,
    ) -> Optional[int]:
        disp = display_name(name)
        key = name_key(disp or name)
        if not key:
            return None
        if key in self.key_to_id:
            iid = self.key_to_id[key]
            self._enrich(iid, other_id, het, origin, pedigree, maturity, usage, notes, pool)
            if alias:
                self.add_alias(iid, alias, source_id)
            raw = _na(name)
            if raw and name_key(raw) != key:
                self.add_alias(iid, raw, source_id)
            return iid

        slug_base = slugify(disp) or key.lower()
        slug = slug_base
        n = 2
        while self.conn.execute("SELECT 1 FROM inbreds WHERE slug=?", (slug,)).fetchone():
            slug = "{}-{}".format(slug_base, n)
            n += 1
        het_p = heterotic_primary(het) if het else None
        cur = self.conn.execute(
            """
            INSERT INTO inbreds (
                canonical_name, display_name, slug, other_id, heterotic_group,
                heterotic_primary, germplasm_origin, pedigree_raw, maturity_raw,
                maturity_rm, usage, is_stub, notes, protection_status, pool
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'never-protected',?)
            """,
            (
                key,
                disp or key,
                slug,
                other_id,
                het,
                het_p,
                origin,
                pedigree,
                maturity,
                parse_maturity_rm(maturity),
                usage,
                is_stub,
                notes,
                pool,
            ),
        )
        iid = int(cur.lastrowid)
        self.key_to_id[key] = iid
        self.add_alias(iid, disp or key, source_id)
        raw = _na(name)
        if raw:
            self.add_alias(iid, raw, source_id)
        if other_id:
            self.add_alias(iid, other_id, source_id)
        if alias:
            self.add_alias(iid, alias, source_id)
        return iid

    def add_alias(self, inbred_id: int, alias: object, source_id: Optional[int] = None) -> None:
        text = _na(alias)
        key = name_key(text)
        if not text or not key:
            return
        self.conn.execute(
            """
            INSERT OR IGNORE INTO aliases (inbred_id, alias, alias_key, source_id)
            VALUES (?,?,?,?)
            """,
            (inbred_id, text, key, source_id),
        )
        self.key_to_id.setdefault(key, inbred_id)

    def _enrich(self, iid, other_id, het, origin, pedigree, maturity, usage, notes, pool=None):
        row = self.conn.execute("SELECT * FROM inbreds WHERE id=?", (iid,)).fetchone()
        updates = {}
        if other_id and not row["other_id"]:
            updates["other_id"] = other_id
        if het and (not row["heterotic_group"] or row["is_stub"]):
            updates["heterotic_group"] = het
            updates["heterotic_primary"] = heterotic_primary(het)
        if origin and (not row["germplasm_origin"] or row["is_stub"]):
            updates["germplasm_origin"] = origin
        if pedigree and (not row["pedigree_raw"] or (
            row["pedigree_raw"] and len(pedigree) > len(row["pedigree_raw"])
        )):
            updates["pedigree_raw"] = pedigree
        if maturity and not row["maturity_raw"]:
            updates["maturity_raw"] = maturity
            updates["maturity_rm"] = parse_maturity_rm(maturity)
        if usage and not row["usage"]:
            updates["usage"] = usage
        if pool and not row["pool"]:
            updates["pool"] = pool
        if notes and not row["notes"]:
            updates["notes"] = notes
        if row["is_stub"] and any(
            [het, origin, pedigree, maturity, usage]
        ):
            updates["is_stub"] = 0
        if updates:
            sets = ", ".join("{}=?".format(k) for k in updates)
            self.conn.execute(
                "UPDATE inbreds SET {} WHERE id=?".format(sets),
                list(updates.values()) + [iid],
            )


def _load_inbred_sheet(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name="Combined PVP-Patent Inbreds")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _load_hybrid_sheet(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name="Patent Hybrids")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _load_synth_sheet(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name="Patent Synthetics")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def ingest_seed_inbreds(cat: Catalog, df: pd.DataFrame, src: int) -> None:
    slots = _hybrid_slot_cols(df.columns)
    for rec in df.to_dict("records"):
        name = rec.get("Inbred_Variety")
        if is_missing(name):
            continue
        iid = cat.ensure(
            name,
            other_id=_na(rec.get("Other_ID_1")),
            het=_na(rec.get("Heterotic_Group")),
            origin=_na(rec.get("Germplasm_Origin")) or _na(rec.get("Pat_Germplasm_Origin")),
            pedigree=_na(rec.get("Pedigree")),
            maturity=_na(rec.get("Maturity")),
            usage=_na(rec.get("Useage")),
            source_id=src,
        )
        if iid is None:
            continue
        # Patent record
        if not is_missing(rec.get("Patent_No")):
            exp = parse_date(rec.get("Patent_Expiration")) or parse_date(rec.get("Term_Expiration"))
            abd = abandoned_flag(rec.get("Abandoned_Maintenance_Fee"))
            cat.conn.execute(
                """
                INSERT INTO protection (
                    inbred_id, kind, number, application_no, accession_no, assignee,
                    inventors, application_date, issue_date, expiration_date,
                    term_expiration_date, abandoned, abandoned_reason, is_active, source_id
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    iid, "patent", _na(rec.get("Patent_No")), _na(rec.get("Patent_Appl_No")),
                    _na(rec.get("Patent_Access_No")),
                    canonicalize_org(rec.get("Patent_Assignee")) or _na(rec.get("Patent_Assignee")),
                    _na(rec.get("Inventors")),
                    iso(parse_date(rec.get("Patent_Application"))),
                    iso(parse_date(rec.get("Patent_Issue"))),
                    iso(exp),
                    iso(parse_date(rec.get("Term_Expiration"))),
                    1 if abd else 0,
                    "maintenance_fee" if abd else None,
                    1 if (exp and exp >= AS_OF and not abd) else 0,
                    src,
                ),
            )
        if not is_missing(rec.get("PVP_No")):
            pvp_exp = parse_date(rec.get("PVP_Expiration"))
            abd = abandoned_flag(rec.get("PVP_Abondoned_Ineligible_Withdrawn"))
            cat.conn.execute(
                """
                INSERT INTO protection (
                    inbred_id, kind, number, applicant, application_date,
                    certification_date, expiration_date, abandoned, abandoned_reason,
                    is_active, source_id
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    iid, "pvp", _na(rec.get("PVP_No")),
                    canonicalize_org(rec.get("PVP_Applicant")) or _na(rec.get("PVP_Applicant")),
                    iso(parse_date(rec.get("PVP_Application"))),
                    iso(parse_date(rec.get("PVP_Certification"))),
                    iso(pvp_exp),
                    1 if abd else 0,
                    "abandoned_withdrawn" if abd else None,
                    1 if (pvp_exp and pvp_exp >= AS_OF and not abd) else 0,
                    src,
                ),
            )
        for n, hcol, ocol in slots:
            hname = _na(rec.get(hcol))
            if not hname:
                continue
            other = _na(rec.get(ocol))
            oid = cat.ensure(other, is_stub=1, source_id=src) if other else None
            cat.conn.execute(
                """
                INSERT INTO hybrid_links (
                    inbred_id, hybrid_name, other_parent_id, other_parent_name, slot, source_id
                ) VALUES (?,?,?,?,?,?)
                """,
                (iid, hname, oid, other, n, src),
            )


def ingest_patent_hybrids(cat: Catalog, df: pd.DataFrame, src: int) -> None:
    for rec in df.to_dict("records"):
        name = rec.get("Hybrid_Variety")
        if is_missing(name):
            continue
        key = name_key(name)
        slug = slugify(name) or (key or "hybrid")
        base = slug
        i = 2
        while cat.conn.execute("SELECT 1 FROM hybrids WHERE slug=?", (slug,)).fetchone():
            slug = "{}-{}".format(base, i)
            i += 1
        fem = _na(rec.get("Female_1"))
        male = _na(rec.get("Male_1"))
        fem_id = cat.ensure(fem, is_stub=1, source_id=src) if fem else None
        male_id = cat.ensure(male, is_stub=1, source_id=src) if male else None
        fem2 = _na(rec.get("Female_2"))
        male2 = _na(rec.get("Male_2"))
        fem2_id = cat.ensure(fem2, is_stub=1, source_id=src) if fem2 else None
        male2_id = cat.ensure(male2, is_stub=1, source_id=src) if male2 else None
        exp = parse_date(rec.get("Patent_Expiration")) or parse_date(rec.get("Term_Expiration"))
        abd = abandoned_flag(rec.get("Abandoned_Maintenance_Fee"))
        cur = cat.conn.execute(
            """
            INSERT INTO hybrids (
                name, slug, name_key, pedigree_raw, female_id, male_id, female2_id, male2_id,
                female_name, male_name, maturity_raw, assignee, origin, inventors, accession_no,
                patent_no, application_no, application_date, issue_date, expiration_date,
                abandoned, source_kind
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                _na(name), slug, key, _na(rec.get("Pedigree")), fem_id, male_id, fem2_id, male2_id,
                fem, male, _na(rec.get("Maturity")),
                canonicalize_org(rec.get("Patent_Assignee")) or _na(rec.get("Patent_Assignee")),
                _na(rec.get("Germplasm_Origin")), _na(rec.get("Inventors")),
                _na(rec.get("Patent_Access_No")), _na(rec.get("Patent_No")),
                _na(rec.get("Patent_Appl_No")),
                iso(parse_date(rec.get("Patent_Application"))),
                iso(parse_date(rec.get("Patent_Issue"))),
                iso(exp), 1 if abd else 0, "patent_hybrid",
            ),
        )
        hid = int(cur.lastrowid)
        if not is_missing(rec.get("Patent_No")):
            cat.conn.execute(
                """
                INSERT INTO protection (
                    hybrid_id, kind, number, application_no, accession_no, assignee, inventors,
                    application_date, issue_date, expiration_date, term_expiration_date,
                    abandoned, is_active, source_id
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    hid, "patent", _na(rec.get("Patent_No")), _na(rec.get("Patent_Appl_No")),
                    _na(rec.get("Patent_Access_No")),
                    canonicalize_org(rec.get("Patent_Assignee")) or _na(rec.get("Patent_Assignee")),
                    _na(rec.get("Inventors")),
                    iso(parse_date(rec.get("Patent_Application"))),
                    iso(parse_date(rec.get("Patent_Issue"))),
                    iso(exp), iso(parse_date(rec.get("Term_Expiration"))),
                    1 if abd else 0,
                    1 if (exp and exp >= AS_OF and not abd) else 0,
                    src,
                ),
            )
        # Link parents as commercial hybrid observations
        for pid, other_name, other_id in (
            (fem_id, _na(name), male_id),
            (male_id, _na(name), fem_id),
        ):
            if pid is None:
                continue
            cat.conn.execute(
                """
                INSERT INTO hybrid_links (
                    inbred_id, hybrid_id, hybrid_name, other_parent_id, other_parent_name,
                    slot, source_id
                ) VALUES (?,?,?,?,?,?,?)
                """,
                (pid, hid, _na(name), other_id, None, 0, src),
            )


def ingest_ams_pvp(cat: Catalog, path: Path, src: int) -> Tuple[int, int]:
    if not path.exists():
        return 0, 0
    df = pd.read_csv(path)
    # Field corn already filtered in the extract.
    added = 0
    matched = 0
    for rec in df.to_dict("records"):
        vname = rec.get("Variety Name")
        exp_name = rec.get("Experimental Name")
        app_no = _na(rec.get("Application #"))
        status = _na(rec.get("Certificate Status")) or ""
        applicant = canonicalize_org(rec.get("Applicant ")) or _na(rec.get("Applicant "))
        app_dt = parse_date(rec.get("Application Date"))
        iss_dt = parse_date(rec.get("Issued Date"))
        years = rec.get("Years Protected")
        exp_dt = None
        if iss_dt is not None and not is_missing(years):
            try:
                exp_dt = iss_dt.replace(year=iss_dt.year + int(float(years)))
            except Exception:
                exp_dt = None
        pending = "pending" in status.lower()
        abandoned = any(x in status.lower() for x in ("abondoned", "abandoned", "withdrawn", "denied", "ineligible"))
        expired_status = "expired" in status.lower()

        iid = cat.get_id(vname) or cat.get_id(exp_name) or cat.get_id(app_no)
        if iid is None:
            iid = cat.ensure(
                vname or exp_name or app_no,
                other_id=_na(exp_name) if vname else None,
                origin=applicant,
                is_stub=0,
                notes="Added from AMS PVP Application Status Report (field corn).",
                source_id=src,
            )
            added += 1
        else:
            matched += 1
            if exp_name:
                cat.add_alias(iid, exp_name, src)
        if iid is None:
            continue

        # Skip if this PVP number already present
        existing = cat.conn.execute(
            "SELECT id FROM protection WHERE inbred_id=? AND kind='pvp' AND (number=? OR application_no=?)",
            (iid, app_no, app_no),
        ).fetchone()
        if existing:
            continue
        active = 0
        if iss_dt and exp_dt and exp_dt >= AS_OF and not abandoned and not expired_status:
            active = 1
        cat.conn.execute(
            """
            INSERT INTO protection (
                inbred_id, kind, number, application_no, applicant, application_date,
                certification_date, issue_date, expiration_date, abandoned, abandoned_reason,
                is_active, source_id
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                iid, "pvp", app_no, app_no, applicant, iso(app_dt), iso(iss_dt), iso(iss_dt),
                iso(exp_dt), 1 if abandoned else 0, status if abandoned else None,
                active, src,
            ),
        )
        if pending:
            cat.conn.execute(
                "INSERT INTO provenance (entity_type, entity_id, field, source_id, source_detail, retrieved_at) "
                "VALUES ('inbred', ?, 'pvp_pending', ?, ?, ?)",
                (iid, src, status, AS_OF.isoformat()),
            )
    return added, matched


def ingest_founders(cat: Catalog, src: int) -> None:
    for rec in FOUNDERS:
        iid = cat.ensure(
            rec["name"],
            het=rec.get("het"),
            origin=rec.get("origin"),
            pedigree=rec.get("pedigree"),
            notes=rec.get("notes"),
            alias=rec.get("grin"),
            source_id=src,
            pool=rec.get("pool"),
        )
        if iid and rec.get("grin"):
            cat.add_alias(iid, rec["grin"], src)


def parse_all_pedigrees(cat: Catalog, src: int) -> None:
    rows = cat.conn.execute(
        "SELECT id, pedigree_raw FROM inbreds WHERE pedigree_raw IS NOT NULL AND pedigree_raw != ''"
    ).fetchall()
    for row in rows:
        parsed = parse_pedigree(row["pedigree_raw"])
        cat.conn.execute(
            "UPDATE inbreds SET pedigree_parse_ok=? WHERE id=?",
            (1 if parsed.ok else 0, row["id"]),
        )
        if not parsed.parents:
            continue
        fem_id = None
        male_id = None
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
                (
                    row["id"], pid, pref.name, pref.role, pref.contribution, 1,
                    src, pref.raw_token,
                ),
            )
        if fem_id or male_id:
            cat.conn.execute(
                "UPDATE inbreds SET female_parent_id=?, male_parent_id=? WHERE id=?",
                (fem_id, male_id, row["id"]),
            )


def compute_status_and_metrics(conn: sqlite3.Connection) -> None:
    from cornpedia.db import ensure_columns

    ensure_columns(conn)
    prot = conn.execute(
        "SELECT inbred_id, kind, expiration_date, abandoned, number, application_date, "
        "IFNULL(certification_date, issue_date) AS certified "
        "FROM protection WHERE inbred_id IS NOT NULL"
    ).fetchall()
    by = defaultdict(lambda: {"patent": [], "pvp": [], "pending": False})
    for r in prot:
        exp = parse_date(r["expiration_date"])
        abd = bool(r["abandoned"])
        if r["kind"] == "patent":
            exp = patent_expiry(exp, r["number"], parse_date(r["application_date"]))
        elif pvp_is_pending(exp, r["certified"], abd):
            by[r["inbred_id"]]["pending"] = True
            continue
        by[r["inbred_id"]][r["kind"]].append((exp, abd))

    # patented set
    patented = set()
    for r in prot:
        if r["kind"] == "patent" and r["number"]:
            patented.add(r["inbred_id"])

    # children via female/male or pedigree edges
    children = defaultdict(set)
    for r in conn.execute("SELECT id, female_parent_id, male_parent_id FROM inbreds"):
        if r["female_parent_id"]:
            children[r["female_parent_id"]].add(r["id"])
        if r["male_parent_id"]:
            children[r["male_parent_id"]].add(r["id"])
    for r in conn.execute("SELECT child_id, parent_id FROM pedigree_edges WHERE parent_id IS NOT NULL"):
        children[r["parent_id"]].add(r["child_id"])

    def descendants(start: int) -> set:
        seen = set()
        stack = list(children.get(start, ()))
        while stack:
            n = stack.pop()
            if n in seen:
                continue
            seen.add(n)
            stack.extend(children.get(n, ()))
        return seen

    # hybrid counts — commercial / CPIS / patents only. G2F tester crosses are not commercial.
    g2f_src = conn.execute("SELECT id FROM sources WHERE code='g2f'").fetchone()
    g2f_id = int(g2f_src["id"]) if g2f_src else -1
    hy_counts = defaultdict(set)
    partner_counts = defaultdict(set)
    for r in conn.execute(
        "SELECT inbred_id, hybrid_name, other_parent_id, other_parent_name, source_id "
        "FROM hybrid_links WHERE IFNULL(source_id, -1) != ?",
        (g2f_id,),
    ):
        hy_counts[r["inbred_id"]].add((r["hybrid_name"] or "").upper())
        if r["other_parent_id"]:
            partner_counts[r["inbred_id"]].add(r["other_parent_id"])
        elif r["other_parent_name"]:
            partner_counts[r["inbred_id"]].add(name_key(r["other_parent_name"]))

    founder_keys = {name_key(n) for n in CORE_FOUNDERS}
    for row in conn.execute(
        "SELECT id, canonical_name, germplasm_origin FROM inbreds"
    ).fetchall():
        iid = row["id"]
        rec = by.get(iid, {"patent": [], "pvp": []})
        status, pstat, vstat = classify_protection(
            rec.get("patent") or [],
            rec.get("pvp") or [],
            as_of=AS_OF,
            has_patent_record=bool(rec.get("patent")),
            has_pvp_record=bool(rec.get("pvp")),
            pvp_pending=bool(rec.get("pending")),
            known_public=(
                is_public_origin(row["germplasm_origin"])
                or row["canonical_name"] in founder_keys
            ),
        )
        kids = children.get(iid, set())
        n_prog = sum(1 for c in kids if c in patented)
        desc = descendants(iid)
        n_desc = sum(1 for c in desc if c in patented)
        n_hy = len(hy_counts.get(iid, ()))
        n_pt = len(partner_counts.get(iid, ()))
        n_phy = conn.execute(
            """
            SELECT COUNT(*) FROM hybrids
            WHERE (female_id=? OR male_id=?) AND IFNULL(patent_no,'') != ''
            """,
            (iid, iid),
        ).fetchone()[0]
        conn.execute(
            """
            UPDATE inbreds SET
                protection_status=?, patent_status=?, pvp_status=?,
                n_patented_progeny=?, n_patented_descendants=?,
                n_commercial_hybrids=?, n_hybrid_partners=?, n_patented_hybrids=?
            WHERE id=?
            """,
            (status, pstat, vstat, n_prog, n_desc, n_hy, n_pt, int(n_phy), iid),
        )

    # Experimental G2F genotypes: keep in G, never treat as commercial lines.
    conn.execute(
        """
        UPDATE inbreds SET g2f_context = CASE
            WHEN g2f_typed=1
             AND protection_status IN ('never-protected', 'no-record')
             AND n_commercial_hybrids=0
             AND n_patented_progeny=0
             AND n_patented_descendants=0
            THEN 1 ELSE 0 END
        """
    )

    # completeness
    for row in conn.execute(
        "SELECT id, pedigree_raw, heterotic_group, maturity_raw, germplasm_origin, "
        "n_commercial_hybrids FROM inbreds"
    ):
        bits = [
            1.0 if row["pedigree_raw"] else 0.0,
            1.0 if row["heterotic_group"] else 0.0,
            1.0 if row["maturity_raw"] else 0.0,
            1.0 if row["germplasm_origin"] else 0.0,
            1.0 if row["n_commercial_hybrids"] else 0.0,
        ]
        prot_n = conn.execute(
            "SELECT COUNT(*) n FROM protection WHERE inbred_id=?", (row["id"],)
        ).fetchone()["n"]
        bits.append(1.0 if prot_n else 0.0)
        conn.execute(
            "UPDATE inbreds SET completeness=? WHERE id=?",
            (round(sum(bits) / len(bits), 3), row["id"]),
        )


def _resolve_founder_ids(conn: sqlite3.Connection, names) -> dict:
    found = {}
    for name in names:
        key = name_key(name)
        row = conn.execute("SELECT id FROM inbreds WHERE canonical_name=?", (key,)).fetchone()
        if not row:
            row = conn.execute(
                "SELECT inbred_id AS id FROM aliases WHERE alias_key=?", (key,)
            ).fetchone()
        if row:
            found[row["id"]] = key
    return found


def compute_founder_contrib(conn: sqlite3.Connection) -> None:
    from cornpedia.config import (
        CORE_FOUNDERS,
        CORE_NSS_FOUNDERS,
        CORE_SS_FOUNDERS,
        FOUNDER_NAMES,
        INDUSTRY_FOUNDERS,
        NSS_FOUNDERS,
        SS_FOUNDERS,
    )
    from cornpedia.db import ensure_columns

    ensure_columns(conn)
    founder_ids = _resolve_founder_ids(conn, FOUNDER_NAMES)
    if not founder_ids:
        return
    core_ids = _resolve_founder_ids(conn, CORE_FOUNDERS)
    industry_ids = _resolve_founder_ids(conn, INDUSTRY_FOUNDERS)
    ss_keys = {name_key(n) for n in SS_FOUNDERS}
    nss_keys = {name_key(n) for n in NSS_FOUNDERS}
    core_ss_keys = {name_key(n) for n in CORE_SS_FOUNDERS}
    core_nss_keys = {name_key(n) for n in CORE_NSS_FOUNDERS}
    ss_fids = {fid for fid, key in founder_ids.items() if key in ss_keys}
    nss_fids = {fid for fid, key in founder_ids.items() if key in nss_keys}
    core_ss_fids = {fid for fid, key in core_ids.items() if key in core_ss_keys}
    core_nss_fids = {fid for fid, key in core_ids.items() if key in core_nss_keys}
    edges = defaultdict(list)
    for r in conn.execute(
        "SELECT child_id, parent_id, contribution, role FROM pedigree_edges "
        "WHERE parent_id IS NOT NULL AND role IN "
        "('female','male','recurrent','donor','derived','capture','constituent')"
    ):
        edges[r["child_id"]].append((r["parent_id"], r["contribution"]))
    # Walk through industry founders that still have parents (PHP02 → B14).
    # Parentless industry lines (PHW52) stay terminals so their pool is not lost.
    deep_ids = dict(core_ids)
    for fid, key in industry_ids.items():
        if fid not in edges:
            deep_ids[fid] = key
    conn.execute("DELETE FROM founder_contributions")
    conn.execute("UPDATE inbreds SET ss_frac=NULL, nss_frac=NULL, admixture=NULL")
    for row in conn.execute("SELECT id, pool FROM inbreds WHERE is_stub=0"):
        near = founder_contributions(edges, founder_ids, row["id"])
        deep = founder_contributions(edges, deep_ids, row["id"])
        # Pool fractions: core public from the deep walk + leftover industry blocks.
        ss_frac = sum(v for fid, v in deep.items() if fid in core_ss_fids or fid in ss_fids)
        nss_frac = sum(v for fid, v in deep.items() if fid in core_nss_fids or fid in nss_fids)
        pool = row["pool"]
        if not near and not deep:
            ss_out = nss_out = adm_out = None
        else:
            ss_out = round(float(ss_frac), 4)
            nss_out = round(float(nss_frac), 4)
            adm = opposite_admixture(pool, ss_frac, nss_frac)
            adm_out = None if adm is None else round(float(adm), 4)
        conn.execute(
            "UPDATE inbreds SET ss_frac=?, nss_frac=?, admixture=? WHERE id=?",
            (ss_out, nss_out, adm_out, row["id"]),
        )
        for method, contrib in (("pedigree_path", near), ("deep_public", deep)):
            for fid, val in contrib.items():
                if val < 0.02:
                    continue
                if method == "pedigree_path" and fid not in founder_ids:
                    continue
                if method == "deep_public" and fid not in deep_ids:
                    continue
                conn.execute(
                    "INSERT OR REPLACE INTO founder_contributions "
                    "(inbred_id, founder_id, contribution, method) VALUES (?,?,?,?)",
                    (row["id"], fid, round(float(val), 4), method),
                )


def compute_historical_complement(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM complementarity WHERE method='historical_hybrids'")
    g2f_src = conn.execute("SELECT id FROM sources WHERE code='g2f'").fetchone()
    g2f_id = int(g2f_src["id"]) if g2f_src else -1
    pairs = defaultdict(int)
    for r in conn.execute(
        "SELECT inbred_id, other_parent_id FROM hybrid_links "
        "WHERE other_parent_id IS NOT NULL AND IFNULL(source_id, -1) != ?",
        (g2f_id,),
    ):
        a, b = r["inbred_id"], r["other_parent_id"]
        if a == b:
            continue
        pairs[(a, b)] += 1
    het = {r["id"]: r["heterotic_primary"] for r in conn.execute(
        "SELECT id, heterotic_primary FROM inbreds"
    )}
    for (a, b), n in pairs.items():
        ha, hb = het.get(a), het.get(b)
        bonus = 0.15 if ha and hb and ha != hb else 0.0
        score = math.log1p(n) + bonus
        conn.execute(
            """
            INSERT OR REPLACE INTO complementarity (
                inbred_id, partner_id, historical_hybrids, score, method
            ) VALUES (?,?,?,?, 'historical_hybrids')
            """,
            (a, b, n, round(score, 4)),
        )


def ingest_cached_patent_traits(conn: sqlite3.Connection, src: int) -> int:
    if not PATENT_CACHE.exists():
        return 0
    by_number = {}
    for r in conn.execute(
        "SELECT id, inbred_id, hybrid_id, number FROM protection WHERE kind='patent' AND number IS NOT NULL"
    ):
        digits = "".join(ch for ch in str(r["number"]) if ch.isdigit())
        by_number[digits] = r
    n = 0
    for path in sorted(PATENT_CACHE.glob("*.html")):
        digits = "".join(ch for ch in path.stem if ch.isdigit())
        rec = by_number.get(digits)
        if rec is None:
            continue
        html = path.read_text(errors="replace")
        subject = None
        if rec["inbred_id"]:
            row = conn.execute("SELECT display_name FROM inbreds WHERE id=?", (rec["inbred_id"],)).fetchone()
            subject = row["display_name"] if row else None
        traits = extract_traits_from_html(html, subject)
        for claim in extract_claims(html_to_text(html)):
            conn.execute(
                """
                INSERT INTO claims (inbred_id, hybrid_id, text, kind)
                VALUES (?,?,?, 'patent_claim')
                """,
                (rec["inbred_id"], rec["hybrid_id"], claim),
            )
        for t in traits:
            conn.execute(
                """
                INSERT INTO traits (
                    inbred_id, hybrid_id, trait_code, trait_name, value_num, value_text,
                    unit, category, excerpt, confidence, source_kind, source_ref, source_id
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    rec["inbred_id"], rec["hybrid_id"], t["trait_code"], t["trait_name"],
                    t["value_num"], t["value_text"], t["unit"], t["category"],
                    t.get("excerpt"), t.get("confidence"), "utility_patent",
                    "US{}".format(digits), src,
                ),
            )
            n += 1
    return n


def seed_maturity_traits(conn: sqlite3.Connection, src: int) -> int:
    n = 0
    for r in conn.execute(
        "SELECT id, maturity_rm, maturity_raw FROM inbreds WHERE maturity_rm IS NOT NULL"
    ):
        conn.execute(
            """
            INSERT INTO traits (
                inbred_id, trait_code, trait_name, value_num, value_text, unit, category,
                source_kind, source_ref, confidence, source_id
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                r["id"], "relative_maturity", "Relative maturity", r["maturity_rm"],
                r["maturity_raw"], "RM", "phenology", "seed_sheet", "Maturity", 0.9, src,
            ),
        )
        n += 1
    return n


def seed_demo_predictions(conn: sqlite3.Connection) -> None:
    """Illustrative G×E layer so the map and recommender have numbers.

    Predictions are synthetic, seeded from pedigree complementarity + RM,
    and labeled as such. They are not official recommendations.
    """
    import random

    from cornpedia.viz.map import belt_counties

    counties = belt_counties()
    if not counties:
        return
    # Prefer real pairs that already have historical hybrids
    pairs = conn.execute(
        """
        SELECT c.inbred_id, c.partner_id, c.historical_hybrids,
               a.display_name an, b.display_name bn,
               a.maturity_rm arm, b.maturity_rm brm
        FROM complementarity c
        JOIN inbreds a ON a.id = c.inbred_id
        JOIN inbreds b ON b.id = c.partner_id
        WHERE c.method='historical_hybrids' AND c.historical_hybrids >= 2
          AND IFNULL(a.g2f_context, 0)=0 AND IFNULL(b.g2f_context, 0)=0
        ORDER BY c.historical_hybrids DESC
        LIMIT 12
        """
    ).fetchall()
    if not pairs:
        return
    as_of = AS_OF.isoformat()
    conn.execute("DELETE FROM predictions")
    for p in pairs:
        base = 185 + 4 * math.log1p(p["historical_hybrids"])
        rm = None
        if p["arm"] and p["brm"]:
            rm = 0.5 * (p["arm"] + p["brm"])
        for fips, name in counties:
            # crude lat-band via FIPS state
            st = fips[:2]
            adj = {"19": 10, "17": 8, "18": 5, "31": 4, "27": 1, "55": -1,
                   "29": 3, "39": 2, "46": -3, "20": 2, "38": -8, "26": -2}.get(st, 0)
            if rm:
                if st in {"27", "55", "46", "38", "26"}:
                    adj += max(0, (105 - rm) * 0.18)
                if st in {"20", "29", "31"}:
                    adj += max(0, (rm - 108) * 0.14)
            # stable county texture so the belt reads like a surface, not speckles
            crng = random.Random(int(fips) + 73)
            noise = crng.uniform(-9, 9)
            yld = round(base + adj + noise, 1)
            conn.execute(
                """
                INSERT INTO predictions (
                    female_id, male_id, env_key, env_name, trait, predicted_value,
                    unit, confidence, method, as_of
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    p["inbred_id"], p["partner_id"], fips, name, "yield",
                    yld, "bu/ac", 0.35, "illustrative_gxe_v0", as_of,
                ),
            )


def seed_phg_demo(conn: sqlite3.Connection) -> None:
    """PHG-style complementarity scores for lines that already have partners."""
    import random

    rng = random.Random(17)
    rows = conn.execute(
        """
        SELECT c.inbred_id, c.partner_id, c.historical_hybrids, c.score,
               a.heterotic_primary ha, b.heterotic_primary hb
        FROM complementarity c
        JOIN inbreds a ON a.id=c.inbred_id
        JOIN inbreds b ON b.id=c.partner_id
        WHERE c.method='historical_hybrids'
        """
    ).fetchall()
    for r in rows:
        het_div = 1.0 if r["ha"] and r["hb"] and r["ha"] != r["hb"] else 0.35
        geno = min(0.95, 0.45 + 0.08 * math.log1p(r["historical_hybrids"]) + 0.25 * het_div + rng.uniform(-0.05, 0.05))
        exp_het = round(geno * 0.92, 3)
        dom = round(geno * het_div, 3)
        pred = 180 + 25 * geno + 3 * math.log1p(r["historical_hybrids"])
        score = 0.45 * geno + 0.25 * (1 if r["historical_hybrids"] else 0) + 0.30 * (pred / 250.0)
        conn.execute(
            """
            INSERT OR REPLACE INTO complementarity (
                inbred_id, partner_id, historical_hybrids, genomic_complement,
                expected_het, dominance_potential, predicted_yield, score, method
            ) VALUES (?,?,?,?,?,?,?,?, 'phg_demo')
            """,
            (
                r["inbred_id"], r["partner_id"], r["historical_hybrids"],
                round(geno, 3), exp_het, dom, round(pred, 1), round(score, 4),
            ),
        )


def build(db_path: Optional[Path] = None, seed_path: Optional[Path] = None) -> Path:
    db_path = Path(db_path or DB_PATH)
    seed_path = Path(seed_path or SEED_XLSX)
    if db_path.exists():
        db_path.unlink()
    for side in (str(db_path) + "-wal", str(db_path) + "-shm"):
        p = Path(side)
        if p.exists():
            p.unlink()

    conn = connect(db_path)
    init_schema(conn)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    src_sheet = upsert_source(
        conn, "seed_sheet", "User Maize_PF workbook (CPIS-style field corn extract)",
        retrieved_at=now,
        notes="Primary seed: Combined PVP-Patent Inbreds + Patent Hybrids + Patent Synthetics.",
    )
    src_ams = upsert_source(
        conn, "ams_pvp", "USDA-AMS PVP Application Status Report",
        url="https://www.ams.usda.gov/services/plant-variety-protection/application-status",
        retrieved_at="2026-06-03",
        notes="Field corn only. Sweet corn and popcorn excluded.",
    )
    src_found = upsert_source(
        conn, "public_founders", "Public founder catalog (GRIN / literature pedigrees)",
        retrieved_at=now,
    )
    src_pat = upsert_source(
        conn, "uspto_fpo", "USPTO utility patents via FreePatentsOnline full text",
        url="https://www.freepatentsonline.com/",
        retrieved_at=now,
        notes="Quantitative traits parsed from inbred/hybrid utility patents.",
    )
    src_cpis = upsert_source(
        conn, "cpis_export", "CPIS user export (data/imports/cpis)",
        url="https://cornpatentinfo.com/",
        retrieved_at=now,
        notes="Optional. Drop CPIS CSV/XLSX exports here. Logged-in Chrome is not automated unless macOS grants control.",
    )
    src_g2f = upsert_source(
        conn, "g2f", "Genomes to Fields public phenotype + PHG genotype key",
        url="https://www.genomes2fields.org/resources/",
        retrieved_at=now,
        notes="Phenotype CSVs 2014/2018/2020/2021/2023. Typed flag from key_inbreds_G2F_2014-2023. 437k VCF not vendored.",
    )
    upsert_source(
        conn, "cpis_public", "CPIS public pages (definitions / what's new)",
        url="https://cornpatentinfo.com/",
        retrieved_at=now,
        notes="Public pages only unless a user export or granted Chrome automation is available.",
    )
    upsert_source(
        conn, "grin", "USDA GRIN-Global / NPGS (when available)",
        url="https://npgsweb.ars-grin.gov/gringlobal/search",
        notes="Live GRIN was unavailable (HTTP 503) during the initial build; PI numbers stored as aliases.",
    )
    upsert_source(
        conn, "maizegdb", "MaizeGDB public pedigree / stock records",
        url="https://www.maizegdb.org/",
        notes="Live site was Cloudflare-protected during the initial build.",
    )

    cat = Catalog(conn)
    print("Loading seed workbook…")
    inbreds_df = _load_inbred_sheet(seed_path)
    hybrids_df = _load_hybrid_sheet(seed_path)
    ingest_seed_inbreds(cat, inbreds_df, src_sheet)
    conn.commit()
    print("  inbreds", table_count(conn, "inbreds"), "protection", table_count(conn, "protection"))
    ingest_patent_hybrids(cat, hybrids_df, src_sheet)
    conn.commit()
    print("  hybrids", table_count(conn, "hybrids"))

    print("Merging AMS field-corn PVP report…")
    added, matched = ingest_ams_pvp(cat, AMS_PVP_FIELD_CSV, src_ams)
    conn.commit()
    print("  AMS new inbreds", added, "matched", matched)

    print("Ensuring public founders…")
    ingest_founders(cat, src_found)
    conn.commit()

    print("Importing CPIS exports if present…")
    n_cpis = ingest_cpis_exports(cat, src_cpis)
    conn.commit()
    print("  CPIS export rows", n_cpis)

    print("Ingesting G2F phenotypes + genotyped-inbred key…")
    g2f_stats = ingest_g2f(cat, src_g2f)
    conn.commit()
    print("  G2F typed", g2f_stats.get("typed"), "plots", g2f_stats.get("plots"))

    print("Assigning SS/NSS pools (female=SS, male=NSS)…")
    assign_pools(conn)
    conn.commit()

    print("Parsing pedigrees…")
    parse_all_pedigrees(cat, src_sheet)
    conn.commit()

    print("Applying curated Pioneer-capture pedigrees…")
    src_cap = upsert_source(
        conn, "industry_captures",
        "Curated Pioneer-hybrid capture pedigrees (female-of-PXXXX Selection; P3737 self)",
        retrieved_at=now,
        notes=(
            "PXXXX Selection = female of that Pioneer hybrid as a direct parent. "
            "P3737 / P3737 Selection = self of the hybrid (½ PHG29 + ½ PHG47). "
            "P3751 = PHP02 × PHG47. "
            "P3535 = Mo17 × Oh43; LH123 = LH123HT = self of P3535. "
            "LH51 ≈ Mo17; LH38 ≈ Oh43; H99 ≈ Oh43; LH59 ≈ ¾ Mo17 + ¼ H99. "
            "Tropical: PA2121, M37AZ-25, BA208, M3ZN-1, PZ7012 (=P2Z0012). G39 = PHG39."
        ),
    )
    n_cap = apply_captures(conn, src_cap)
    conn.commit()
    print("  capture / rematch edges", n_cap)

    print("Computing status + progeny/hybrid metrics…")
    compute_status_and_metrics(conn)
    compute_founder_contrib(conn)
    print("Imputing pool / founder blood from pedigree relatives…")
    imp = impute_from_kinship(conn)
    print("  imputed pool", imp.get("pool"), "het", imp.get("het"), "founder", imp.get("founder"))
    compute_historical_complement(conn)
    conn.commit()

    print("Loading quantitative traits…")
    n_rm = seed_maturity_traits(conn, src_sheet)
    n_pat = ingest_cached_patent_traits(conn, src_pat)
    print("  maturity traits", n_rm, "patent-extracted traits", n_pat)

    print("Seeding illustrative G×E + PHG demo layers…")
    seed_demo_predictions(conn)
    seed_phg_demo(conn)
    conn.commit()

    rebuild_fts(conn)
    set_meta(conn, "as_of", AS_OF.isoformat())
    set_meta(conn, "built_at", now)
    set_meta(conn, "version", "0.1.0")
    set_meta(conn, "crop_scope", "field_corn")
    conn.execute(
        """
        INSERT INTO snapshots (version, created_at, n_inbreds, n_hybrids, n_traits, notes)
        VALUES (?,?,?,?,?,?)
        """,
        (
            "0.1.0", now, table_count(conn, "inbreds"), table_count(conn, "hybrids"),
            table_count(conn, "traits"),
            "Seed workbook + AMS field-corn PVP + patent trait cache + illustrative GxE.",
        ),
    )
    conn.commit()
    print(
        "Done.",
        "inbreds=", table_count(conn, "inbreds"),
        "hybrids=", table_count(conn, "hybrids"),
        "links=", table_count(conn, "hybrid_links"),
        "edges=", table_count(conn, "pedigree_edges"),
        "traits=", table_count(conn, "traits"),
        "predictions=", table_count(conn, "predictions"),
    )
    conn.close()
    return db_path


if __name__ == "__main__":
    build()
