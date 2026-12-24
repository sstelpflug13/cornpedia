import sqlite3

import pytest

from cornpedia.config import DB_PATH
from cornpedia.hybrid_origins import HybridOrigins, hybrid_code, pedigree_sources


def _line(i, name, origin, pedigree=None):
    return {"id": i, "display_name": name, "slug": name.lower(),
            "germplasm_origin": origin, "pedigree_raw": pedigree}


def _shares(raw):
    return dict(pedigree_sources(raw))


def test_hybrid_code():
    assert hybrid_code("P3180 Selection") == "P3180"
    assert hybrid_code("Pioneer 3369") == "P3369"
    assert hybrid_code("PHW52") is None
    assert hybrid_code("3751") is None  # a bare number may be an inbred


def test_sources_of_crosses_and_backcrosses():
    assert _shares("FBLL / P3180 Selection") == {"FBLL": 0.5, "P3180 Selection": 0.5}
    assert _shares("A / B / C") == {"A": 0.25, "B": 0.25, "C": 0.5}
    assert _shares("A>2>B") == {"A": 0.75, "B": 0.25}
    assert _shares("B<2<A") == {"A": 0.75, "B": 0.25}
    assert _shares("A*2/B") == {"A": 0.75, "B": 0.25}
    assert _shares("(A / B)<2<C") == {"C": 0.75, "A": 0.125, "B": 0.125}
    assert _shares("A & B") == {"A": 0.5, "B": 0.5}
    assert _shares(None) == {}


def test_share_adds_up_over_routes_and_keeps_the_entry_line():
    index = HybridOrigins([
        _line(1, "ENTRY", "DeKalb", "P3737"),
        _line(2, "MID", "DeKalb", "ENTRY / UNKNOWN"),
        _line(3, "KID", "DeKalb", "MID / ENTRY"),
    ])
    (origin,) = index.origins(3)
    assert (origin.hybrid, origin.entry_id) == ("P3737", 1)
    assert origin.share == pytest.approx(0.75)
    assert origin.path == (3, 1)  # the larger of the two routes
    assert index.share(2) == pytest.approx(0.5)  # the unknown parent adds nothing


def test_names_resolve_within_the_company_first():
    index = HybridOrigins([
        _line(1, "912", "Syngenta", "P3737"),
        _line(2, "912 ", "Garst", "B73 / Mo17"),
        _line(3, "KID", "Garst", "912 / X"),
        _line(4, "OTHER", "DeKalb", "912 / X"),
    ])
    assert index.share(3) == 0
    assert index.share(4) == 0  # two companies use the name, so it stays unknown


def test_pedigree_loops_terminate():
    index = HybridOrigins([_line(1, "A", "X", "B / P3737"), _line(2, "B", "X", "A / C")])
    assert index.share(1) == pytest.approx(0.5)


@pytest.mark.skipif(not DB_PATH.exists(), reason="database not built")
def test_shipped_database_agrees_with_curated_hybrid_parents():
    conn = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    conn.row_factory = sqlite3.Row

    def parents(hybrid):
        return {r["p"] for r in conn.execute(
            "SELECT p.display_name AS p FROM pedigree_edges e "
            "JOIN inbreds c ON c.id=e.child_id JOIN inbreds p ON p.id=e.parent_id "
            "WHERE c.display_name=?", (hybrid,))}

    assert parents("P3737") == {"PHG29", "PHG47"}
    assert parents("P3751") == {"PHP02", "PHG47"}
    index = HybridOrigins.from_conn(conn)
    entry = conn.execute("SELECT id FROM inbreds WHERE display_name='3IIH6'").fetchone()["id"]
    assert [(o.hybrid, o.share) for o in index.origins(entry)] == [("P3737", 1.0)]
