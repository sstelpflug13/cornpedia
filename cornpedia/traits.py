"""Quantitative trait lexicon and extraction from utility-patent / PVP text.

Covers agronomic performance (yield, moisture, lodging, snap), phenology
(flowering, GDU, ERM), morphology (height, kernel rows, tassel branches),
test weight, and disease / insect ratings commonly published in maize
inbred patents and PVP Exhibit C descriptions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple

from cornpedia.names import clean_text


@dataclass(frozen=True)
class TraitSpec:
    code: str
    name: str
    category: str
    unit: Optional[str]
    aliases: Tuple[str, ...]


# Order matters: longer / more specific aliases first when compiling.
TRAIT_SPECS: Tuple[TraitSpec, ...] = (
    TraitSpec("yield", "Yield", "agronomic", "bu/ac", (
        "yield (bu/acre)", "yield (bu/ac)", "grain yield", "bushels per acre",
        "yld", "yield",
    )),
    TraitSpec("moisture", "Harvest moisture", "agronomic", "%", (
        "harvest moisture", "grain moisture", "moisture %", "mst", "mois", "moisture",
    )),
    TraitSpec("test_weight", "Test weight", "agronomic", "lb/bu", (
        "test weight (lb/bu)", "test wt", "test weight", "twt",
    )),
    TraitSpec("root_lodging", "Root lodging", "agronomic", "%", (
        "root lodging %", "root lodge", "root lodged", "root lodging",
        "rtl", "rtdlg", "root lodg",
    )),
    TraitSpec("stalk_lodging", "Stalk lodging", "agronomic", "%", (
        "stalk lodging %", "stalk lodge", "stalk lodged", "stalk lodging",
        "stl", "stkldg", "stalk lodg",
    )),
    TraitSpec("brittle_snap", "Brittle snap", "agronomic", "%", (
        "brittle snap", "brittle-snap", "brittleness", "brt", "brittle",
    )),
    TraitSpec("green_snap", "Green snap", "agronomic", "%", (
        "green snap", "green-snap", "gst",
    )),
    TraitSpec("dropped_ears", "Dropped ears", "agronomic", "%", (
        "dropped ears", "ear drop", "dropped ear",
    )),
    TraitSpec("stay_green", "Stay green", "agronomic", "score", (
        "stay green", "staygreen", "stay-green",
    )),
    TraitSpec("barren_plants", "Barren plants", "agronomic", "%", (
        "barren plants", "barrenness", "barren",
    )),
    TraitSpec("days_to_pollen", "Days to 50% pollen shed", "phenology", "days", (
        "days to 50% pollen", "days to pollen shed", "days to shed",
        "days to pollen", "pollen shed",
    )),
    TraitSpec("days_to_silk", "Days to 50% silk", "phenology", "days", (
        "days to 50% silk", "days to silking", "days to silk",
    )),
    TraitSpec("gdu_pollen", "GDU to pollen shed", "phenology", "GDU", (
        "gdus to shed", "gdu to shed", "gdu to pollen", "heat units to shed",
        "growing degree units to shed",
    )),
    TraitSpec("gdu_silk", "GDU to silk", "phenology", "GDU", (
        "gdus to silk", "gdu to silk", "heat units to silk",
    )),
    TraitSpec("erm", "Effective relative maturity", "phenology", "RM", (
        "effective relative maturity", "effective rm", "erm",
    )),
    TraitSpec("relative_maturity", "Relative maturity", "phenology", "RM", (
        "relative maturity", "crm", "rm",
    )),
    TraitSpec("plant_height", "Plant height", "morphology", "cm", (
        "plant height (cm.)", "plant height (cm)", "plant ht", "plant height",
        "pltht",
    )),
    TraitSpec("ear_height", "Ear height", "morphology", "cm", (
        "ear height (cm.)", "ear height (cm)", "ear ht", "ear height", "earht",
    )),
    TraitSpec("ear_length", "Ear length", "morphology", "cm", (
        "ear length (cm)", "ear-length", "ear length",
    )),
    TraitSpec("ear_diameter", "Ear diameter", "morphology", "cm", (
        "ear diameter", "ear-diameter",
    )),
    TraitSpec("kernel_rows", "Kernel row number", "morphology", "count", (
        "number of kernel rows", "kernel row number", "kernel rows",
        "rows of kernels", "krn",
    )),
    TraitSpec("kernels_per_row", "Kernels per row", "morphology", "count", (
        "kernels per row", "kernel number per row",
    )),
    TraitSpec("tassel_branches", "Tassel branch number", "morphology", "count", (
        "tassel branch number", "primary tassel branches",
        "tassel branches", "number of tassel branches",
    )),
    TraitSpec("ears_per_stalk", "Ears per stalk", "morphology", "count", (
        "ears per stalk", "ear-number per stalk", "ears/plant",
        "average number of ears per stalk",
    )),
    TraitSpec("tillers_per_plant", "Tillers per plant", "morphology", "count", (
        "average number of tillers per plant", "tillers per plant", "tiller",
    )),
    TraitSpec("internode_length", "Top ear internode length", "morphology", "cm", (
        "length of top ear internode", "top ear internode", "internode length",
    )),
    TraitSpec("cob_diameter", "Cob diameter", "morphology", "cm", (
        "cob diameter", "cob diam",
    )),
    TraitSpec("drydown_score", "Drydown score (1–9)", "agronomic", "score", (
        "drydown", "d/d", "dry down",
    )),
    # Pioneer / DeKalb table codes (keep as aliases of the unified columns)
    TraitSpec("plant_height", "Plant height", "morphology", "cm", (
        "plant height (to tassel tip)", "pltht", "pht", "plant ht",
    )),
    TraitSpec("ear_height", "Ear height", "morphology", "cm", (
        "ear height (to base of top ear node)", "earht", "eht",
    )),
    TraitSpec("gdu_pollen", "GDU to pollen shed", "phenology", "GDU", (
        "gdushd", "gdu shd", "gdu to shed",
    )),
    TraitSpec("gdu_silk", "GDU to silk", "phenology", "GDU", (
        "gduslk", "gdu slk",
    )),
    TraitSpec("yield", "Yield", "agronomic", "bu/ac", (
        "yield bu/a", "yield bu/ac", "yld",
    )),
    TraitSpec("moisture", "Harvest moisture", "agronomic", "%", (
        "harvest moisture", "mst",
    )),
    TraitSpec("stalk_lodging", "Stalk lodging", "agronomic", "%", (
        "stkldg", "stlpcn", "stllpn",
    )),
    TraitSpec("root_lodging", "Root lodging", "agronomic", "%", (
        "rtldg", "rtl",
    )),
    TraitSpec("brittle_snap", "Brittle snap", "agronomic", "%", (
        "brtstk", "brittle stalk",
    )),
    TraitSpec("test_weight", "Test weight", "agronomic", "lb/bu", (
        "tstwt", "twt",
    )),
    TraitSpec("tassel_branches", "Tassel branch number", "morphology", "count", (
        "tasbls", "tasbrn", "primary tassel branches",
    )),
    TraitSpec("kernel_rows", "Kernel row number", "morphology", "count", (
        "number of kernel rows", "kerrow", "krn",
    )),
    TraitSpec("barren_plants", "Barren plants", "agronomic", "%", (
        "barplt", "barren plants",
    )),
    TraitSpec("dropped_ears", "Dropped ears", "agronomic", "%", (
        "dropear", "dropped ears",
    )),
    TraitSpec("stay_green", "Stay green", "agronomic", "score", (
        "staygrn", "stay green",
    )),
    TraitSpec("goss_wilt", "Goss's wilt", "disease", "score", (
        "goswlt", "goss's wilt", "goss wilt",
    )),
    TraitSpec("slb", "Southern leaf blight", "disease", "score", (
        "slfblt", "southern leaf blight",
    )),
    TraitSpec("head_smut", "Head smut", "disease", "score", (
        "hdsmt", "head smut",
    )),
    TraitSpec("stewarts_wilt", "Stewart's wilt", "disease", "score", (
        "stwwlt", "stewart's wilt",
    )),
    # Disease / pathogen ratings (typically 1–9 or % infection).
    TraitSpec("nlb", "Northern leaf blight (Exserohilum turcicum)", "disease", "score", (
        "northern leaf blight", "exserohilum turcicum", "helminthosporium turcicum",
        "nclb", "nlb", "ht1",
    )),
    TraitSpec("slb", "Southern leaf blight (Bipolaris maydis)", "disease", "score", (
        "southern leaf blight", "bipolaris maydis", "helminthosporium maydis", "slb",
    )),
    TraitSpec("gls", "Gray leaf spot (Cercospora zeae-maydis)", "disease", "score", (
        "gray leaf spot", "grey leaf spot", "cercospora zeae", "gls", "cz",
    )),
    TraitSpec("common_rust", "Common rust (Puccinia sorghi)", "disease", "score", (
        "common rust", "puccinia sorghi",
    )),
    TraitSpec("southern_rust", "Southern rust (Puccinia polysora)", "disease", "score", (
        "southern rust", "puccinia polysora",
    )),
    TraitSpec("goss_wilt", "Goss's wilt (Clavibacter / Corynebacterium nebraskense)", "disease", "score", (
        "goss's wilt", "goss wilt", "clavibacter", "corynebacterium nebraskense", "cn",
    )),
    TraitSpec("anthracnose", "Anthracnose stalk rot (Colletotrichum graminicola)", "disease", "score", (
        "anthracnose stalk rot", "anthracnose", "colletotrichum graminicola", "cg",
    )),
    TraitSpec("diplodia", "Diplodia ear/stalk rot", "disease", "score", (
        "diplodia", "stenocarpella",
    )),
    TraitSpec("fusarium_ear_rot", "Fusarium ear rot", "disease", "score", (
        "fusarium ear rot", "fusarium", "gibberella",
    )),
    TraitSpec("ear_rot", "Ear rot", "disease", "%", (
        "ear rot rating", "ear rot",
    )),
    TraitSpec("stewarts_wilt", "Stewart's wilt", "disease", "score", (
        "stewart's wilt", "stewarts wilt", "pantoea stewartii",
    )),
    TraitSpec("mdmv", "Maize dwarf mosaic virus", "disease", "score", (
        "maize dwarf mosaic", "mdmv",
    )),
    TraitSpec("cln", "Corn lethal necrosis", "disease", "score", (
        "corn lethal necrosis", "cln",
    )),
    TraitSpec("eyespot", "Eyespot (Kabatiella / Aureobasidium)", "disease", "score", (
        "eyespot", "kabatiella",
    )),
    TraitSpec("head_smut", "Head smut", "disease", "score", (
        "head smut", "sphacelotheca",
    )),
    TraitSpec("common_smut", "Common smut (Ustilago maydis)", "disease", "score", (
        "common smut", "ustilago maydis", "boil smut",
    )),
    TraitSpec("swcb", "Southwestern corn borer girdling", "insect", "%", (
        "southwestern corn borer", "diatraea grandiosella", "dgg",
    )),
    TraitSpec("rootworm", "Corn rootworm injury", "insect", "score", (
        "diabrotica", "rootworm", "dsp",
    )),
    TraitSpec("ecb", "European corn borer", "insect", "score", (
        "european corn borer", "ostrinia nubilalis", "ecb",
    )),
    # PVP Exhibit C morphology that is not the same measurement as the
    # unified patent columns — keep these as their own codes.
    TraitSpec("leaf_width", "Ear-node leaf width", "morphology", "cm", (
        "width of ear node leaf", "leaf width",
    )),
    TraitSpec("leaf_length", "Ear-node leaf length", "morphology", "cm", (
        "length of ear node leaf", "leaf length",
    )),
    TraitSpec("tassel_length", "Tassel length", "morphology", "cm", (
        "tassel length",
    )),
    TraitSpec("tassel_peduncle_length", "Tassel peduncle length", "morphology", "cm", (
        "tassel peduncle length", "peduncle length",
    )),
    TraitSpec("husk_extension", "Husk extension", "morphology", "cm", (
        "husk extension",
    )),
    TraitSpec("husk_leaf_length", "Husk leaf length", "morphology", "cm", (
        "husk leaf length",
    )),
    TraitSpec("ear_weight", "Ear weight", "morphology", "g", (
        "ear weight", "ear wt",
    )),
    TraitSpec("shank_length", "Shank length", "morphology", "cm", (
        "shank length",
    )),
    TraitSpec("kernel_length", "Kernel length", "morphology", "mm", (
        "kernel length",
    )),
    TraitSpec("kernel_width", "Kernel width", "morphology", "mm", (
        "kernel width",
    )),
    TraitSpec("kernel_thickness", "Kernel thickness", "morphology", "mm", (
        "kernel thickness",
    )),
    TraitSpec("kernel_weight_100", "Weight per 100 kernels", "morphology", "g", (
        "weight per 100 kernels", "kernel wt", "100 kernels",
    )),
    TraitSpec("tassel_spike_length", "Tassel central-spike length", "morphology", "cm", (
        "tassel central spike", "central spike length",
    )),
)

_NUM = r"[-+]?(?:\d+\.\d+|\d+)"

_PLAUSIBLE = {
    "yield": (20, 400),
    "moisture": (8, 46),
    "test_weight": (40, 70),
    "root_lodging": (0, 100),
    "stalk_lodging": (0, 100),
    "brittle_snap": (0, 80),
    "green_snap": (0, 80),
    "plant_height": (40, 400),
    "ear_height": (15, 250),
    "ear_length": (5, 40),
    "ear_diameter": (2, 12),
    "kernel_rows": (8, 28),
    "kernels_per_row": (8, 50),
    "tassel_branches": (0, 30),
    "gdu_pollen": (600, 2200),
    "gdu_silk": (600, 2200),
    "days_to_pollen": (40, 110),
    "days_to_silk": (40, 110),
    "relative_maturity": (70, 130),
    "internode_length": (4, 40),
    "tillers_per_plant": (0, 5),
    "ears_per_stalk": (0.5, 4),
    "leaf_width": (3, 20),
    "leaf_length": (30, 140),
    "tassel_length": (15, 80),
    "tassel_peduncle_length": (2, 30),
    "tassel_spike_length": (4, 40),
    "husk_extension": (0, 20),
    "husk_leaf_length": (2, 50),
    "ear_weight": (40, 500),
    "shank_length": (1, 30),
    "kernel_length": (6, 18),
    "kernel_width": (4, 14),
    "kernel_thickness": (3, 10),
    "kernel_weight_100": (15, 400),
    "cob_diameter": (1.2, 45),
}


def _plausible(code: str, val: float) -> bool:
    if val != val:  # NaN
        return False
    bounds = _PLAUSIBLE.get(code)
    if not bounds:
        return True
    lo, hi = bounds
    return lo <= float(val) <= hi


def _alias_regex(alias: str) -> str:
    return r"\s+".join(re.escape(part) for part in alias.split())


def extract_traits_from_text(
    text: str,
    subject_name: Optional[str] = None,
) -> List[dict]:
    """Pull numeric trait observations from patent / PVP prose and tables."""
    if not text:
        return []
    compact = re.sub(r"[ \t]+", " ", text)
    compact = re.sub(r"\n+", "\n", compact)
    found: List[dict] = []
    seen = set()

    for spec in TRAIT_SPECS:
        for alias in spec.aliases:
            if len(alias) < 3:
                continue
            pat = re.compile(
                r"(?i)(?P<label>" + _alias_regex(alias) + r")"
                r"(?:\s*(?:\(|\[)[^)\]]{0,40}(?:\)|\]))?"
                r"[\s:=\-–]+"
                r"(?P<val>" + _NUM + r")"
                r"(?:\s*(?P<unit>%|cm|in|bu/ac|bu/acre|lb/bu|gdu|days?))?",
            )
            for m in pat.finditer(compact):
                try:
                    val = float(m.group("val"))
                except ValueError:
                    continue
                if not _plausible(spec.code, val):
                    continue
                excerpt_probe = compact[max(0, m.start() - 40): min(len(compact), m.end() + 40)]
                if re.search(
                    r"(?i)stdev|std\.?\s*dev|number sampled|location/reps|sample size|56#",
                    excerpt_probe,
                ):
                    continue
                key = (spec.code, round(val, 4), m.group("label").lower())
                if key in seen:
                    continue
                seen.add(key)
                start = max(0, m.start() - 60)
                end = min(len(compact), m.end() + 60)
                excerpt = compact[start:end].replace("\n", " ").strip()
                unit = (m.group("unit") or spec.unit or "").lower() or spec.unit
                found.append(
                    {
                        "trait_code": spec.code,
                        "trait_name": spec.name,
                        "value_num": val,
                        "value_text": m.group("val"),
                        "unit": unit,
                        "category": spec.category,
                        "comparator": None,
                        "excerpt": excerpt[:400],
                        "confidence": 0.72 if len(alias) > 4 else 0.55,
                    }
                )

    if _looks_like_pvp_exhibit(compact):
        named = _extract_pvp_value_first(compact)
        cols = _extract_pvp_st470_columns(compact)
        named_codes = {r["trait_code"] for r in named}
        cols = [r for r in cols if r["trait_code"] not in named_codes]
        return _dedupe_traits(named + cols)
    found.extend(_extract_table_block(compact, subject_name))
    return _dedupe_traits(found)


def _looks_like_pvp_exhibit(text: str) -> bool:
    blob = text.lower()
    return (
        "exhibit c" in blob
        or "application variety data" in blob
        or "applicationvariety data" in blob
        or "st-470-28" in blob
    )


# PVP Exhibit C prints "256.3 cm Plant Height" (value, then label). First
# hit of each label is the application variety; the comparison follows.
_PVP_VALUE_FIRST: Tuple[Tuple[str, str, str], ...] = (
    (r"plant\s*height", "plant_height", "cm"),
    (r"ear\s*height", "ear_height", "cm"),
    (r"(?:length\s+of\s+)?top\s*ear\s*internode", "internode_length", "cm"),
    (r"width\s*(?:of\s+)?ear\s*node\s*leaf", "leaf_width", "cm"),
    (r"leaf\s*width", "leaf_width", "cm"),
    (r"length\s*(?:of\s+)?ear\s*node\s*leaf", "leaf_length", "cm"),
    (r"leaf\s*length", "leaf_length", "cm"),
    (r"number\s+of\s+primary\s*lateral\s*branches", "tassel_branches", "count"),
    (r"no\.?\s*tassel\s*branches", "tassel_branches", "count"),
    (r"tassel\s*peduncle\s*length", "tassel_peduncle_length", "cm"),
    (r"tassel\s*length", "tassel_length", "cm"),
    (r"husk\s*extension", "husk_extension", "cm"),
    (r"husk\s*leaf\s*length", "husk_leaf_length", "cm"),
    (r"ear\s*length", "ear_length", "cm"),
    (r"ear\s*diameter", "ear_diameter", "cm"),
    (r"ear\s*weight|ear\s*wt\.?", "ear_weight", "g"),
    (r"number\s+of\s+kernel\s*rows|no\.?\s*kernel\s*rows", "kernel_rows", "count"),
    (r"number\s+of\s+kernels\s*per\s*row|no\.?\s*kernels\s*per\s*row", "kernels_per_row", "count"),
    (r"shank\s*length", "shank_length", "cm"),
    (r"kernel\s*length", "kernel_length", "mm"),
    (r"kernel\s*width", "kernel_width", "mm"),
    (r"kernel\s*thickness", "kernel_thickness", "mm"),
    (r"weight\s*per\s*100\s*kernels|100\s*kernels", "kernel_weight_100", "g"),
    (r"cob\s*diameter", "cob_diameter", "cm"),
)


def _extract_pvp_value_first(text: str) -> List[dict]:
    """Parse USDA ST-470-28 Exhibit C 'value unit Label sd n' rows."""
    if not text:
        return []
    # Split glued tokens from PDF extractors: "mmEar", "cmWidthof", "totasseltip".
    blob = re.sub(r"(?<=\d)(?=[A-Za-z])", " ", text)
    blob = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", blob)
    blob = re.sub(r"(?<=[a-zA-Z])(?=\d)", " ", blob)
    blob = re.sub(r"[ \t]+", " ", blob)
    spec_by_code = {s.code: s for s in TRAIT_SPECS}
    seen_codes = set()
    out: List[dict] = []
    for label, code, unit in _PVP_VALUE_FIRST:
        if code in seen_codes:
            continue
        pat = re.compile(
            r"(?i)(?P<val>" + _NUM + r")\s*(?P<unit>cm|mm|gm|g)?"
            r"\s+(?:" + label + r")",
        )
        m = pat.search(blob)
        if not m:
            continue
        around = blob[max(0, m.start() - 40): min(len(blob), m.end() + 20)].lower()
        if "eg." in around or "example" in around or "+/-" in around or "±" in around:
            continue
        try:
            val = float(m.group("val"))
        except ValueError:
            continue
        got_unit = (m.group("unit") or unit or "").lower()
        if got_unit == "gm":
            got_unit = "g"
        if got_unit == "mm" and unit == "cm":
            val = val / 10.0
            got_unit = "cm"
        if not _plausible(code, val):
            continue
        spec = spec_by_code.get(code)
        seen_codes.add(code)
        out.append(
            {
                "trait_code": code,
                "trait_name": spec.name if spec else code,
                "value_num": val,
                "value_text": m.group("val"),
                "unit": got_unit or (spec.unit if spec else unit),
                "category": spec.category if spec else "morphology",
                "comparator": None,
                "excerpt": m.group(0).replace("\n", " ")[:400],
                "confidence": 0.86,
            }
        )
    return out


def extract_traits_from_pdf(path, subject_name: Optional[str] = None) -> List[dict]:
    """Extract unified + unique traits from a utility-patent or PVP PDF."""
    text = _pdf_to_text(path)
    if not text or len(text) < 80:
        return []
    return extract_traits_from_text(text, subject_name)


def _pdf_to_text(path) -> str:
    """Prefer pdfplumber (keeps Exhibit C columns); fall back to pypdf."""
    try:
        import pdfplumber
        with pdfplumber.open(str(path)) as doc:
            parts = [(page.extract_text() or "") for page in doc.pages]
        text = "\n".join(parts)
        if len(text) >= 80:
            return text
    except Exception:
        pass
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception:
        return ""


# ST-470-28a Exhibit C quantitative rows, application-variety first.
# Two lengths: 21 includes central-spike; 20 omits an empty spike field.
_ST470_21 = (
    "plant_height", "ear_height", "internode_length",
    "leaf_width", "leaf_length",
    "tassel_branches", "tassel_length", "tassel_peduncle_length", "tassel_spike_length",
    "husk_extension", "husk_leaf_length",
    "ear_length", "ear_diameter", "ear_weight",
    "kernel_rows", "kernels_per_row", "shank_length",
    "kernel_length", "kernel_width", "kernel_weight_100", "cob_diameter",
)
_ST470_20 = tuple(c for c in _ST470_21 if c != "tassel_spike_length")
_MM_CODES = {"ear_diameter", "cob_diameter", "kernel_length", "kernel_width", "kernel_thickness"}

_TRIPLE_LINE = re.compile(
    r"(?i)^\s*"
    r"(?P<a>" + _NUM + r")\s+(?P<asd>" + _NUM + r")\s+(?P<an>\d{1,3})\s+"
    r"(?P<b>" + _NUM + r")\s+(?P<bsd>" + _NUM + r")\s+(?P<bn>\d{1,3})\s*$"
)


def _extract_pvp_st470_columns(text: str) -> List[dict]:
    """Map two-column ST-470-28a 'mean sd n  mean sd n' blocks to trait codes."""
    if not text:
        return []
    means: List[float] = []
    for raw in text.splitlines():
        ln = re.sub(r"[ \t]+", " ", raw).strip()
        m = _TRIPLE_LINE.match(ln)
        if not m:
            continue
        try:
            val = float(m.group("a"))
            n = int(m.group("an"))
        except ValueError:
            continue
        if n < 5 or n > 80:
            continue
        means.append(val)
    if len(means) == 21:
        order = _ST470_21
    elif len(means) == 20:
        order = _ST470_20
    else:
        return []
    spec_by_code = {s.code: s for s in TRAIT_SPECS}
    out: List[dict] = []
    for code, val in zip(order, means):
        unit = spec_by_code[code].unit if code in spec_by_code else None
        use = val
        if code in {"ear_diameter", "cob_diameter"} and val > 12:
            use = val / 10.0
            unit = "cm"
        elif code in _MM_CODES:
            unit = "mm"
        if not _plausible(code, use):
            continue
        spec = spec_by_code.get(code)
        out.append(
            {
                "trait_code": code,
                "trait_name": spec.name if spec else code,
                "value_num": use,
                "value_text": str(val),
                "unit": unit,
                "category": spec.category if spec else "morphology",
                "comparator": None,
                "excerpt": "ST-470-28a {}={}".format(code, val),
                "confidence": 0.78,
            }
        )
    # Require a real plant-height hit so a short/shifted block cannot remap.
    if not any(r["trait_code"] == "plant_height" for r in out):
        return []
    return out


def _extract_table_block(text: str, subject_name: Optional[str]) -> List[dict]:
    """Parse 'Plant Height (cm.) 196.3 197.5 152.9' style patent tables."""
    out: List[dict] = []
    # Characteristic followed by 1–4 numeric values (subject then comparators).
    row = re.compile(
        r"(?i)(?P<label>plant height|ear height|ear length|ear diameter|"
        r"kernel rows|number of kernel rows|rows of kernels|"
        r"tassel branches|primary tassel branches|"
        r"days to pollen|days to silk|gdus? to shed|gdus? to silk|"
        r"test weight|yield|moisture|root lodging|stalk lodging|"
        r"brittle snap|green snap|dropped ears|stay green|"
        r"northern leaf blight|southern leaf blight|gray leaf spot|"
        r"goss'?s wilt|anthracnose|common rust|southern rust)"
        r"(?:\s*\([^)]{0,20}\))?"
        r"\s+(?P<vals>(?:" + _NUM + r"(?:\s+|$)){1,4})"
    )
    alias_to_spec = {}
    for spec in TRAIT_SPECS:
        for a in spec.aliases:
            alias_to_spec[a.lower()] = spec

    for m in row.finditer(text):
        label = re.sub(r"\s+", " ", m.group("label")).strip().lower()
        spec = alias_to_spec.get(label)
        if spec is None:
            for a, s in alias_to_spec.items():
                if a in label or label in a:
                    spec = s
                    break
        if spec is None:
            continue
        nums = [float(x) for x in m.group("vals").split()]
        if not nums:
            continue
        subject_val = nums[0]
        if not _plausible(spec.code, subject_val):
            continue
        excerpt = m.group(0).replace("\n", " ")[:400]
        out.append(
            {
                "trait_code": spec.code,
                "trait_name": spec.name,
                "value_num": subject_val,
                "value_text": str(subject_val),
                "unit": spec.unit,
                "category": spec.category,
                "comparator": None,
                "excerpt": excerpt,
                "confidence": 0.8,
            }
        )
    return out


def _dedupe_traits(rows: Iterable[dict]) -> List[dict]:
    best = {}
    for row in rows:
        key = (row["trait_code"], round(float(row["value_num"]), 3))
        prev = best.get(key)
        if prev is None or row.get("confidence", 0) > prev.get("confidence", 0):
            best[key] = row
    return list(best.values())


def extract_traits_from_html(html: str, subject_name: Optional[str] = None) -> List[dict]:
    """Extract from raw patent HTML (table cells) plus flattened text."""
    text = html_to_text(html)
    found = extract_traits_from_text(text, subject_name)
    found.extend(_extract_html_rows(html))
    return _dedupe_traits(found)


def _extract_html_rows(html: str) -> List[dict]:
    """Turn <tr><td>Plant Height ...</td><td>193.4</td>... into trait rows.

    First numeric cell after the label is treated as the subject mean
    (Pioneer variety-description tables: mean, SD, n).
    """
    rows = re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", html)
    out: List[dict] = []
    alias_to_spec = {}
    for spec in TRAIT_SPECS:
        for a in spec.aliases:
            alias_to_spec[a.lower()] = spec
    # Longer aliases first so "plant height (to tassel tip)" beats "plant"
    alias_list = sorted(alias_to_spec.items(), key=lambda kv: -len(kv[0]))

    for raw in rows:
        cells = [re.sub(r"<[^>]+>", " ", c) for c in re.findall(r"(?is)<t[dh][^>]*>(.*?)</t[dh]>", raw)]
        cells = [re.sub(r"\s+", " ", html_unescape(c)).strip() for c in cells]
        cells = [c for c in cells if c and c != "&nbsp;"]
        if len(cells) < 2:
            continue
        label = cells[0]
        # sometimes first cell is a row number
        if re.fullmatch(r"\d+\.?", label) and len(cells) >= 3:
            label = cells[1]
            nums_from = 2
        else:
            nums_from = 1
        label_l = label.lower()
        spec = None
        for alias, s in alias_list:
            if len(alias) < 3:
                continue
            if alias == label_l or alias in label_l:
                spec = s
                break
        if spec is None:
            continue
        blob = " ".join(cells).lower()
        if "% mn" in blob or "pct mn" in blob or "%mn" in blob:
            continue
        if re.search(r"stdev|std\.?\s*dev|number sampled|location/reps|sample size", blob):
            continue
        lowers = [c.lower() for c in cells]
        if "mean" in lowers:
            idx = lowers.index("mean")
            nums_from = max(nums_from, idx + 1)
        elif any(x in lowers for x in ("reps", "years", "locs", "stat", "abs")):
            continue
        if "indistinct" in label_l or "1 = absent" in label_l:
            continue
        nums = []
        for cell in cells[nums_from:]:
            m = re.fullmatch(r"[-+]?(?:\d+\.\d+|\d+)", cell.replace(",", ""))
            if m:
                nums.append(float(m.group(0)))
        if not nums:
            continue
        val = nums[0]
        if not _plausible(spec.code, val):
            continue
        if spec.code == "yield" and ("56#" in blob or "yldmst" in blob):
            if "yldmst" in blob:
                spec_code, spec_name, spec_cat, spec_unit = (
                    "yield_moisture", "Yield-moisture index", "agronomic", "index",
                )
            else:
                continue
        else:
            spec_code, spec_name, spec_cat, spec_unit = spec.code, spec.name, spec.category, spec.unit
        if spec_code == "erm" and "endosperm" in label_l:
            continue
        if "(mm)" in label_l and spec_unit == "cm":
            spec_unit = "mm"
        out.append(
            {
                "trait_code": spec_code,
                "trait_name": spec_name,
                "value_num": val,
                "value_text": str(val),
                "unit": spec_unit,
                "category": spec_cat,
                "comparator": None,
                "excerpt": " | ".join(cells)[:400],
                "confidence": 0.84,
            }
        )
    return out


def html_unescape(text: str) -> str:
    return (
        text.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&#39;", "'")
        .replace("&quot;", '"')
    )


def html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", html)
    html = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>", "\n", html)
    html = re.sub(r"(?i)</(p|div|tr|h[1-6]|li)>", "\n", html)
    html = re.sub(r"<[^>]+>", " ", html)
    html = html.replace("&nbsp;", " ").replace("&amp;", "&")
    html = re.sub(r"[ \t]+", " ", html)
    html = re.sub(r"\n{2,}", "\n", html)
    return html


def patent_fpo_url(number: object) -> Optional[str]:
    digits = re.sub(r"\D", "", str(number or ""))
    if not digits:
        return None
    return "https://www.freepatentsonline.com/{}.html".format(digits)


_CLAIM = re.compile(
    r"(?is)(?:^|\n)\s*(\d+)\.\s+(A (?:maize|corn|inbred|hybrid|plant|seed|method)[^\n]{20,400})"
)


def extract_claims(text: str, limit: int = 12) -> List[str]:
    """Pull numbered composition-of-matter / method claims from patent prose."""
    if not text:
        return []
    hits = []
    for m in _CLAIM.finditer(text):
        claim = re.sub(r"\s+", " ", m.group(2)).strip()
        if claim not in hits:
            hits.append(claim)
        if len(hits) >= limit:
            break
    return hits


def patent_uspto_pdf_url(number: object) -> Optional[str]:
    digits = re.sub(r"\D", "", str(number or ""))
    if not digits:
        return None
    return "https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/{}".format(digits)
