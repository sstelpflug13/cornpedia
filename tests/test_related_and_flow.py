import sqlite3

import pytest

from cornpedia.analysis.company_flow import OWN, PUBLIC, UNKNOWN, CompanyFlow, company
from cornpedia.analysis.free_dates import free_dates, last_end
from cornpedia.analysis.related import Pedigrees
from cornpedia.config import AS_OF, DB_PATH
from cornpedia.hybrid_origins import HybridOrigins
from cornpedia.viz.newly_free import newly_free_html


@pytest.fixture(scope="module")
def conn():
    conn = sqlite3.connect("file:{}?mode=ro".format(DB_PATH), uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _cross(child, mother, father):
    return [(child, mother, "female", 0.5), (child, father, "male", 0.5)]


# 1-4 founders; 5 and 6 full siblings of 1x2; 7 = 5x3; 8 = 5x6 (inbreeding).
FAMILY = Pedigrees(_cross(5, 1, 2) + _cross(6, 1, 2) + _cross(7, 5, 3) + _cross(8, 5, 6))


@pytest.mark.parametrize("a, b, expected, label", [
    (1, 2, 0.0, "Not known: a pedigree is missing"),
    (5, 1, 0.5, "Parent and progeny"),
    (5, 6, 0.5, "Full siblings"),
    (7, 5, 0.5, "Parent and progeny"),
    (7, 1, 0.25, "Grandparent and grandprogeny"),
    (8, 5, 0.75, "Parent and progeny"),
    (7, 8, 0.375, "Half siblings"),
    (5, 5, 1.0, "The same line"),
])
def test_coancestry_of_inbreds(a, b, expected, label):
    rel = FAMILY.relationship(a, b)
    assert rel.coancestry == pytest.approx(expected)
    assert rel.label == label
    assert FAMILY.coancestry(b, a) == pytest.approx(expected)


def test_only_the_nearest_shared_ancestors_are_listed():
    assert [s.line_id for s in FAMILY.relationship(7, 8).shared] == [5]


def test_real_pedigrees_give_shares_between_zero_and_one(conn):
    ped = Pedigrees.from_conn(conn)
    for line in list(ped.parents)[:400]:
        for share, path in ped.ancestry(line).values():
            assert 0 <= share <= 1.0001 and path[0] == line


def test_flow_credits_the_company_a_pedigree_leaves_to():
    def line(i, name, firm, raw=None):
        return dict(id=i, display_name=name, slug=name, germplasm_origin=firm, pedigree_raw=raw,
                    first_filed="1995", pool=None)

    flow = CompanyFlow(HybridOrigins([
        line(1, "AA1", "DeKalb", "AA2 / P3737"), line(2, "AA2", "DeKalb", "B73 / LH51"),
        line(3, "B73", "Iowa State University"), line(4, "PHA01", "Pioneer", "P3737 / PHX99"),
        line(5, "AA5", "DeKalb", "XYZ / AA6"), line(6, "AA6", "DeKalb"),
    ]))
    assert flow.sources(1) == {PUBLIC: 0.25, OWN: 0.25, "Pioneer": 0.5}
    assert flow.sources(4) == {OWN: 1.0}
    assert flow.sources(5) == {UNKNOWN: 0.5, OWN: 0.5}
    assert {company(f) for f in ("Monsanto / Bayer", "DeKalb", "Holden")} == {"Bayer"} and company("University of Missouri") == PUBLIC


def test_flow_shares_add_up(conn):
    flow = CompanyFlow(HybridOrigins.from_conn(conn))
    for row in flow.table():
        assert row["lines"] >= 0
    assert all(abs(sum(s.values()) - 1) < 0.01 for s in list(flow._memo.values())[:2000])


def test_an_unknown_end_keeps_a_line_off_the_timeline():
    def rec(**kw):
        return {"kind": "patent", "application_date": None, "expiration_date": None, "abandoned": 0, **kw}

    ended = rec(expiration_date="2020-01-01")
    assert last_end([ended, rec()]) == (None, None)
    assert last_end([ended, rec(abandoned=1)])[1] is ended
    assert last_end([ended, rec(application_date="2010-05-01")])[0].isoformat() == "2030-05-01"


def test_free_dates_agree_with_the_status_on_file(conn):
    lines = free_dates(conn)
    past = lines["ends"] < AS_OF.isoformat()
    assert set(lines.loc[past, "protection_status"]) == {"off-patent", "ex-pvp"}
    assert set(lines.loc[~past, "protection_status"]) == {"on-patent", "on-pvp"}
    page = newly_free_html(lines.assign(display_name="</script>").head(2))
    assert page.count("</script>") == 2
