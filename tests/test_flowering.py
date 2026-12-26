import csv

import pytest

from cornpedia.analysis.measured import Measured
from cornpedia.config import ROOT
from cornpedia.ingest.marks import FROM_PLANTING, START_UNCLEAR
from cornpedia.ingest.patent_flowering import agreed, start_unclear
from cornpedia.ingest.pvp_form import lone_maturity, read_certificate
from scripts.read_pvp_certificates import lone_flowering

LONE = """2. MATURITY (In Region Best Adaptability):
DAYS   HEAT UNITS                                        DAYS   HEAT UNITS
{}   {} From planting to 50% of plants in silk       084   1424.0 50% Silk
085   1449.0 From planting to 50% of plants in pollen     084   1424.0 50% Pollen
Application Variety Data"""


def _lone(days, heat, layer=""):
    return lone_maturity({7: "instructions", 8: LONE.format(days, heat), 9: "Exhibit C"}, {9: {}}, {8: layer} if layer else {})


def test_a_maturity_page_read_once_needs_something_to_confirm_it():
    read = {"201100001": _lone("084", "1424.0"), "201100002": _lone("081", "1865.0")}
    page, raw, _, beside = read["201100001"]
    assert page == 8 and raw["gdu_silk"] == (1424.0, "from planting") and beside == {(84.0, 1424.0)}
    found = lone_flowering(read)
    assert found["201100001"]["days_to_silk"] == (84.0, "from planting", 8)  # the pair is printed elsewhere too
    assert "gdu_silk" not in found["201100002"] and found["201100002"]["gdu_pollen"][0] == 1449.0


def test_the_pdfs_own_text_confirms_or_refutes_the_reading():
    same = "081 1365.0 From planting to 50% of plants in silk"
    assert lone_flowering({"201700001": _lone("081", "1365.0", same)})["201700001"]["gdu_silk"][0] == 1365.0
    other = "081 1385.0 From planting to 50% of plants in silk"
    assert "gdu_silk" not in lone_flowering({"201700001": _lone("081", "1365.0", other)}).get("201700001", {})


def test_the_printed_list_of_2019():
    text = """Question Name Text Answer Exhibit C
cm Ear Height cm Ear Height 94.3 Exhibit C
cm Tassel Length (From top leaf coll… cm Tassel Length (From top leaf coll… 38 Exhibit C
Days-From emergence to 50% of pla… Days-From emergence to 50% of pla… 58 Exhibit C
Days-From emergence to 50% of pla… Days-From emergence to 50% of pla… 60 Exhibit C"""
    values = read_certificate({0: text}, {}, {0: text})["values"]
    assert {c: v[0] for c, v in values.items()} == {
        "ear_height": 94.3, "tassel_length": 38, "days_to_pollen": 58, "days_to_silk": 60}


@pytest.mark.parametrize("full, half, expected", [
    ("Emergence to 50% of plants in silk 62 1290", "of plants in silk 62 1290",
     {"days_to_silk": (62, "from emergence"), "gdu_silk": (1290, "from emergence")}),
    ("50% Pollen (GDU from Planting) 1417", "50% Pollen (GDU from Planting) 1417", {"gdu_pollen": (1417, "from planting")}),
    ("HU to 50% Silk from planting 1419 1384 1434", "1419 1384 1434", {"gdu_silk": (1419, "from planting")}),
    ("69 1089.0 from emergence to 50% of plants in silk", "69 1089.0 from emergence to 50% of plants in silk",
     {"days_to_silk": (69, "from emergence"), "gdu_silk": (1089, "from emergence")}),
    ("From emergence to 50% of plants in silk: 83 1679", "From emergence to 50% of plants in silk: 83 1579",
     {"days_to_silk": (83, "from emergence")}),
    ("50% Silk (GDU from Planting) 1440", "", {}),
    ("GDUs from Emergence to 50% Silk 89.2", "GDUs from Emergence to 50% Silk 89.2", {}),
])
def test_patent_rows_count_when_both_readings_agree(full, half, expected):
    assert agreed([full], [half]) == expected


def test_a_slow_count_did_not_start_at_emergence():
    assert start_unclear({"days_to_silk": (78, "from emergence"), "gdu_silk": (1474, "from emergence")})
    assert not start_unclear({"days_to_silk": (55, "from emergence"), "gdu_silk": (1250, "from emergence")})


def test_the_two_counts_are_never_pooled():
    rows = [(i, "gdu_silk", v, "GDU", mark, "pvp", "PVP1", None) for i, v, mark in (
        (1, 1300, None), (2, 1440, FROM_PLANTING), (3, 1460, START_UNCLEAR))]
    values = Measured(rows).values
    assert values["line", "gdu_silk"] == {1: 1300} and values["line", "gdu_silk_planted"] == {2: 1440, 3: 1460}


def test_every_flowering_count_on_the_lists_is_plausible():
    for name in ("patent_traits", "pvp_traits"):
        with open(ROOT / "data" / "curated" / (name + ".csv"), newline="") as f:
            for row in csv.DictReader(f):
                if row["trait"].startswith(("days_to_", "gdu_")):
                    low, high = (800, 2100) if row["trait"].startswith("gdu_") else (40, 99)
                    assert low <= float(row["value"]) <= high, row
