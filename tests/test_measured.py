import sqlite3

import pytest

from cornpedia.analysis.measured import Measured, best_value
from cornpedia.config import DB_PATH
from cornpedia.ingest.patent_tables import COMBINING
from cornpedia.ingest.trait_repair import IN_HYBRIDS, repair_traits
from cornpedia.viz.measured import hybrids_html


@pytest.fixture(scope="module")
def conn():
    return sqlite3.connect("file:{}?mode=ro".format(DB_PATH), uri=True)


def _table(*rows):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE inbreds (id INTEGER, germplasm_origin TEXT)")
    conn.executemany("INSERT INTO inbreds VALUES (?, ?)", [(1, "Pioneer"), (2, "Holden")])
    conn.execute(
        "CREATE TABLE traits (id INTEGER PRIMARY KEY, inbred_id, trait_code, trait_name, value_num, "
        "value_text, unit, environment, source_kind, source_ref, excerpt)"
    )
    conn.executemany(
        "INSERT INTO traits (inbred_id, trait_code, trait_name, value_num, unit, source_kind, source_ref, excerpt)"
        " VALUES (?, ?, ?, ?, ?, 'utility_patent', 'US1', ?)", rows,
    )
    done = repair_traits(conn)
    assert not repair_traits(conn), "a second run must change nothing"
    return done, [dict(r) for r in conn.execute("SELECT * FROM traits ORDER BY id")]


def test_inches_become_centimetres_once():
    _, rows = _table((1, "plant_height", "Plant height", 73.1, "cm", "PHT INCH | 73.1 | 70.5"))
    assert (rows[0]["value_num"], rows[0]["environment"]) == (185.7, None)


def test_hybrid_averages_are_set_apart_from_the_line():
    _, rows = _table(
        (1, "plant_height", "Plant height", 110.0, "cm", "PLTHT | 110.0"),
        (1, "yield", "Yield", 184.0, "bu/ac", "YIELD | 184.0"),
        (1, "yield", "Yield", 71.0, "bu/ac", "YLD BU/A | 71.0 | 60.1"),
    )
    assert [r["environment"] for r in rows] == [IN_HYBRIDS, IN_HYBRIDS, None]


def test_words_misread_as_values_are_removed():
    done, rows = _table(
        (1, "ecb", "European corn borer", 1, "score", "Ostrinia nubilalis 1st brood rating"),
        (1, "root_lodging", "Root lodging", 75.3, "%", "ERTLPN | 75.3"),
        (1, "stay_green", "Stay green", 65, "score", "Staygreen 65 days after anthesis"),
    )
    assert rows == [] and sum(done.values()) == 3


def test_holden_ratings_stand_before_the_disease():
    text = "5 Eyespot (Kabatiella zeae)  4 Gray Leaf Spot (Cercospora)  8 Northern"
    _, rows = _table((2, "gls", "Gray leaf spot", 8, "score", text), (2, "eyespot", "Eyespot", 4, "score", text))
    assert [r["value_num"] for r in rows] == [4, 5]


def test_pioneer_form_ratings_match_the_certificate():
    # PH3PR, certificate 200300231: common smut blank, eyespot 6, Goss's wilt 6, Stewart's wilt 7.
    text = "Common Smut ( Ustilago maydis ) 6 Eyespot ( Kabatiella zeae ) 6 Gross&#39;s Wilt ( Clavibacter"
    _, rows = _table(
        (1, "common_smut", "Common smut", 6, "score", text),
        (1, "eyespot", "Eyespot", 6, "score", text),
        (1, "southern_rust", "Southern rust", 7, "score", "Southern Rust ( Puccinia polysora )   7   "),
    )
    assert {r["trait_code"]: r["value_num"] for r in rows} == {"eyespot": 6, "goss_wilt": 6, "stewarts_wilt": 7}


def test_a_spread_printed_after_the_name_is_not_the_measurement():
    _, rows = _table(
        (1, "shank_length", "Shank length", 3.11, "cm", "3 Straight 13 cm Shank Length 3.11 20 2 Ear Taper"),
        (1, "stalk_lodging", "Stalk lodging", 5, "%", "% Post-anthesis Stalk Lodging 5,709.0 Kg/ha"),
        (1, "ears_per_stalk", "Ears", 1.2, "count", "0.0 0.01 6 Average Number of Ears per Stalk 1.2 0.12 6"),
        (1, "ear_length", "Ear length", 15.8, "cm", "Kernel 9 cm Ear length: 15.8 cm"),
    )
    assert [(r["trait_code"], r["value_num"]) for r in rows] == [
        ("shank_length", 13), ("ears_per_stalk", 1.2), ("ear_length", 15.8)]


def test_an_ear_rot_goes_to_the_disease_it_names():
    # PHR1J's certificate rates Diplodia 3 where its patent prints "3 Diplodia ... 6 Fusarium".
    text = "ergillus Ear and Kernel Rot ( Aspergillus flavus ) 5   Diplodia Ear Rot ( Stenocarpella maydis )       6   Fusarium Ear"
    _, rows = _table((1, "ear_rot", "Ear rot", 6, "%", text))
    assert {r["trait_code"]: (r["value_num"], r["unit"]) for r in rows} == {
        "diplodia": (5, "score"), "fusarium_ear_rot": (6, "score")}


def test_best_value_prefers_repeats_then_the_certificate():
    assert best_value([(200, "patent"), (240, "patent")]) is None
    assert best_value([(200, "patent"), (240, "pvp")]) == 240
    assert best_value([(210, "patent"), (210, "pvp"), (105, "patent")]) == 210


def test_profile_keeps_the_line_and_its_hybrids_apart(conn):
    measured = Measured.from_conn(conn)
    iid = conn.execute("SELECT id FROM inbreds WHERE display_name='PH1W4R'").fetchone()[0]
    plant = {r["code"]: r["value"] for r in measured.profile(iid)["Plant"]}
    hybrid = {r["code"]: r["value"] for r in measured.in_hybrids(iid)}
    assert plant["plant_height"] == 175.7 and hybrid["yield"] == 181.5
    for (place, _), values in measured.values.items():
        assert place in ("line", "hybrid", "ability") and values


def test_combining_ability_stays_apart_and_names_its_tests():
    rows = [(1, "gca_yield", -8.36, "bu/ac", COMBINING, "patent", "US10383297", "105 tests"),
            (1, "yield", 193.9, "bu/ac", IN_HYBRIDS, "patent", "US10383297", "other hybrid 192.6"),
            (1, "plant_height", 205.6, "cm", None, "patent", "US10383297", None)]
    measured = Measured(rows)
    ability, = measured.combining_ability(1)
    assert (ability["value"], ability["against"]) == (-8.36, "105 tests")
    assert [r["code"] for r in measured.in_hybrids(1)] == ["yield"]
    assert "-8.36" in hybrids_html([ability], signed=True) and "105 tests" in hybrids_html([ability], signed=True)
