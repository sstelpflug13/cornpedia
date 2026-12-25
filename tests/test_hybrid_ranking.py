from cornpedia.hybrid_ranking import Seen, estimates, groups, rank


def test_hybrids_that_never_met_are_ordered_through_a_shared_check():
    rows = [Seen("a", "new1", 210), Seen("a", "check", 200), Seen("b", "new2", 165), Seen("b", "check", 170)]
    found = {r.hybrid: r for r in rank(rows, smallest=3)}
    assert found["new1"].rank == 1 and found["check"].rank == 2 and found["new2"].rank == 3


def test_the_level_of_a_comparison_does_not_matter():
    low = [Seen("a", "x", 100), Seen("a", "y", 90), Seen("b", "y", 200), Seen("b", "z", 190)]
    high = [r._replace(value=r.value + 50) if r.comparison == "b" else r for r in low]
    assert abs(estimates(low)[1] - estimates(high)[1]).max() < 1e-9


def test_unconnected_hybrids_are_kept_apart():
    rows = [Seen("a", "x", 1), Seen("a", "y", 2), Seen("b", "p", 3), Seen("b", "q", 4), Seen("b", "r", 4)]
    assert [len({r.hybrid for r in g}) for g in groups(rows)] == [3, 2]
    assert {r.hybrid for r in rank(rows, smallest=3)} == {"p", "q", "r"}


def test_more_comparisons_give_a_smaller_error():
    rows = [Seen(i, "often", 10 + i % 2) for i in range(8)] + [Seen(i, "check", 8) for i in range(8)]
    rows += [Seen(99, "once", 12), Seen(99, "check", 8)]
    found = {r.hybrid: r for r in rank(rows, smallest=3)}
    assert found["often"].error < found["once"].error
