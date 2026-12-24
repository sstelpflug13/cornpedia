import sqlite3

import pytest

from cornpedia.config import DB_PATH
from cornpedia.queries import descendants, get_inbred
from cornpedia.viz.family_tree import (
    build_ancestor_tree, build_descendant_tree, tree_nodes, tree_svg,
)

pytestmark = pytest.mark.skipif(not DB_PATH.exists(), reason="database not built")


@pytest.fixture(scope="module")
def conn():
    c = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    c.row_factory = sqlite3.Row
    yield c
    c.close()


def _curated(tree):
    return {n.name for n in tree_nodes(tree) if n.curated}


def test_only_links_missing_from_the_published_pedigree_are_curated(conn):
    # 90DJD28 is published as "FBLL / P3180 Selection"; PHW52 is our reading.
    assert _curated(build_ancestor_tree(conn, get_inbred(conn, "90djd28"), 1)) == {"PHW52"}
    # 3IIH6 is published as "P3737"; the hybrid's own parents are curated.
    tree = build_ancestor_tree(conn, get_inbred(conn, "3iih6"), 2)
    assert _curated(tree) == {"PHG29", "PHG47"}
    assert tree_svg(tree).count("stroke-dasharray") == 2


def test_descendant_tree_is_capped_but_the_list_is_complete(conn):
    line = get_inbred(conn, "90djd28")
    tree = build_descendant_tree(conn, line, max_depth=1, max_children=3)
    assert len(tree.parents) == 4 and tree.parents[-1].role == "more"
    rows = descendants(conn, line["id"])
    assert len({r["id"] for r in rows}) == len(rows) > 100
    assert "I294213" in {r["display_name"] for r in rows if r["generation"] == 1}


def test_every_tree_draws(conn):
    for (slug,) in conn.execute("SELECT slug FROM inbreds WHERE is_stub=0 AND id % 40 = 0"):
        line = get_inbred(conn, slug)
        assert "<svg" in tree_svg(build_ancestor_tree(conn, line, 5))
        assert "<svg" in tree_svg(build_descendant_tree(conn, line, 2), descend=True)


def test_branch_shares_follow_the_crosses(conn):
    tree = build_ancestor_tree(conn, get_inbred(conn, "90djd28"), 4)
    svg = tree_svg(tree)
    share = {n.name: n.share for n in tree_nodes(tree)}
    assert share["FBLL"] == share["PHW52"] == 0.5
    # 5B2C-A is a quarter of the line and is itself 75% B73.
    assert share["B73"] == pytest.approx(0.25 * 0.75)
    assert 'data-name="B73"' in svg
