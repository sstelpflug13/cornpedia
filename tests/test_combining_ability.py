import numpy as np

from cornpedia.combining_ability import Seen, abilities, beside_like_lines, largest_group
from cornpedia.ingest.gca_tables import abilities as printed
from cornpedia.ingest.gca_tables import tester_pairs as pairs_in
from cornpedia.ingest.same_trials import name_hybrids


def test_the_effect_of_each_parent_is_recovered():
    rng = np.random.default_rng(1)
    effect = {**{"F%d" % i: rng.normal(0, 8) for i in range(12)}, **{"M%d" % i: rng.normal(0, 8) for i in range(12)}}
    rows = []
    for n in range(150):
        f, m = "F%d" % rng.integers(12), "M%d" % rng.integers(12)
        field = rng.normal(180, 20)  # every comparison has its own level, which must not count
        rows.append(Seen(n, f + m, (f, m), field + effect[f] + effect[m] + rng.normal(0, 3)))
        rows.append(Seen(n, "check", (), field + rng.normal(0, 3)))
    got = {a.line: a for a in abilities(rows)}
    assert np.corrcoef([got[n].value for n in effect], list(effect.values()))[0, 1] > 0.95
    assert got["F1"].hybrids == len({r.entry for r in rows if "F1" in r.parents})


def test_lines_that_nothing_connects_are_left_out():
    rows = [Seen(1, "a", ("P1", "P2"), 1), Seen(1, "b", ("P1", "P3"), 2), Seen(2, "c", ("P8", "P9"), 3), Seen(2, "d", (), 4)]
    assert {p for r in largest_group(rows) for p in r.parents} == {"P1", "P2", "P3"}


def test_maturity_is_taken_out_and_a_lone_late_line_is_not_judged_by_a_curve():
    rm = [90 + i / 4 for i in range(100)] + [135]
    height = [250 + (r - 90) for r in rm[:-1]] + [276]
    left = beside_like_lines(height, rm, [2010] * 101, ["SS", "NSS"] * 50 + ["SS"])
    assert max(abs(left)) < 5


def test_printed_breeding_values_need_two_readings_that_agree():
    page = ["Breeding values, BLUP", "YIELD 201.4", "PLTHT 110.0", "STKLDG 95.0"]
    other = ["Breeding values, BLUP", "YIELD 201.4", "PLTHT 110.0", "STKLDG 85.0"]
    assert {(a.trait, a.value) for a in printed([page, other])} == {("yield", 201.4), ("plant_height", 279.4)}


def test_a_tester_table_counts_when_its_sums_agree():
    page = ["Average inbred by tester performance", "REPS 40 40", "PH1AB 180 104 20", "PH2CD 173 100 21", "DIFF 7 4 1"]
    names = {"PH1AB", "PH2CD"}
    pair, = pairs_in([page], "PH1AB", lambda t: t if t in names else "")
    assert pair[:4] == ("PH1AB", "PH2CD", 180, 173)
    page[-1] = "DIFF 9 4 1"
    assert pairs_in([page], "PH1AB", lambda t: t if t in names else "") == []


TRAITS = ("yield", "moisture", "test_weight", "plant_height", "ear_height")


def table(patent, subject, hybrid, values, check):
    base = {"patent": patent, "subject": subject, "comparison": "1"}
    return [{**base, "hybrid": hybrid, "own": "1", **dict(zip(TRAITS, values))}, {**base, "hybrid": "33T56", "own": "0", **dict(zip(TRAITS, check))}]


def test_one_trial_in_three_patents_names_both_parents():
    own, check = ("190.1", "20.3", "56.2", "280.5", "110.2"), ("185.7", "21.0", "55.9", "275.1", "108.8")
    other = ("191.0", "20.9", "56.0", "281.5", "111.2")
    rows, parents = name_hybrids(
        table("1", "PH8CW", "Hybrid with PH8CW", own, check) + table("2", "PH6WA", "Hybrid with PH6WA", own, check)
        + table("3", "34D71", "34D71", own, check) + table("4", "PH5XX", "Hybrid with PH5XX", other, check), TRAITS)
    assert parents == {"34D71": frozenset({"PH8CW", "PH6WA"})}
    assert [r["hybrid"] for r in rows if r["own"] == "1"] == ["34D71", "34D71", "34D71", "Hybrid with PH5XX"]
