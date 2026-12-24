import sqlite3

import pytest

from cornpedia.analysis.measured import Measured
from cornpedia.config import DB_PATH
from cornpedia.queries import get_inbred
from cornpedia.viz.card import card_html
from cornpedia.viz.family_tree import build_ancestor_tree, paint_trait, tree_nodes, tree_svg
from cornpedia.viz.scale import NOT_RECORDED, RAMP, colour_of, step_labels


@pytest.fixture(scope="module")
def conn():
    if not DB_PATH.exists():
        pytest.skip("database not built")
    c = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    c.row_factory = sqlite3.Row
    yield c
    c.close()


def test_card_names_the_parents_and_draws_for_any_line(conn):
    measured = Measured.from_conn(conn)
    page = card_html(conn, get_inbred(conn, "ph1w4r"), measured)
    assert "<b>PHPJD</b>" in page and "<b>PH8JR</b>" in page
    for (slug,) in conn.execute("SELECT slug FROM inbreds WHERE id % 150 = 0"):
        assert "</html>" in card_html(conn, get_inbred(conn, slug), measured)


def test_a_trait_colours_the_tree_and_blanks_are_said_to_be_blank(conn):
    tree = build_ancestor_tree(conn, get_inbred(conn, "ph1w4r"), 2)
    parents = {n.name: n for n in tree_nodes(tree)}
    key = paint_trait(tree, "Relative maturity", "days", {tree.id: 102, parents["PHPJD"].id: 120}, [95, 100, 110, 115])
    assert tree.tint == RAMP[2] and parents["PHPJD"].tint == RAMP[4]
    assert parents["PH8JR"].reading == "Not recorded" and "Not recorded" in key
    assert "102 days" in tree_svg(tree)


def test_colours_and_labels_agree():
    assert colour_of(None, [3, 5, 7, 9]) == NOT_RECORDED
    assert colour_of(4, [3, 5, 7, 9]) == RAMP[1]
    assert step_labels([3, 5, 7, 9], "of 9") == ["1 to 2", "3 to 4", "5 to 6", "7 to 8", "9"]
    assert step_labels([10, 20], "cm", whole=False) == ["Under 10", "10 to 20", "20 or more"]
