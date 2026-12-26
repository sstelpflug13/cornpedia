import re
import sqlite3

from cornpedia.hybrid_trials import ability_of, ability_table, choices, comparisons_of, cross, hybrids_of_line
from cornpedia.ingest.hybrid_tables import Trial
from cornpedia.ingest.testcross import Row, deviation_trials, pioneer_pairs
from cornpedia.ingest.trial_rows import FIELDS, check_name, from_hybrid_patent, from_inbred_patent
from scripts.ingest_hybrid_trials import load, set_parents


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


def database(lines):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE hybrids (id INTEGER PRIMARY KEY, name TEXT, slug TEXT, patent_no TEXT, origin TEXT, assignee TEXT, "
        "female_id INTEGER, male_id INTEGER, female_name TEXT, male_name TEXT, pedigree_raw TEXT, maturity_raw TEXT);"
        "CREATE TABLE hybrid_links (inbred_id INTEGER, hybrid_id INTEGER, other_parent_id INTEGER);"
        "CREATE TABLE hybrid_parents_found (hybrid TEXT, line TEXT);"
        "CREATE TABLE protection (number TEXT, inbred_id INTEGER, kind TEXT, assignee TEXT, issue_date TEXT, application_date TEXT);"
        "CREATE TABLE inbreds (id INTEGER PRIMARY KEY, display_name TEXT, slug TEXT, germplasm_origin TEXT, pool TEXT, "
        "maturity_rm REAL, protection_status TEXT DEFAULT 'on-patent', maturity_raw TEXT, maturity_basis TEXT DEFAULT 'number', "
        "maturity_est REAL, maturity_est_from TEXT, maturity_est_n INTEGER, maturity_est_low REAL, maturity_est_high REAL, "
        "female_parent_id INTEGER, male_parent_id INTEGER, is_stub INTEGER DEFAULT 0);")
    conn.executemany("INSERT INTO inbreds (id, display_name, slug, germplasm_origin, pool, maturity_rm) VALUES (?, ?, lower(?), 'Monsanto', ?, ?)",
                     [(i, name, name, pool, rm) for i, (name, pool, rm) in enumerate(lines, 1)])
    return conn


def test_lines_are_ranked_by_what_they_bring_to_their_hybrids():
    females, males = ["CV{}".format(i) for i in range(1, 7)], ["I{}".format(i) for i in range(1, 7)]
    conn = database([(n, "SS", 105 + i) for i, n in enumerate(females)] + [(n, "NSS", 105 + i) for i, n in enumerate(males)] + [("CV99", "SS", None)])
    rows, n = [], 0
    crosses = [(f, m) for f in females for m in males] + [("CV99", "I1"), ("CV99", "I2")]
    for n, (f, m) in enumerate(crosses):
        name = "CH{}".format(100000 + n)
        conn.execute("INSERT INTO hybrids VALUES (?, ?, lower(?), ?, 'Monsanto', '', NULL, NULL, ?, ?, ?, NULL)", (n, name, name, str(n), f, m, f + " / " + m))
        gain = {"CV3": 12}.get(f, 0) + {"I4": -12}.get(m, 0) + n % 3
        rows += from_hybrid_patent(str(n), name, "Bayer", [trial("a", "x", True, 200 + gain), trial("a", "DKC61-72", False, 200)])
    load(conn, [{f: str(r.get(f, "")) for f in FIELDS} for r in rows])
    top = ability_table(conn, "Bayer", "trials")
    assert top["line"].iloc[0] == "CV3" and top["line"].iloc[-1] == "I4" and len(top) == 12
    assert "CV99" not in set(top["line"])  # no maturity on file, so no like lines to hold it against
    basis, placed = ability_of(conn, 3)
    assert basis == "trials" and placed["Grain"][0]["above"] > 0.9 and placed["Grain"][0]["hybrids"] == 6
    assert choices(conn) == {}  # twelve are too few to offer
    assert set(hybrids_of_line(conn, "CV3")["parents"]) == {"CV3 × " + m for m in males}
    assert len(comparisons_of(conn, hybrid="CH100003")) == 2


def test_parents_told_from_trials_replace_the_patents_codes():
    conn = database([("PH6WA", "SS", 109), ("PH8CW", "NSS", 108), ("GE568038", None, None), ("GE616490", None, None)])
    conn.execute("INSERT INTO hybrids VALUES (7, '34D71', '34d71', '3', 'Pioneer', '', 3, 4, 'GE568038', 'GE616490', 'GE568038 / GE616490', '108')")
    conn.executemany("INSERT INTO hybrid_links VALUES (?, 7, ?)", [(3, 4), (4, 3)])
    for _ in range(2):  # running it again changes nothing
        conn.execute("DELETE FROM hybrid_parents_found")
        set_parents(conn, {"34D71": frozenset({"PH8CW", "PH6WA"})})
        assert tuple(conn.execute("SELECT female_id, male_id, female_name, male_name FROM hybrids").fetchone()) == (1, 2, "PH6WA", "PH8CW")
        assert {tuple(r) for r in conn.execute("SELECT inbred_id, other_parent_id FROM hybrid_links")} == {(1, 2), (2, 1)}


def test_a_hybrid_is_always_called_by_its_parents():
    assert cross("Hybrid with PH1AB", {})[1] == "PH1AB × a line the patent does not name"
    assert cross("Hybrid with PH1AB (2)", {})[1] == "PH1AB × a line the patent does not name (no. 2)"
    assert cross("34D71", {"34D71": ("PH6WA", "PH8CW")}) == ("34D71", "PH6WA × PH8CW")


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
