"""Each line's patented progeny and patented hybrids match the lists behind them."""

import sqlite3

import pytest

from cornpedia import queries as q
from cornpedia.config import DB_PATH
from cornpedia.ingest.build import compute_status_and_metrics
from cornpedia.ingest.line_counts import (
    merge_same_lines,
    read_corrections,
    read_same_line,
    rebuild_hybrid_links,
)
from cornpedia.names import name_key


@pytest.fixture(scope="module")
def disk():
    if not DB_PATH.exists():
        pytest.skip("database not built")
    conn = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    conn.row_factory = sqlite3.Row
    return conn


@pytest.fixture
def db(disk):
    conn = sqlite3.connect(":memory:")
    disk.backup(conn)
    conn.row_factory = sqlite3.Row
    return conn


def _line(conn, name):
    return conn.execute("SELECT * FROM inbreds WHERE display_name=?", (name,)).fetchone()


def test_patented_hybrid_totals_match_the_hybrids_themselves(disk):
    found = {}
    for hid, *parents in disk.execute(
        "SELECT id, female_id, female2_id, male_id, male2_id FROM hybrids WHERE IFNULL(patent_no,'') != ''"
    ):
        for iid in set(parents) - {None}:
            found[iid] = found.get(iid, 0) + 1
    stored = dict(disk.execute("SELECT id, n_patented_hybrids FROM inbreds WHERE n_patented_hybrids > 0"))
    assert stored == found


def test_patented_progeny_totals_match_the_pedigrees(disk):
    found = {}
    for parent, child in disk.execute(
        """SELECT DISTINCT parent, child FROM (
               SELECT parent_id AS parent, child_id AS child FROM pedigree_edges
               UNION SELECT female_parent_id, id FROM inbreds UNION SELECT male_parent_id, id FROM inbreds)
           WHERE parent IS NOT NULL AND child IN
               (SELECT inbred_id FROM protection WHERE kind='patent' AND IFNULL(number,'') != '')"""
    ):
        found[parent] = found.get(parent, 0) + 1
    stored = dict(disk.execute("SELECT id, n_patented_progeny FROM inbreds WHERE n_patented_progeny > 0"))
    assert stored == found


@pytest.mark.parametrize("name", ["I294213", "PH1V5T", "CV995128", "80IDM2", "A9026Z", "87DIA4"])
def test_the_lists_on_a_line_are_as_long_as_its_totals(disk, name):
    line = _line(disk, name)
    hybrids = q.hybrid_partners(disk, line["id"])
    assert len(hybrids) == line["n_commercial_hybrids"]
    assert hybrids["patent_no"].fillna("").ne("").sum() == line["n_patented_hybrids"]
    assert len(q.patented_progeny(disk, line["id"])) == line["n_patented_progeny"]


def test_a_hybrid_is_linked_once_to_each_parent(disk):
    doubled = disk.execute(
        """SELECT COUNT(*) FROM (SELECT 1 FROM hybrid_links l JOIN sources s ON s.id=l.source_id AND s.code != 'g2f'
           GROUP BY l.inbred_id, UPPER(l.hybrid_name) HAVING COUNT(*) > 1)"""
    ).fetchone()[0]
    assert doubled == 0


def test_a_line_joined_to_another_is_found_under_both_names(disk):
    for row in read_same_line():
        assert disk.execute(
            "SELECT 1 FROM inbreds WHERE canonical_name=?", (name_key(row["other"]),)
        ).fetchone() is None, row
        assert q.get_inbred(disk, row["other"])["canonical_name"] == name_key(row["keep"]), row


def test_corrected_pedigrees_are_on_file(disk):
    for row in read_corrections():
        assert _line(disk, row["line"])["pedigree_raw"] == row["pedigree"]


