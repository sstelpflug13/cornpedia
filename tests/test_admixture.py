import sqlite3

import pytest

from cornpedia.analysis.admixture import PoolMix, by_decade, crosses_by_decade, pool_on_file
from cornpedia.config import DB_PATH


def _line(iid, pool="unknown", group=None, notes=None, name=None):
    return {"id": iid, "canonical_name": name or "X{}".format(iid), "display_name": name or "X{}".format(iid),
            "slug": str(iid), "pool": pool, "heterotic_group": group, "heterotic_primary": group, "notes": notes,
            "germplasm_origin": "Pioneer", "pedigree_raw": None, "is_stub": 0, "g2f_context": 0, "year": 2001}


def _mix(lines, links):
    return PoolMix({r["id"]: r for r in lines}, [(c, p, "constituent", s) for c, p, s in links])


def test_undisclosed_parent_is_not_counted_as_zero_or_own():
    ss, code, child = _line(1, "SS", "BSSS"), _line(2), _line(3, "SS", "BSSS")
    found = _mix([ss, code, child], [(3, 1, 0.5), (3, 2, 0.5)]).makeup(3)
    assert (found.own, found.opposing, found.unknown) == (0.5, 0, 0.5)


def test_opposing_share_halves_with_each_cross():
    lines = [_line(1, "SS", "BSSS"), _line(2, "NSS", "Iodent"), _line(3, "SS", "BSSS"), _line(4, "SS", "BSSS")]
    mix = _mix(lines, [(3, 1, 0.5), (3, 2, 0.5), (4, 3, 0.5), (4, 1, 0.5)])
    assert mix.makeup(3).opposing == 0.5
    assert mix.makeup(4).opposing == 0.25 and mix.makeup(4).sources == {2: 0.25}


def test_only_a_founder_stands_for_its_unpublished_parents():
    lines = [_line(1), _line(2, "SS", "BSSS"), _line(3, "SS", "BSSS", name="PHG39"), _line(4, "SS", "BSSS"),
             _line(5, "SS", "BSSS"), _line(6, "SS", "BSSS")]
    mix = _mix(lines, [(3, 1, 1.0), (4, 1, 0.5), (4, 2, 0.5), (5, 3, 1.0), (6, 4, 1.0)])
    assert mix.makeup(3).unknown == 1  # its own label never fills in its own pedigree
    assert mix.makeup(5).own == 1
    assert mix.makeup(6).unknown == 0.5


def test_a_pool_with_no_source_or_two_sides_is_not_used():
    assert pool_on_file(_line(1, "SS", "BSSS")) == "SS"
    assert pool_on_file(_line(1, "NSS", "non-BSSS")) == "NSS"
    assert pool_on_file(_line(1, "SS", "BSSS-Unrelated")) == "SS"
    assert pool_on_file(_line(1, "SS", "BSSS-Iodent")) is None
    assert pool_on_file(_line(1, "NSS")) is None
    assert pool_on_file(_line(1, "SS", "BSSS", "Source not verified: heterotic group")) is None


def test_a_loop_in_the_pedigree_ends():
    found = _mix([_line(1, "SS", "BSSS"), _line(2, "SS", "BSSS")], [(1, 2, 1.0), (2, 1, 1.0)]).makeup(1)
    assert found.own + found.opposing + found.unknown == pytest.approx(1)


@pytest.fixture(scope="module")
def shipped():
    conn = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    conn.row_factory = sqlite3.Row
    return PoolMix.from_conn(conn)


def test_shipped_lines_match_their_published_pedigrees(shipped):
    line = {r["display_name"]: i for i, r in shipped.lines.items()}
    assert shipped.makeup(line["PHG39"]).unknown == 1
    self_of_p3737 = shipped.makeup(line["899"])  # PHG29 x PHG47, both Non-Stiff Stalk
    assert (self_of_p3737.own, self_of_p3737.opposing) == (1, 0)
    assert shipped.makeup(line["PH1CN"]).sources[line["PHG47"]] == pytest.approx(0.25)
    # (PHW3B / PHH9H) / (PHVAV / PHH9H): the parent on both sides gives half, not a quarter.
    assert dict(shipped.pedigrees.parents[line["PH256Z"]])[line["PHH9H"]] == pytest.approx(0.5)


