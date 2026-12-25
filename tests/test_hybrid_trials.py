import sqlite3

from cornpedia.hybrid_trials import choices, comparisons_of, ranking, ranks_of
from cornpedia.ingest.hybrid_tables import Trial
from cornpedia.ingest.testcross import Row
from cornpedia.ingest.trial_rows import FIELDS, check_name, from_hybrid_patent, from_inbred_patent
from scripts.ingest_hybrid_trials import load


def trial(block, entry, own, value, trait="yield"):
    return Trial("selected", block, entry, own, trait, value, "bu/ac", None, None, "", "YLD")


def test_names_that_are_not_hybrids_are_dropped():
    assert check_name("DKC61-72", "Bayer") == "DKC61-72"
    assert check_name("DKC55-55-08", "Bayer") == "DKC55-08"  # a line number in the margin
    assert check_name("2254", "Bayer") == "" and check_name("PLANT", "Pioneer") == ""
    assert check_name("P1018YHR", "Pioneer") == "P1018YHR"  # the trait suffix stays


def test_a_value_beside_nothing_is_not_kept():
    rows = from_hybrid_patent("1", "CH1", "Bayer", [
        trial("a", "CH1", True, 200), trial("a", "DKC61-72", False, 190), trial("b", "CH1", True, 210)])
    assert [(r["comparison"], r["hybrid"], r["yield"]) for r in rows] == [
        ("selected a", "CH1", "200"), ("selected a", "DKC61-72", "190")]


def test_numbered_checks_do_not_link_patents(tmp_path):
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE hybrids (id INTEGER, name TEXT, slug TEXT, patent_no TEXT, origin TEXT, assignee TEXT, female_name TEXT, male_name TEXT);"
        "CREATE TABLE protection (number TEXT, inbred_id INTEGER, kind TEXT, assignee TEXT);"
        "CREATE TABLE inbreds (id INTEGER, germplasm_origin TEXT);")
    rows = []
    for i in range(12):
        conn.execute("INSERT INTO hybrids VALUES (?, ?, ?, ?, 'Monsanto', '', '', '')", (i, f"CH1000{i:02d}", f"ch{i}", str(i)))
        rows += from_hybrid_patent(str(i), f"CH1000{i:02d}", "Bayer", [
            trial("a", "x", True, 200 + i), trial("a", "DKC61-72", False, 200)])
    for n in ("98", "99"):
        rows += from_inbred_patent(n, "KW1", "KWS", [
            Row("t", "Experimental hybrid 1", True, False, "yield", 200, "bu/ac", 0),
            Row("t", "Control hybrid 1", False, False, "yield", 190, "bu/ac", 0)])
    load(conn, [{f: str(r.get(f, "")) for f in FIELDS} for r in rows])
    top = ranking(conn, "Bayer", "yield")
    assert list(top["hybrid"][:2]) == ["CH100011", "CH100010"] and len(top) == 13
    assert choices(conn) == {}  # thirteen are too few to offer
    assert conn.execute("SELECT count(*) FROM hybrid_ranks WHERE hybrid LIKE 'Control%'").fetchone()[0] == 0
    assert ranks_of(conn, "CH100011")["Grain"][0]["above"] > 0.9
    assert len(comparisons_of(conn, hybrid="CH100003")) == 2 and len(comparisons_of(conn, line="KW1")) == 4
