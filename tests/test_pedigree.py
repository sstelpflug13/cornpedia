import pytest

from cornpedia.ingest.captures import (
    pioneer_hybrid_code,
    resolve_pioneer_selection,
)
from cornpedia.pedigree import opposite_admixture, parse_pedigree, pretty_pedigree


def test_biparental():
    p = parse_pedigree("CI187-2 / C103")
    assert p.ok and p.kind == "biparental"
    assert p.female == "CI187-2" and p.male == "C103"


def test_nested_threeway():
    """A / (B / C) is a three-way: 50% A + 25% B + 25% C."""
    p = parse_pedigree("A / (B / C)")
    assert p.ok and p.kind == "threeway"
    by = {x.name: x.contribution for x in p.parents}
    assert abs(by["A"] - 0.5) < 1e-9
    assert abs(by["B"] - 0.25) < 1e-9
    assert abs(by["C"] - 0.25) < 1e-9


def test_16iul2_threeway():
    """16IUL2 = 01IBH2 / (MM402A / MM501D) → 50 / 25 / 25."""
    p = parse_pedigree("01IBH2 / (MM402A / MM501D)")
    assert p.kind == "threeway"
    by = {x.name: x.contribution for x in p.parents}
    assert abs(by["01IBH2"] - 0.5) < 1e-9
    assert abs(by["MM402A"] - 0.25) < 1e-9
    assert abs(by["MM501D"] - 0.25) < 1e-9
    flipped = parse_pedigree("(MM402A / MM501D) / 01IBH2")
    by2 = {x.name: x.contribution for x in flipped.parents}
    assert abs(by2["01IBH2"] - 0.5) < 1e-9
    assert abs(by2["MM402A"] - 0.25) < 1e-9


def test_star2_is_bc1():
    """*2 is BC1 = 75% recurrent. A<2<B and B>2>A and B*2/A are the same."""
    star = parse_pedigree("01INL1*2 / M3ZN-1")
    lt = parse_pedigree("M3ZN-1<2<01INL1")
    gt = parse_pedigree("01INL1>2>M3ZN-1")
    for p in (star, lt, gt):
        rec = [x for x in p.parents if x.role == "recurrent"][0]
        don = [x for x in p.parents if x.role == "donor"][0]
        assert rec.name == "01INL1"
        assert don.name == "M3ZN-1"
        assert abs(rec.contribution - 0.75) < 1e-9
        assert abs(don.contribution - 0.25) < 1e-9
    assert pretty_pedigree("M3ZN-1<2<01INL1") == "01INL1*2 / M3ZN-1"
    assert pretty_pedigree("01INL1>2>M3ZN-1") == "01INL1*2 / M3ZN-1"


def test_backcross_doses():
    p = parse_pedigree("Mt42<4<B14")
    assert p.ok and p.kind == "backcross"
    rec = [x for x in p.parents if x.role == "recurrent"][0]
    assert rec.name == "B14"
    assert abs(rec.contribution - 0.9375) < 1e-6


def test_population_not_forced():
    p = parse_pedigree("BSSS-C5")
    assert p.kind == "population"
    assert not p.ok


def test_pioneer_selection_is_hybrid_female():
    assert pioneer_hybrid_code("P3180 Selection") == "P3180"
    assert pioneer_hybrid_code("P3358 plant selection") == "P3358"
    assert pioneer_hybrid_code("Pioneer 3369 Selection") == "P3369"
    assert pioneer_hybrid_code("Coker71 selection") is None
    assert resolve_pioneer_selection("P3180 Selection") == "PHW52"
    assert resolve_pioneer_selection("P3358 Selection") == "PHG39"
    assert resolve_pioneer_selection("P3394 Selection") == "PHP38"
    assert resolve_pioneer_selection("P3358 plant selection") == "PHG39"


def test_p3737_selection_is_self_of_hybrid():
    """P3737 is ½ PHG29 + ½ PHG47, not the female-only rule."""
    assert resolve_pioneer_selection("P3737 Selection") == "P3737"
    assert resolve_pioneer_selection("P3737") is None  # not a Selection token


def test_p3535_selection_is_self_of_hybrid():
    """Pioneer 3535 is the Lancaster hybrid LH123 was selfed from."""
    assert resolve_pioneer_selection("P3535 Selection") == "P3535"


def test_lh123ht_walks_to_lh123_founder():
    """LH123HT = LH123. LH185 = LH59 / LH123HT → ½ LH123. LH51 → Mo17."""
    from cornpedia.pedigree import founder_contributions

    mo17, oh43, p3535, lh123, lh123ht, lh51, lh59, lh185 = range(1, 9)
    edges = {
        p3535: [(mo17, 0.5), (oh43, 0.5)],
        lh123: [(p3535, 1.0)],
        lh123ht: [(lh123, 1.0)],
        lh51: [(mo17, 1.0)],
        lh185: [(lh59, 0.5), (lh123ht, 0.5)],
    }
    near = {lh123: "LH123", mo17: "Mo17", oh43: "Oh43"}
    got_185 = founder_contributions(edges, near, lh185)
    assert abs(got_185[lh123] - 0.5) < 1e-9
    assert mo17 not in got_185  # walk stops at LH123
    got_ht = founder_contributions(edges, near, lh123ht)
    assert abs(got_ht[lh123] - 1.0) < 1e-9
    got_51 = founder_contributions(edges, near, lh51)
    assert abs(got_51[mo17] - 1.0) < 1e-9
    # Deep walk through the industry founder still sees the Lancaster split.
    core = {mo17: "Mo17", oh43: "Oh43"}
    deep_123 = founder_contributions(edges, core, lh123)
    assert abs(deep_123[mo17] - 0.5) < 1e-9
    assert abs(deep_123[oh43] - 0.5) < 1e-9