def test_a_two_pool_hybrid_gives_half_to_each_side(shipped):
    line = {r["display_name"]: i for i, r in shipped.lines.items()}
    found = shipped.makeup(line["ICI986"])  # bred straight out of P3540, filed BSSS-Iodent
    assert (found.own, found.opposing) == (0.5, 0.5)
    assert shipped.makeup(line["ZS0560"]).opposing == pytest.approx(0.25)  # LH119 / P3540
    assert line["P3737"] not in shipped.two_pool_hybrids and line["P3751"] not in shipped.two_pool_hybrids


def test_p3394_is_php38_by_phn46(shipped):
    line = {r["display_name"]: i for i, r in shipped.lines.items()}
    hybrid = dict(shipped.pedigrees.parents[line["P3394"]])
    assert hybrid == {line["PHP38"]: 0.5, line["PHN46"]: 0.5}
    # PHN46 has some Stiff Stalk ancestry of its own, so it brings less than its full quarter.
    assert shipped.makeup(line["LH331"]).opposing == pytest.approx(0.1875)  # LH74 / P3394
    assert shipped.makeup(line["G3601"]).opposing == pytest.approx(0.125 + 0.1875)  # ZS0560 / 3394
    assert shipped.makeup(line["22DHQ3"]).opposing == 0  # P3394 Selection is the female, PHP38


def test_phv23_follows_its_certificates(shipped):
    line = {r["display_name"]: i for i, r in shipped.lines.items()}
    found = shipped.makeup(line["PHV23"])
    assert found.sources[line["PHG47"]] == pytest.approx(0.5)
    assert line["C103"] not in dict(shipped.pedigrees.parents[line["PH555"]])


def test_pool_calls_agree_with_the_pedigree(shipped):
    line = {r["display_name"]: i for i, r in shipped.lines.items()}
    for name, sister, pool in (("CV931885", "CV565473", "SS"), ("1PABC82", "1PJQU24", "NSS")):
        assert shipped.pedigrees.parents[line[name]] == shipped.pedigrees.parents[line[sister]]
        assert shipped.lines[line[name]]["pool"] == shipped.lines[line[sister]]["pool"] == pool
        found = shipped.makeup(line[name])
        assert found.own > found.opposing
        assert shipped.lines[line[name]]["notes"].startswith("Pool set by Cornpedia")
    assert shipped.lines[line["PH91C"]]["pool"] == "SS"


def test_phk76_counts_for_neither_pool_as_an_ancestor(shipped):
    line = {r["display_name"]: i for i, r in shipped.lines.items()}
    assert shipped.lines[line["PHK76"]]["pool"] == "SS"
    assert shipped.lines[line["PHK76"]]["notes"].startswith("Admixed line, used on both sides")
    found = shipped.makeup(line["PHPR5"])  # PHK76 / PHW52
    assert found.unknown == pytest.approx(0.5) and found.own == pytest.approx(0.5)


def test_an_old_cross_is_not_a_new_one(shipped):
    line = {r["display_name"]: i for i, r in shipped.lines.items()}
    assert shipped.new_cross(line["PH1CN"]) is True
    assert shipped.new_cross(line["PH42B"]) is False and shipped.makeup(line["PH42B"]).opposing > 0.2
    entries = shipped._entries(line["PH42B"], "SS")
    assert sum(entries.values()) == pytest.approx(shipped.makeup(line["PH42B"]).opposing)
    assert max(entries, key=entries.get) == line["PHV23"]
    rates = crosses_by_decade(shipped.table())
    assert rates.loc[rates["n"] < 5, "rate"].isna().all() and rates["rate"].dropna().between(0, 1).all()


def test_every_line_adds_up_and_thin_decades_have_no_rate(shipped):
    lines = shipped.table()
    assert len(lines) > 4000 and lines["id"].is_unique
    assert (lines["own"] + lines["opposing"] + lines["unknown"]).between(0.999, 1.001).all()
    assert (lines[["own", "opposing", "unknown"]] >= 0).all().all()
    means = by_decade(lines)
    thin = (means["own"] + means["opposing"]) * means["n"] < 5
    assert thin.any() and means.loc[thin, "rate"].isna().all() and means.loc[~thin, "rate"].notna().all()
