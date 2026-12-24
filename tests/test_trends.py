import sqlite3

import pandas as pd
import pytest

from cornpedia.analysis.measured import Measured
from cornpedia.analysis.trends import decade_means, maturity_group, trackable, trait_lines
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