def test_joining_moves_progeny_and_hybrids_to_the_kept_line(db):
    db.execute("INSERT INTO inbreds (canonical_name, display_name, slug, is_stub) VALUES ('PH1V5TX','PH1V5TX','ph1v5tx',1)")
    wrong, right = _line(db, "PH1V5TX")["id"], _line(db, "PH1V5T")
    child = db.execute("SELECT child_id FROM pedigree_edges WHERE parent_id=? LIMIT 1", (right["id"],)).fetchone()[0]
    pedigree = db.execute("SELECT pedigree_raw FROM inbreds WHERE id=?", (child,)).fetchone()[0]
    db.execute("UPDATE pedigree_edges SET parent_id=?, parent_name='PH1V5TX' WHERE parent_id=? AND child_id=?",
               (wrong, right["id"], child))
    db.execute("UPDATE inbreds SET pedigree_raw=REPLACE(pedigree_raw,'PH1V5T','PH1V5TX'), "
               "female_parent_id=NULL, male_parent_id=NULL WHERE id=?", (child,))
    compute_status_and_metrics(db)
    assert _line(db, "PH1V5T")["n_patented_progeny"] == right["n_patented_progeny"] - 1
    row = {"keep": "PH1V5T", "other": "PH1V5TX", "kind": "misread", "basis": "test"}
    assert (merge_same_lines(db, [row]), merge_same_lines(db, [row])) == (1, 0)
    compute_status_and_metrics(db)
    assert _line(db, "PH1V5T")["n_patented_progeny"] == right["n_patented_progeny"]
    assert db.execute("SELECT pedigree_raw FROM inbreds WHERE id=?", (child,)).fetchone()[0] == pedigree


def test_rebuilding_links_changes_nothing_the_second_time(db):
    def links():
        return sorted(tuple(r) for r in db.execute(
            "SELECT inbred_id, IFNULL(hybrid_id,0), hybrid_name, IFNULL(other_parent_id,0) FROM hybrid_links"))

    before = links()
    rebuild_hybrid_links(db)
    assert links() == before


def test_the_catalog_keeps_the_patented_hybrid_column(disk):
    lines = q.enrich_catalog(disk, q.inbred_catalog(disk, q="I294213"))
    assert lines.set_index("display_name").loc["I294213", "n_patented_hybrids"] > 30


@pytest.mark.parametrize(
    "typed, opens",
    [("LH123HT", "LH123"), ("DK3IIH6", "3IIH6"), ("NK787", "787"), ("ZM3323", "3323"), ("DK78010", "78010"),
     ("CR24", "NP2771"), ("948", "NP948"), ("982", "NP982"), ("991", "NP991"), ("993", "NP993"), ("NP807", "807"),
     ("1PHSHT39", "1PSHT39")],
)
def test_a_second_name_opens_the_line_it_belongs_to(disk, typed, opens):
    assert _line(disk, typed) is None
    first = q.search_lookup(disk, typed).iloc[0]
    assert (first["kind"], first["name"]) == ("inbred", opens)
    assert q.get_inbred(disk, typed)["display_name"] == opens


def test_a_hybrid_certificate_is_not_filed_under_its_parents(disk):
    assert _line(disk, "A7595") is None
    assert _line(disk, "aF16")["pedigree_raw"] == "LH82>2>HSJ"
    held = disk.execute("SELECT inbred_id, hybrid_id FROM protection WHERE number='200900317'").fetchall()
    assert [(r[0], r[1]) for r in held] == [(None, q.get_hybrid(disk, "PP79702")["id"])]
    assert not disk.execute("SELECT 1 FROM traits WHERE source_ref='PVP200900317'").fetchone()
    first = q.search_lookup(disk, "A7595").iloc[0]
    assert (first["kind"], first["name"]) == ("hybrid", "PP79702")


@pytest.mark.parametrize("name, progeny", [("NP948", 1), ("NP982", 3), ("NP993", 2), ("1PSHT39", 0)])
def test_a_joined_line_holds_each_record_once(disk, name, progeny):
    line = _line(disk, name)
    assert line["n_patented_progeny"] == progeny
    for table, columns in (("protection", "kind, number"), ("traits", "trait_code, source_ref, environment, value_num")):
        assert not disk.execute(
            "SELECT 1 FROM {} WHERE inbred_id=? GROUP BY {} HAVING COUNT(*) > 1".format(table, columns), (line["id"],)
        ).fetchall()
