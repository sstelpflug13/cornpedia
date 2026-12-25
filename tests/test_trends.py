import sqlite3

import pandas as pd
import pytest

from cornpedia.analysis.measured import Measured
from cornpedia.analysis.trends import decade_means, hybrid_maturity, maturity_group, owner, trackable, trait_lines
from cornpedia.config import DB_PATH


@pytest.mark.parametrize("rm, group", [(None, None), (74, None), (75, "Early"), (92, "Early"), (92.6, "Mid"), (105, "Mid"),
                                       (106, "Late"), (120, "Late"), (121, None)])
def test_maturity_groups_leave_no_gap(rm, group):
    found = maturity_group(rm)
    assert found is None if group is None else found.startswith(group)


def test_no_average_from_a_handful_of_lines():
    lines = pd.DataFrame({"pool": "SS", "maturity": "m", "decade": [2000] * 4 + [2010] * 5, "value": [1, 2, 3, 4, 1, 2, 3, 4, 5]})
    few, enough = decade_means(lines)
    assert (few["n"], few["mean"]) == (4, None)
    assert enough["mean"] == 3 and enough["margin"] == pytest.approx(1.963, abs=0.001)


def test_no_line_is_counted_twice_for_a_trait():
    conn = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    lines = trait_lines(conn, Measured.from_conn(conn))
    assert len(lines) > 5000 and not lines.duplicated(["trait", "slug"]).any()
    offered = trackable(lines)
    assert {"ear_length", "kernel_rows", "tassel_branches", "plant_height"} < set(offered)
    assert "aspergillus_ear_rot" not in offered


def test_founder_companies_count_under_their_owner():
    for name in ("DeKalb", "Holden", "Holden's Foundation Seeds", "Asgrow", "Monsanto", "Monsanto / Bayer"):
        assert owner(name) == "Bayer"
    for name in ("Garst", "Golden Harvest", "Syngenta", "Funk"):
        assert owner(name) == "Syngenta"
    assert (owner("Pioneer / Corteva"), owner("Mycogen"), owner(None)) == ("Pioneer", "Mycogen", "Not recorded")


def test_hybrids_place_a_line_in_its_own_maturity_group():
    conn = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    found = hybrid_maturity(conn)
    pairs = [(maturity_group(rm), maturity_group(found[i])) for i, rm in conn.execute(
        "SELECT id, maturity_rm FROM inbreds WHERE maturity_rm IS NOT NULL") if i in found]
    pairs = [p for p in pairs if None not in p]
    assert len(pairs) > 1000 and sum(a == b for a, b in pairs) / len(pairs) > 0.85
