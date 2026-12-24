"""The figures the pages show, read from the shipped database."""

import sqlite3

import pytest

from cornpedia import queries as q
from cornpedia.analysis.recommend import _trait_fit
from cornpedia.config import DB_PATH
from cornpedia.names import is_public_origin


@pytest.fixture(scope="module")
def conn():
    if not DB_PATH.exists():
        pytest.skip("database not built")
    c = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    c.row_factory = sqlite3.Row
    return c


def test_public_origin():
    assert is_public_origin("Iowa State University")
    assert is_public_origin("USDA-ARS")
    assert not is_public_origin("Pioneer")
    assert not is_public_origin("Syngenta, Iowa")
    assert not is_public_origin(None)


def test_a_backcross_child_is_listed_once(conn):
    twice = conn.execute(
        "SELECT parent_id FROM pedigree_edges e JOIN inbreds i ON i.id=e.child_id "
        "WHERE i.is_stub=0 GROUP BY parent_id, child_id HAVING COUNT(*)>1 LIMIT 1").fetchone()
    assert twice, "no backcross on file to test with"
    kids = q.children_of(conn, twice[0])
    assert len(kids) and kids["id"].is_unique


def test_no_line_is_its_own_parent(conn):
    assert conn.execute("SELECT COUNT(*) FROM pedigree_edges WHERE child_id=parent_id").fetchone()[0] == 0


def test_enrich_works_without_an_origin_column(conn):
    df = q.inbred_catalog(conn).head(5).drop(columns=["germplasm_origin"])
    assert "company" in q.enrich_catalog(conn, df).columns


def test_catalog_finds_a_line_by_alias(conn):
    row = conn.execute(
        "SELECT a.alias, i.id FROM aliases a JOIN inbreds i ON i.id=a.inbred_id "
        "WHERE i.is_stub=0 AND length(a.alias)>4 AND a.alias<>i.display_name LIMIT 1").fetchone()
    assert row["id"] in set(q.inbred_catalog(conn, q=row["alias"])["id"])


def test_only_public_lines_are_called_never_protected(conn):
    rows = conn.execute(
        "SELECT display_name, germplasm_origin FROM inbreds "
        "WHERE protection_status='never-protected' AND is_stub=0").fetchall()
    # Public Ohio lines whose origin column names OFSI or is blank.
    odd = {r["display_name"] for r in rows if not is_public_origin(r["germplasm_origin"])}
    assert rows and odd <= {"Oh7", "Oh07", "Oh43"}


def test_traits_measured_on_different_things_are_neutral():
    graph = {"traits": {1: {"root_lodging": 5}, 2: {"plant_height": 200}}}
    assert _trait_fit(graph, 1, 2)[0] == pytest.approx(0.55)


def test_pages_loading_at_the_same_time_do_not_share_a_connection():
    from concurrent.futures import ThreadPoolExecutor

    pytest.importorskip("streamlit")
    from app.dbconn import get_conn

    if not DB_PATH.exists():
        pytest.skip("database not built")

    def load(_):
        conn = get_conn()
        for iid in range(1, 60):
            q.unique_children(conn, iid)
        return id(conn)

    with ThreadPoolExecutor(8) as pool:
        ids = set(pool.map(load, range(16)))
    assert id(get_conn()) not in ids


def test_dekalb_females_were_captured_whole(conn):
    # NP2674 is published as "DK580" and EFX623 as "DK623"; both are FBLL itself.
    rows = conn.execute(
        "SELECT c.display_name, p.display_name, e.contribution FROM pedigree_edges e "
        "JOIN inbreds c ON c.id=e.child_id JOIN inbreds p ON p.id=e.parent_id "
        "WHERE c.display_name IN ('NP2674','EFX623')").fetchall()
    assert {tuple(r) for r in rows} == {("NP2674", "FBLL", 1.0), ("EFX623", "FBLL", 1.0)}


def test_old_pioneer_codes_have_an_owner(conn):
    owners = conn.execute(
        "SELECT DISTINCT germplasm_origin FROM inbreds "
        "WHERE display_name IN ('G3BD2','G3RZ1','A33GB4','A34CB4')").fetchall()
    assert [r[0] for r in owners] == ["Pioneer"]


def test_grin_links_belong_to_lines_on_file(conn):
    from cornpedia.grin import _accessions, accession
    from cornpedia.names import name_key

    names = {name_key(r[0]) for r in conn.execute("SELECT display_name FROM inbreds")}
    assert len(_accessions()) > 700 and set(_accessions()) <= names
    assert accession("LH132").photo_url.startswith("https://npgsweb.ars-grin.gov/")
    assert accession("no such line") is None
