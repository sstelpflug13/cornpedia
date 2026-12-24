import sqlite3

import pytest

from cornpedia.analysis.families import FREE, Families
from cornpedia.analysis.measured import Measured
from cornpedia.config import DB_PATH


def _line(i, female=None, male=None, status="on-patent", rm=105.0, pool="SS"):
    return {"id": i, "display_name": "L%d" % i, "slug": "l%d" % i, "pool": pool, "germplasm_origin": "Pioneer / Corteva",
            "protection_status": status, "maturity_rm": rm, "female_parent_id": female, "male_parent_id": male,
            "is_stub": 0, "g2f_context": 0}


def _build(lines, values):
    """values: {trait: {line: number}}"""
    rows = [(i, code, v, None, None, "patent", "US1", None) for code, of in values.items() for i, v in of.items()]
    return Families(lines, {r["id"]: "2012-01-01" for r in lines}, Measured(rows))


def test_a_line_is_placed_against_both_parents():
    fam = _build([_line(1, 2, 3), _line(2), _line(3)], {
        "plant_height": {1: 270, 2: 200, 3: 220}, "ear_length": {1: 15, 2: 14, 3: 16}, "cob_diameter": {1: 2.45, 2: 2.0, 3: 2.4},
        "kernel_rows": {1: 10, 2: 14, 3: 16}, "leaf_width": {1: 9, 2: 8}})
    places = {r["code"]: r["place"] for r in fam.beside_parents(1)}
    assert places == {"maturity_rm": "Between", "plant_height": "Above both", "ear_length": "Between",
                      "kernel_rows": "Below both", "cob_diameter": "Near"}
    assert fam.beside_parents(2) == []


def test_progeny_are_measured_against_their_peers_without_themselves():
    lines = [_line(1)] + [_line(i, 1, None) for i in range(2, 8)] + [_line(i) for i in range(8, 28)]
    height = {i: 230 + i % 3 for i in range(2, 8)}
    height.update({i: 200 + i % 3 for i in range(8, 28)})
    fam = _build(lines, {"plant_height": height, "ear_height": {i: 80 for i in range(2, 28)}})
    found = fam.passes_on(1)
    assert [r["code"] for r in found] == ["plant_height"], "ear height does not repeat, so it is never claimed"
    assert found[0]["n"] == 6 and found[0]["clear"]
    others = [v for i, v in height.items() if i != 2]
    assert fam._shift("plant_height", 2) == pytest.approx(height[2] - sum(others) / len(others))


def test_too_few_progeny_or_peers_say_nothing():
    lines = [_line(1)] + [_line(i, 1, None) for i in range(2, 6)] + [_line(i) for i in range(6, 30)]
    assert _build(lines, {"plant_height": {i: 200 + i for i in range(2, 30)}}).passes_on(1) == []
    lines = [_line(1)] + [_line(i, 1, None) for i in range(2, 9)]
    assert _build(lines, {"plant_height": {i: 200 + i for i in range(2, 9)}}).passes_on(1) == []


@pytest.fixture(scope="module")
def real():
    conn = sqlite3.connect("file:{}?mode=ro&immutable=1".format(DB_PATH), uri=True)
    return Families.from_conn(conn)


def test_look_alikes_keep_to_pool_maturity_and_the_free_filter(real):
    searched = [i for i in real._ids if real.lines[i]["protection_status"] == "on-patent"][:300]
    matched = 0
    for i in searched:
        for r in real.similar(i, free_only=True):
            matched += 1
            line, own = r["line"], real.lines[i]
            assert r["id"] != i and line["protection_status"] in FREE and line["pool"] == own["pool"]
            assert abs(line["maturity_rm"] - own["maturity_rm"]) <= 5
            assert r["shared"] >= 5 and 0.9 <= r["nearer_than"] <= 1
    assert matched
    near = real.similar(searched[0])
    assert [r["nearer_than"] for r in near] == sorted((r["nearer_than"] for r in near), reverse=True)


def test_shipped_parents_have_track_records(real):
    enough = [i for i in real.progeny if real.passes_on(i)]
    assert len(enough) > 100


def test_tables_name_only_clear_differences_and_never_claim_a_perfect_match():
    from cornpedia.analysis.measured import PLANT
    from cornpedia.viz.families import passes_on_html, similar_html

    row = {"code": "x", "unit": "cm", "n": 9, "strength": 1}
    page = passes_on_html([dict(row, name="Plant height", shift=-11.07, clear=True),
                           dict(row, name="Ear length", shift=0.79, clear=False)])
    assert "-11.1 cm" in page and "No clear difference in ear length." in page and "0.79" not in page
    page = similar_html([{"line": _line(1), "nearer_than": 1.0, "shared": 6, "trait": PLANT["plant_height"],
                          "difference": 4.0}], str)
    assert "99% of lines" in page and "+4 cm" in page
