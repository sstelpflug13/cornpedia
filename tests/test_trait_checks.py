"""The second round of checks on trait values: hybrids filed as inbreds, units, counts and doubtful numbers."""

import csv
import sqlite3

import pytest

from cornpedia.analysis.measured import Measured, far_apart
from cornpedia.config import DB_PATH
from cornpedia.ingest.day_counts import FROM_PLANTING as PLANTING
from cornpedia.ingest.day_counts import UNCLEAR, start_of_count
from cornpedia.ingest.marks import DOUBTFUL, FROM_PLANTING, IN_HYBRIDS, NOT_RANKED, START_UNCLEAR
from cornpedia.ingest.trait_checks import NOT_THEIRS, SETTLED, check_traits
from cornpedia.ingest.trait_repair import repair_traits
from cornpedia.viz.measured import measured_html


def _checked(*rows, company="DeKalb", kind="utility_patent"):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE inbreds (id INTEGER, display_name TEXT, germplasm_origin TEXT)")
    conn.execute("INSERT INTO inbreds VALUES (1, 'LINE1', ?)", (company,))
    conn.execute(
        "CREATE TABLE traits (id INTEGER PRIMARY KEY, inbred_id, trait_code, trait_name, value_num, "
        "value_text, unit, environment, source_kind, source_ref, excerpt)"
    )
    conn.executemany(
        "INSERT INTO traits (inbred_id, trait_code, value_num, unit, source_kind, source_ref, excerpt)"
        " VALUES (1, ?, ?, ?, ?, 'US1', ?)", [(c, v, u, kind, t) for c, v, u, t in rows],
    )
    check_traits(conn)
    assert not check_traits(conn), "a second run must change nothing"
    return {(r["trait_code"], r["value_num"]): r["environment"] for r in conn.execute("SELECT * FROM traits")}


def test_the_second_table_is_a_hybrid_made_with_the_line():
    # As US7678966 prints them: Table 1 is the inbred, Table 3 a hybrid of it.
    rows = _checked(
        ("shank_length", 13.0, "cm", "Shank Length cm. | 13.0"),
        ("plant_height", 184.7, "cm", "Plant Height cm. | 184.7"),
        ("plant_height", 289.3, "cm", "Plant Height cm. | 289.3"),
    )
    assert rows["plant_height", 184.7] is None
    assert rows["plant_height", 289.3] == IN_HYBRIDS


def test_husk_codes_leave_and_husk_lengths_stay():
    rows = _checked(
        ("husk_extension", 2, "cm", "2 Husk Extension"),
        ("husk_extension", 3.1, "cm", "3.1 cm Husk Extension"), kind="pvp",
    )
    assert list(rows) == [("husk_extension", 3.1)]


def test_an_impossible_value_is_marked_not_deleted():
    rows = _checked(("cob_diameter", 6.0, "cm", "6 Cob diameter 60"), kind="pvp")
    assert rows == {("cob_diameter", 6.0): DOUBTFUL}


def test_days_counted_from_planting_are_told_apart():
    assert start_of_count("from emergence", "", {}, "201500001", False) == "from emergence"
    assert start_of_count("from emergence", "GDUs are calculated from the date of planting", {}, "201500001", False) == PLANTING
    slow = {"days_to_silk": 76, "gdu_silk": 1400}  # 18 heat units a day: cool spring weeks were counted
    assert start_of_count("from emergence", "", slow, "201500001", False) == UNCLEAR
    assert start_of_count("from emergence", "", {}, "9400035", True) == UNCLEAR


@pytest.fixture(scope="module")
def conn():
    return sqlite3.connect("file:{}?mode=ro".format(DB_PATH), uri=True)


def test_the_checks_have_been_applied(conn):
    copy = sqlite3.connect(":memory:")
    conn.backup(copy)
    assert not check_traits(copy)
    assert not repair_traits(copy), "the first round must not undo the second"


def test_looked_up_values_are_in(conn):
    for row in csv.DictReader(open(SETTLED, newline="")):
        found = conn.execute(
            "SELECT value_num, environment FROM traits t JOIN inbreds i ON i.id = t.inbred_id "
            "WHERE source_ref = ? AND display_name = ? AND trait_code = ?", (row["source_ref"], row["line"], row["trait"]),
        ).fetchall()
        assert found, row
        if row["value"]:
            assert (float(row["value"]), None) in found, row
        else:
            assert all(mark is not None for _, mark in found), row


def test_marked_values_are_never_ranked():
    base = ("cm", "utility_patent", "US1", None)
    measured = Measured([(1, "plant_height", 200, "cm", None, *base[1:])]
                        + [(i + 2, "plant_height", 200, "cm", mark, *base[1:]) for i, mark in enumerate(sorted(NOT_RANKED))])
    assert measured.values["line", "plant_height"] == {1: 200}
    assert {FROM_PLANTING, START_UNCLEAR, DOUBTFUL} <= NOT_RANKED


def test_the_other_document_is_shown_and_flagged_when_far_apart(conn):
    measured = Measured.from_conn(conn)
    records = [r for iid in {i for _, i in measured._other} for rows in measured.profile(iid).values() for r in rows if r["other"]]
    far = [r for r in records if r["other"]["far_apart"]]
    assert 0 < len(far) < 0.05 * len(records)
    assert all(r["other"]["kind"] != r["kind"] and r["other"]["value"] != r["value"] for r in records)
    html = measured_html({"Plant": [far[0]]})
    assert "Far apart" in html and "ms-other" in html
    near = next(r for r in records if not r["other"]["far_apart"])
    assert "Far apart" not in measured_html({"Plant": [near]})


def test_ratings_need_four_points_to_be_far_apart():
    assert not far_apart("gls", 5, 8, 2, 8)
    assert far_apart("gls", 4, 8, 2, 8)
    assert far_apart("plant_height", 150, 215, 140, 260)


def test_lines_no_longer_carry_another_lines_table(conn):
    # R327H is 207.0 cm tall in the one table that five Bt11 field corn patents and three sister patents share.
    for ref, line in NOT_THEIRS:
        assert not conn.execute(
            "SELECT 1 FROM traits t JOIN inbreds i ON i.id = t.inbred_id "
            "WHERE source_kind = 'utility_patent' AND source_ref = ? AND display_name = ?", (ref, line)).fetchall()
    tall = Measured.from_conn(conn).values["line", "plant_height"]
    names = dict(conn.execute("SELECT display_name, id FROM inbreds WHERE is_stub = 0"))
    assert [tall[names[n]] for n in ("R327H", "R372H", "R412H", "R660H")] == [207.0, 199.7, 144.0, 174.8]
