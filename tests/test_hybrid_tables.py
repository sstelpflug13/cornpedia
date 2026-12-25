"""Trial tables of hybrid patents: the four layouts and the common scale."""

from cornpedia.ingest.hybrid_tables import (_blocks, agreed, blup_table, common, hybrid_name, paired_table, same_hybrid,
                                            selected_table, settle)
from cornpedia.ingest.testcross import crosses, deviation_trials, placed, plain_rows, ratio_trials


def rows(text):
    return placed(text)


def test_scales_run_the_same_way():
    assert common("SDV", "10 minus", 3.0) == 7.0      # Bayer: 1 is best
    assert common("STLPCN", "100 minus", 96.0) == 4.0  # Pioneer: percent not lodged
    assert common("PHT", "inches", 100.0) == 254.0
    assert common("GDUSHD", "times 10", 131.8) == 1318.0


def test_names():
    assert hybrid_name("PO825") == "P0825"
    assert hybrid_name("DKCS5-12") == "DKC55-12"
    assert hybrid_name("34FO7") == "34F07"
    assert same_hybrid("XO8H824", "X08H824") and not same_hybrid("X08H825", "X08H824")


def test_lost_decimal_points_need_one_answer():
    assert settle("105", "106", "-01", 5, 45) == (10.5, 10.6)
    assert settle("20.0", "19.6", "9.9") is None


def test_bayer_rows_need_the_deviation():
    table = rows("""HYBRID       YLD     MST     STLP    PHT     EHT     SDV
CH565013     206.7   10.5    5.9     92.6    41.5    3.7
DKC54-53     195.1   10.6    7.9     93.3    41.0    4.2
Deviation    11.6    -0.1    -2.0    -0.7    9.9     -0.5""")
    found = {(r.entry, r.code): r.printed for r in selected_table(table, "CH565013")}
    assert found[("DKC54-53", "YLD")] == 195.1
    assert ("DKC54-53", "EHT") not in found  # 41.5 - 41.0 is not 9.9


def test_paired_report_keeps_locations():
    table = rows("""Variety #1: X7H292
Variety #2: 33H25
          YIELD    GLFSPT   MST
          BU/A     SCORE    PCT
Stat      ABS      ABS      ABS
Mean1     207.0    4.3      20.0
Mean2     209.7    5.0      19.6
Locs      73       4        73
Diff      -2.7     -0.8     -0.3""")
    found, other = paired_table(table, "X7H292")
    assert other == "33H25"
    assert ("33H25", "YIELD", 209.7, 73) in {(r.entry, r.code, r.printed, r.locations) for r in found}


def test_blup_needs_two_readings_or_a_clear_one():
    text = """             PLTHT          MST
             BLUP    SE     BLUP    SE
X08H824      98.3    0.6    19.0    0.2
P0909        102.3   0.4    208     0.1"""
    one = blup_table(rows(text), "X08H824")
    for line in one:
        assert line.layout == "blup"
    trials = {(t.entry, t.trait): t for t in agreed({"halves": one}, "X08H824")}
    assert trials[("P0909", "plant_height")].value == 259.84
    assert ("P0909", "moisture") not in trials
    trials = {(t.entry, t.trait): t for t in agreed({"halves": one, "cut": one}, "X08H824")}
    assert trials[("P0909", "moisture")].value == 20.8


def test_testcross_rows_prove_themselves():
    text = """Overall comparisons: Year 1, field trials, 25 reps
DKC55-20RIB          209.6 17.0    12.3 55.7 0.2     4.2 4.1      9.5     4.7
Control Hybrid 1        198.4 18.0    15.2 56.7 04 0.2 4.0      9.7     5.0
Experimental Hybrid 1 207.5 18.1     11.5 57.5 0.5     0.6 3.8     9.8     5.6"""
    found = {(r.entry, r.trait): r for r in ratio_trials([text, text], "KL5")}
    assert found[("DKC55-20RIB", "yield")].value == 209.6 and found[("DKC55-20RIB", "yield")].named
    assert found[("Experimental hybrid 1", "moisture")].own
    assert ("Control hybrid 1", "yield") not in found  # the ratio does not work out


def test_a_missed_row_does_not_move_the_comparison():
    whole = ["OWN", "P1", "P2", "OWN", "P3"]
    parts = {("w", "1L", 1): whole, ("w", "1L", 2): whole, ("w", "1L", 3): ["P1", "P2", "OWN", "P3"], ("w", "1L", 4): ["OWN", "P1", "OWN", "P3"]}
    where = _blocks(parts, "OWN")
    assert [where[("w", "1L", 3, k)] for k in (1, 2, 3, 4)] == ["1.1", "1.1", "1.2", "1.2"]
    assert [where[("w", "1L", 4, k)] for k in (1, 2, 3, 4)] == ["1.1", "1.1", "1.2", "1.2"]


def test_a_leading_zero_is_a_tenth():
    assert settle("09", "14", "-05", 0, 110) == (0.9, 1.4)


def test_small_breeders_print_one_hybrid_to_a_row():
    page = """TABLE 4
    P9998AM 46 216.0 19.2 56.5 2.2
    TR6254 x BSQ033 44 228.8 19.8 53.9 3.1"""
    rows = plain_rows([page, page], "BSQ033")
    assert {(r.entry, r.own, r.trait, r.value) for r in rows} >= {
        ("P9998AM", False, "yield", 216.0), ("Hybrid of BSQ033", True, "yield", 228.8), ("Hybrid of BSQ033", True, "moisture", 19.8)}
    assert plain_rows([page], "BSQ033") == []  # one reading is not enough


def test_ratio_before_moisture_is_not_taken_for_moisture():
    page = """TABLE 2
    EX 1742 236.0 12.0 203 0.0 57.8
    BHH069 232.5 10.9 218 0.0 56.5"""
    water = [r.value for r in plain_rows([page, page], "BHH069") if r.trait == "moisture"]
    assert water == [20.3, 21.8]


def test_a_cross_is_compared_with_other_crosses_by_difference():
    page = """Comparative Data for a Hybrid Having LH249
    as One Inbred Parent
    LH249 X LH273 193 17.4 11.04 3 2 0 114
    LH236 X LH273 1 -2.6 1.49 -1 -1 0 3
    LH245 X LH279 -9 -0.7 0.96 -2 0 0 9"""
    rows = {(r.entry, r.trait): r.value for r in crosses([page, page], "LH249")}
    assert rows[("LH249 x LH273", "yield")] == 193
    assert (rows[("LH236 x LH273", "yield")], rows[("LH236 x LH273", "moisture")]) == (192, 20.0)
    assert ("LH245 x LH279", "yield") not in rows  # its ratio does not add up


def test_an_unknown_head_keeps_its_column():
    page = """Comparative Data for NB4101, a Hybrid Having I226276 as One Inbred Parent
    Compared YLD ZZQ STLP RTLP PHT
    NB4101 171.05 8.54 3.36 1.54 95.6
    DKC40-56 168.38 8.30 2.46 1.34 96.9
    Dev. 2.67 0.24 0.9 0.2 -1.3"""
    rows = {(r.entry, r.trait): r.value for r in deviation_trials([page])}
    assert rows[("NB4101", "stalk_lodging")] == 3.36 and rows[("DKC40-56", "yield")] == 168.38
