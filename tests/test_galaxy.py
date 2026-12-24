import json
import math
import re
import sqlite3

import pytest

from cornpedia.config import DB_PATH
from cornpedia.viz.galaxy import core_trait_values, galaxy_data, galaxy_html


@pytest.fixture(scope="module")
def conn():
    return sqlite3.connect("file:{}?mode=ro".format(DB_PATH), uri=True)


@pytest.fixture(scope="module")
def data(conn):
    return galaxy_data(conn)


def _line(data, name):
    return next(i for i, n in enumerate(data["n"]) if n[0] == name)


def _hybrids(data, i):
    return {h[0] for h in data["h"] if i in h[1:3]}


def test_the_two_sides_do_not_mix_and_every_known_line_is_placed(data):
    for n in data["n"]:
        if n[1] == 2:
            assert n[12] is None
        else:
            centre = -0.98 if n[1] == 0 else 0.98
            assert math.hypot((n[12] - centre) / 0.93, n[13]) < 1.35


def test_old_lines_sit_nearer_the_middle_than_new_ones(data):
    def reach(low, high):
        r = [math.hypot((abs(n[12]) - 0.98) / 0.93, n[13])
             for n in data["n"] if n[12] is not None and low <= n[4] < high]
        return sum(r) / len(r)

    assert reach(1960, 1988) < reach(2000, 2006) < reach(2018, 2030)


def test_the_layout_is_the_same_every_time(conn, data):
    assert galaxy_data(conn)["n"] == data["n"]


def test_commercial_hybrids_named_as_parents_count_as_hybrids(data):
    assert {"P3737", "P3751"} <= _hybrids(data, _line(data, "PHG47"))


def test_profile_totals_match_the_database(conn, data):
    row = conn.execute(
        "SELECT n_patented_progeny, n_patented_descendants, n_patented_hybrids "
        "FROM inbreds WHERE display_name='PH1W4R'"
    ).fetchone()
    n = data["n"][_line(data, "PH1W4R")]
    assert (n[6], n[7], n[9]) == tuple(row)
    patented = [h for h in data["h"] if _line(data, "PH1W4R") in h[1:3] and h[4]]
    assert len(patented) == n[9]


def test_conflicting_trait_values_are_left_out():
    rows = [
        (1, "plant_height", 200, "cm", "utility_patent"),
        (1, "plant_height", 240, "cm", "utility_patent"),
        (2, "plant_height", 200, "cm", "utility_patent"),
        (2, "plant_height", 240, "cm", "pvp"),
        (3, "plant_height", 210, "cm", "utility_patent"),
        (3, "plant_height", 210, "cm", "pvp"),
        (3, "plant_height", 105, "cm", "utility_patent"),
        (4, "plant_height", 3, "cm", "pvp"),
    ]
    got = core_trait_values(rows)
    assert dict(got) == {2: {"plant_height": 240}, 3: {"plant_height": 210}}


def test_text_from_the_database_cannot_close_the_script(data):
    page = galaxy_html({**data, "n": [["</script><b>", *data["n"][0][1:]]]})
    payload = re.search(r"window\.GALAXY=(.*?)</script>", page, re.S).group(1)
    assert json.loads(payload)["n"][0][0] == "</script><b>"
