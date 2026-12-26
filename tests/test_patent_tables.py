"""Reading the tables of recent patents, where character recognition slips are common."""

import csv
import sqlite3

import pytest

from cornpedia.ingest.patent_tables import COMBINING, agreed, combining_ability, hybrid_trials, line_traits, number
from cornpedia.ingest.marks import DOUBTFUL, FROM_PLANTING, IN_HYBRIDS, START_UNCLEAR
from scripts.ingest_patent_tables import CSV_PATH, TRAITS, load

TABLE = """TABLE 1
Morphological and Physiological Characteristics
Plant Height (cm)      {}
Ear Height (cm)        {}
Number of Kernel Rows  14
"""
ABILITY = """Line      N   Yield   Moisture   Weight
IAF4219   1   -10.0   1.0   0.5
IAF4219   3    -2.0   0.2   0.1
XR =      4    -4.0   0.4   0.2
"""


def values(readings, name="IAF4219"):
    kept, left_out = agreed(readings, name)
    return {(r.code, r.environment): r.value for r in kept}, left_out


def test_letters_read_as_digits():
    assert number("2O5") == 205 and number("l4") == 14


def test_a_value_needs_two_readings():
    kept, left_out = values([TABLE.format(205, 75), TABLE.format(205, 78)])
    assert kept["plant_height", ""] == 205
    assert ("ear_height", "") not in kept and left_out["ear_height"] == [75, 78]
    assert not values([TABLE.format(205, 75)])[0]


def test_an_ear_above_the_plant_is_a_misreading():
    kept, _ = values([TABLE.format(105, 125)] * 2)
    assert ("plant_height", "") not in kept and ("ear_height", "") not in kept


def test_inches_become_centimetres_and_husk_dates_are_not_flowering():
    text = "TABLE 1\nEar height (to base of top ear node): 26.3 in\nDry husk color (65 days after 50% silking): 5Y8/8 40"
    assert values([text, text])[0] == {("ear_height", ""): 66.8}


def test_a_range_gives_its_middle():
    text = "TABLE 1\nNumber of kernel rows: 14 to 16"
    assert values([text, text])[0] == {("kernel_rows", ""): 15}


def test_combining_ability_is_proven_by_its_own_rows():
    assert combining_ability(ABILITY, "IAF4219")["gca_yield"] == (-4.0, 4, True)
    kept, _ = values([ABILITY, ""])
    assert kept["gca_yield", COMBINING] == -4.0
    kept, left_out = values([ABILITY.replace("-4.0", "-9.0"), ""])
    assert ("gca_yield", COMBINING) not in kept and "gca_yield" in left_out


def test_a_trial_row_needs_its_printed_ratio():
    text = """Comparative Data 25 reps Year 2
Experimental Hybrid 1   212.4   17.5   12.1   57.7
Control Hybrid 2        207.2   18.7   11.1   55.3
Control Hybrid 3        270.9   189     111    553
"""
    assert len(hybrid_trials(text)[0]["rows"]) == 2
    assert not agreed([text], "LK4")[0], "an average over part of the checks is not the patent's"
    second = text.replace("270.9   189     111    553", "2099    189     111    553")
    kept, _ = agreed([text, second], "LK4")
    assert (kept[0].value, kept[0].environment, kept[0].comparator) == (212.4, IN_HYBRIDS, "check hybrids 208.6, 1 trial")


def test_whole_pages_cannot_outvote_the_halves():
    """Two whole-page readings run the columns together the same wrong way."""
    halves = "TABLE 1\nEar Height (cm)     74.7"
    whole = "TABLE 1\nthat function well in the      Ear Height (cm)     147"
    ways = ["halves", "halves", "whole", "whole"]
    assert not agreed([halves, halves.replace("74.7", "747"), whole, whole], "X", ways)[0]
    assert agreed([halves, halves, whole, whole.replace("147", "74.7")], "X", ways)[0][0].value == 74.7


def test_maturity_label_broken_over_two_lines():
    text = "TABLE 1\nComparative Relative                  109\n10          Maturity (CRM)"
    assert line_traits(text, "X")["relative_maturity"][0] == 109


def test_absent_or_few_branches_is_no_number():
    text = "TABLE 1\nNumber of Primary Lateral Branches    absent or very few     30 V"
    assert "tassel_branches" not in line_traits(text, "X")


@pytest.fixture()
def empty(tmp_path):
    conn = sqlite3.connect(tmp_path / "t.sqlite")
    conn.executescript("""
        CREATE TABLE inbreds (id INTEGER PRIMARY KEY, display_name, is_stub, maturity_rm);
        CREATE TABLE sources (id INTEGER PRIMARY KEY, code);
        CREATE TABLE traits (id INTEGER PRIMARY KEY, inbred_id, trait_code, trait_name, value_num, unit, category,
            environment, comparator, source_kind, source_ref, excerpt, confidence, source_id);
        INSERT INTO inbreds VALUES (1, 'IAF4219', 0, NULL);
    """)
    return conn


def test_loading_twice_changes_nothing_and_a_correction_replaces(empty):
    row = dict(patent="10383297", line="IAF4219", trait="plant_height", value="205.6",
               environment="", comparator="", excerpt="Plant height 205.6")
    assert load(empty, [row])["added"] == 1
    assert load(empty, [row])["unchanged"] == 1
    assert load(empty, [{**row, "value": "206.5"}])["replaced"] == 1
    assert empty.execute("SELECT COUNT(*), MAX(value_num) FROM traits").fetchone()[:] == (1, 206.5)


def test_maturity_reaches_the_line_and_follows_a_correction(empty):
    row = dict(patent="10383297", line="IAF4219", trait="relative_maturity", value="109",
               environment="", comparator="", excerpt="Comparative Relative Maturity 109")
    load(empty, [row])
    load(empty, [{**row, "value": "106"}])
    assert empty.execute("SELECT maturity_rm FROM inbreds").fetchone()[0] == 106


def test_maturity_in_days_under_its_label():
    text = "TABLE 1\nComparative relative maturity (CRM):\n{   Days: 106\nHeat units: 2320"
    assert line_traits(text, "X")["relative_maturity"][0] == 106


def test_the_list_is_clean():
    rows = list(csv.DictReader(open(CSV_PATH, newline="")))
    keys = [(r["patent"], r["line"], r["trait"], r["environment"]) for r in rows]
    assert len(keys) == len(set(keys))
    assert {r["trait"] for r in rows} <= set(TRAITS)
    assert {r["environment"] for r in rows} <= {"", IN_HYBRIDS, COMBINING, FROM_PLANTING, START_UNCLEAR, DOUBTFUL}
