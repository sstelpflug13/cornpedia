import sqlite3

import pandas as pd
import pytest

from cornpedia.analysis.measured import Measured
from cornpedia.analysis.trends import UNPLACED, decade_means, maturity_group, owner, trackable, trait_lines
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


def test_every_bayer_decade_has_flowering_and_no_line_is_hidden():
    conn = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    lines = trait_lines(conn, Measured.from_conn(conn))
    bayer = lines[lines["company"] == "Bayer"]
    planted = bayer[bayer["trait"] == "gdu_silk_planted"].groupby("decade").size()
    assert planted[1990] > 100 and planted[2000] > 100 and planted[2010] > 200
    assert (bayer[bayer["trait"] == "gdu_silk"].groupby("decade").size())[2020] > 100
    assert {"gdu_silk", "gdu_silk_planted", "days_to_silk", "kernel_length"} <= set(trackable(lines))
    recent = bayer[(bayer["trait"] == "ear_length") & (bayer["decade"] == 2020)]
    assert (recent["maturity"] != UNPLACED).sum() > 80  # estimated maturities count, not only printed ones
