import re
import sqlite3

from cornpedia.hybrid_trials import choices, comparisons_of, ranking, ranks_of
from cornpedia.ingest.hybrid_tables import Trial
from cornpedia.ingest.testcross import Row, deviation_trials, pioneer_pairs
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
        "CREATE TABLE inbreds (id INTEGER, display_name TEXT, slug TEXT, germplasm_origin TEXT);")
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


def words(*lines):
    """A page as the reader returns it: every word at the place it has in these lines."""
    return [[[m.start() * 20, len(m.group()) * 20, 0, 96, m.group()] for m in re.finditer(r"\S+", line)] for line in lines]


REPORT = """Variety #1: HYBRID CONTAINING PH1AB
Variety #2: {}
        YIELD     MST       TSTWT     PLTHT     EARHT
        BU/A      PCT       LB/BU     CM        CM
Mean1   {:<10}{:<10}{:<10}{:<10}{:<10}
Mean2   {:<10}{:<10}{:<10}{:<10}{:<10}
Locs    28        33        31        15        15
Diff    {:<10}{:<10}{:<10}{:<10}{:<10}"""


def report(check, own, other):
    return REPORT.format(check, *own, *other, *(round(a - b, 1) for a, b in zip(own, other))).split("\n")


def test_pioneer_hybrids_of_a_line_are_told_apart_by_their_means():
    first, second = (193.4, 21.7, 55.7, 291.8, 116.2), (185.1, 16.9, 56.9, 274.1, 112.9)
    page = words(*report("33K39", first, (194.4, 21.8, 56.6, 317.6, 138.1)), *report("33D11", first, (192.4, 21.6, 55.1, 299.8, 122.7)),
                 *report("38H67", second, (180.2, 16.1, 55.0, 280.0, 110.4)))
    rows = pioneer_pairs({"W": {"1": page}}, "PH1AB")
    beside = {r.trial.split(" and paired ")[-1].split(" and ")[-1]: r.entry for r in rows if r.own}
    assert beside == {"33K39": "Hybrid with PH1AB", "33D11": "Hybrid with PH1AB", "38H67": "Hybrid with PH1AB (2)"}
    assert {r.value for r in rows if r.trait == "yield" and not r.own} == {194.4, 192.4, 180.2}


def test_inbred_beside_inbred_is_no_hybrid_trial():
    page = words("PAIRED INBRED COMPARISON REPORT", *report("33K39", (90.1, 21.7, 55.7, 191.8, 76.2), (80.1, 21.8, 56.6, 217.6, 88.1)))
    page = [line for line in page if "CONTAINING" not in str(line)]
    assert pioneer_pairs({"W": {"1": page}}, "PH1AB") == []


def test_dekalb_heads_printed_over_their_units():
    page = words("Comparative Data for CH892646, a Hybrid Having CV609128 as One Inbred Parent",
                 "                 YLD     MST                      SV      PHT     EHT     SG      TST",
                 "HYBRID   SI%C    BU      PTS     STL%    RTL%     RAT     INCH    INCH    RAT     LBS",
                 "CH892646 99.1    177.88  9.34    2.21    0.56     3.19    94.44   43.00   4.87    57.41",
                 "DKC41-64 98.0    180.03  9.29    1.97    1.04     3.50    91.56   41.35   4.34    57.75",
                 "DIFF     1.1     -2.15   0.05    0.24    -0.48    -0.31   2.88    1.65    0.53    -0.34")
    got = {(r.entry, r.trait): r.value for r in deviation_trials([page])}
    assert got["CH892646", "yield"] == 177.88 and got["DKC41-64", "test_weight"] == 57.75
    assert got["CH892646", "yield_per_moisture"] == 9.34  # headed moisture points, but far too low for moisture
    assert got["DKC41-64", "root_lodging"] == 1.04 and got["DKC41-64", "plant_height"] == round(91.56 * 2.54, 2)


def test_a_test_weight_far_from_its_trial_is_a_misreading():
    rows = from_inbred_patent("1", "CB1", "Limagrain", [
        Row("t", h, h == "own", False, "test_weight", v, "lb/bu", 0) for h, v in (("own", 53.6), ("a", 63.0), ("b", 54.8), ("c", 53.5))])
    assert {r["hybrid"]: r.get("test_weight") for r in rows if "test_weight" in r} == {"own": "53.6", "b": "54.8", "c": "53.5"}