def test_founder_walk_stops_at_listed_founders():
    from cornpedia.pedigree import founder_contributions

    # Near walk: 3IIH6 is ½ PHG29 + ½ PHG47 (industry founders are terminals).
    phg29, phg47, p3737, child, b14 = 1, 2, 3, 4, 99
    edges = {
        phg29: [(b14, 0.5)],
        p3737: [(phg29, 0.5), (phg47, 0.5)],
        child: [(p3737, 1.0)],
    }
    near = {phg29: "PHG29", phg47: "PHG47", b14: "B14"}
    got = founder_contributions(edges, near, child)
    assert abs(got[phg29] - 0.5) < 1e-9
    assert abs(got[phg47] - 0.5) < 1e-9
    assert b14 not in got


def test_deep_walk_through_php02_to_b14():
    """PHP02 is NSS but carries residual B14 if you keep walking."""
    from cornpedia.pedigree import founder_contributions

    php02, phg47, p3751, child, b14, other = 1, 2, 3, 4, 99, 100
    edges = {
        php02: [(b14, 0.1876), (other, 0.8124)],
        p3751: [(php02, 0.5), (phg47, 0.5)],
        child: [(p3751, 1.0)],
    }
    core_only = {b14: "B14"}  # walk through PHP02 / PHG47
    got = founder_contributions(edges, core_only, child)
    assert abs(got[b14] - 0.5 * 0.1876) < 1e-9
    php02_own = founder_contributions(edges, core_only, php02)
    assert abs(php02_own[b14] - 0.1876) < 1e-9


def test_lh59_lh38_h99_walk_to_mo17_oh43():
    """LH38 = Oh43. H99 = Oh43. LH59 = ¾ Mo17 + ¼ H99. LH185 = LH59 / LH123."""
    from cornpedia.pedigree import founder_contributions

    mo17, oh43, h99, lh38, lh59, lh123, lh185 = 1, 2, 3, 4, 5, 6, 7
    edges = {
        h99: [(oh43, 1.0)],
        lh38: [(oh43, 1.0)],
        lh59: [(mo17, 0.75), (h99, 0.25)],
        lh185: [(lh59, 0.5), (lh123, 0.5)],
    }
    near = {mo17: "Mo17", oh43: "Oh43", lh123: "LH123"}
    assert abs(founder_contributions(edges, near, lh38)[oh43] - 1.0) < 1e-9
    assert abs(founder_contributions(edges, near, h99)[oh43] - 1.0) < 1e-9
    got59 = founder_contributions(edges, near, lh59)
    assert abs(got59[mo17] - 0.75) < 1e-9
    assert abs(got59[oh43] - 0.25) < 1e-9
    got185 = founder_contributions(edges, near, lh185)
    assert abs(got185[lh123] - 0.5) < 1e-9
    assert abs(got185[mo17] - 0.375) < 1e-9
    assert abs(got185[oh43] - 0.125) < 1e-9


def test_tropical_donor_fraction():
    """M37AZ-25 as a BC2 donor is 25% Tropical founder."""
    from cornpedia.pedigree import founder_contributions

    trop, rec, child = 1, 2, 3
    edges = {child: [(trop, 0.25), (rec, 0.75)]}
    near = {trop: "M37AZ-25"}
    got = founder_contributions(edges, near, child)
    assert abs(got[trop] - 0.25) < 1e-9


def test_rm_kernel_commercial_prior():
    from cornpedia.analysis.recommend import rm_kernel

    s0, n0 = rm_kernel(2, female_rm=100, male_rm=102)
    s12, n12 = rm_kernel(12, female_rm=100, male_rm=112)
    assert s0 > s12
    assert "80%" in n0
    assert "red flag" in n12
    s_unk, _ = rm_kernel(None)
    assert 0.3 < s_unk < 0.6


def test_opposite_admixture():
    # NSS line with B14 blood → SS admixture
    assert abs(opposite_admixture("NSS", ss_frac=0.25, nss_frac=0.70) - 0.25) < 1e-9
    # SS line that is clean → 0% NSS
    assert opposite_admixture("SS", ss_frac=0.90, nss_frac=0.0) == 0.0
    # unknown pool: minority side
    assert opposite_admixture(None, ss_frac=0.80, nss_frac=0.10) == 0.10


@pytest.mark.parametrize("raw, expected", [
    ("(PH1CN>2>PH3EK) / PH7C6", {"PH1CN": 0.375, "PH3EK": 0.125, "PH7C6": 0.5}),
    ("(FF7013*2 / GX8067) / LH132", {"FF7013": 0.375, "GX8067": 0.125, "LH132": 0.5}),
    ("(WF9 / OH40B) / (38-11>2>L317)", {"WF9": 0.25, "OH40B": 0.25, "38-11": 0.375, "L317": 0.125}),
    ("((A1 / B2) uncoded selection) / C3", {"A1": 0.25, "B2": 0.25, "C3": 0.5}),
])
def test_brackets_hold_a_backcross_together(raw, expected):
    got = {p.name: p.contribution for p in parse_pedigree(raw).parents}
    assert got == expected
