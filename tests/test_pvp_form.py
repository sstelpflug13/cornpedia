"""Reading and loading the description forms of PVP certificates."""

import sqlite3


from cornpedia.config import DB_PATH
from cornpedia.ingest.pvp_form import own_pages, read_certificate
from scripts.ingest_pvp_certificates import FROM_PLANTING, KIND, load, record

TYPED = """OBJECTIVE DESCRIPTION OF VARIETY
74 1 3 1 1.0 From emergence to 50% of plants in silk   71 1 3 3 6.5
2 4 5.8 cm Plant Height (to tassel tip)   10.75  50   219.4
{thick} mm Kernel Thickness   .50  50   5.3
9 8.1 cm Ear Height (to base of top ear node)
6 Eyespot (Kabatiella zeae)   3
 Common Rust (Puccinia sorghi)   4
"""


def typed(thick="5.5", cuts=("55", "55"), **other):
    text = TYPED.format(thick=thick)
    rows = [["Kernel Thickness", "99", list(cuts), []],
            ["Plant Height (to tassel tip)", "9999", ["2458", "2458"], []],
            ["From emergence to 50% of plants in silk", "99 99999", ["7413110", "7413110"], []],
            ["Ear Height (to base", "999", ["108", "981"], []],
            ["Eyespot (Kabatiella", "9", ["6", "6"], []]]
    forms = {5: {"clean": text, "left": text, **other}}
    return read_certificate({5: text}, forms, {}, {5: {"kind": "typed", "rows": rows}})


def test_digit_per_dash_and_heat_units():
    values = typed()["values"]
    assert values["plant_height"][:2] == (245.8, "cm")
    assert values["days_to_silk"][:2] == (74, "from emergence")
    assert values["gdu_silk"][0] == 1311.0
    assert values["eyespot"][0] == 6
    assert "common_rust" not in values  # left blank; the 4 belongs to the comparison line


def test_a_misreading_all_whole_page_readings_share_is_not_kept():
    got = typed(thick="3.2", cuts=("35", "55"))
    assert "kernel_thickness" not in got["values"] and "kernel_thickness" in got["unsettled"]


def test_a_digit_lost_from_the_cut_out_does_not_overrule_the_page():
    assert typed(cuts=("5", "5"))["values"]["kernel_thickness"][0] == 5.5


def test_boxed_form_needs_every_filled_box_read():
    page = "OBJECTIVE DESCRIPTION OF VARIETY\nform GR-470-28"
    rows = [[2, "xx", ["61", "61"], "DAYS FROM EMERGENCE", [1.0, "days_to_silk", 0.4, "x"], [321, 1199, 455, 1259]],
            [4, "xxxx", ["1398", "1398"], "HEAT UNITS", None, [1642, 1206, 1920, 1270]],
            [4, "xx..", ["52", "52"], "HEAT UNITS", None, [1642, 1300, 1920, 1360]],
            [3, ".xx", ["66", "66"], "CM. EAR HEIGHT", [1.0, "ear_height", 0.7, "x"], [0, 0, 0, 0]],
            [3, "xxx", ["18", "18"], "CM. HEIGHT", [1.0, "plant_height", 0.7, "x"], [0, 0, 0, 0]]]
    values = read_certificate({4: page}, {4: {}}, {}, {4: {"kind": "boxed", "rows": rows}})["values"]
    assert {c: v[0] for c, v in values.items()} == {"days_to_silk": 61, "gdu_silk": 1398, "ear_height": 66}


def test_another_lines_form_at_the_back_is_not_read():
    head = "OBJECTIVE DESCRIPTION OF VARIETY"
    texts = {8: head, 9: "4 cm Ear Length", 10: "", 14: head, 15: "7 cm Ear Length"}
    assert own_pages(texts, [8, 9, 14, 15]) == [8, 9]


def test_electronic_form_skips_empty_answers():
    layer = ("Application Number: 202000317 Report Generated On: x Page 1 of 9\nExhibit C Corn\n"
             "1. From emergence to 50% of plants in silk\nDays\n52\nHeat units\n1,323\n"
             "2. cm Plant Height\n149.3\n3. cm Ear Height\n4. cm Ear Length\n14.7\n")
    got = read_certificate({0: ""}, {}, {0: layer})
    assert got["layout"] == "electronic"
    assert {c: v[0] for c, v in got["values"].items()} == {
        "days_to_silk": 52, "gdu_silk": 1323, "plant_height": 149.3, "ear_length": 14.7}


def test_record_converts_units_and_says_where_days_start():
    row = {"trait": "ear_diameter", "value": "40.4", "basis": "mm", "page": "7"}
    assert record(row)[2:4] == (4.04, "cm")
    row = {"trait": "gdu_silk", "value": "1500", "basis": "from planting", "page": "6"}
    assert record(row)[5] == FROM_PLANTING


def test_loading_twice_changes_nothing_and_corrections_replace():
    conn = sqlite3.connect(":memory:")
    sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True).backup(conn)
    line = conn.execute("SELECT display_name FROM inbreds WHERE is_stub = 0 LIMIT 1").fetchone()[0]
    row = {"certificate": "1", "line": line, "trait": "ear_height", "value": "70", "basis": "cm", "page": "5"}
    others = conn.execute("SELECT COUNT(*) FROM traits WHERE source_kind != ?", (KIND,)).fetchone()
    load(conn, [row])
    assert load(conn, [row])["added"] == 0
    assert load(conn, [{**row, "value": "80"}]) == {"added": 1, "removed": 1, "unchanged": 0, "line not on file": 0}
    assert others == conn.execute("SELECT COUNT(*) FROM traits WHERE source_kind != ?", (KIND,)).fetchone()


def test_a_lost_first_digit_is_not_believed():
    from cornpedia.ingest.pvp_form import _doubted, _placed, _seen, _AFTER
    seen = _seen("211.5 cm Plant Height (to tassel tip)\n6-87 cm Ear Height (to base)\n16 9 cm Length of Top Ear", _AFTER)
    assert seen == {"plant_height": "2115", "ear_height": "687", "internode_length": "169"}
    assert _doubted(115.0, [seen["plant_height"], ""])
    assert _doubted(87.0, [seen["ear_height"], "87"])
    assert _doubted(6.9, [seen["internode_length"], "69"])
    assert not _doubted(211.5, [seen["plant_height"], "115", "215"])
    assert _doubted(158.4, ["1984", "4984"])  # no page reading has it
    assert _placed("260", "2 60", 0, 40) is None  # 26.0 or 2.60
