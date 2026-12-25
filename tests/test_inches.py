"""Heights given in inches but stored as centimetres."""

import sqlite3

from cornpedia.ingest.inches import UNIT_UNCLEAR, convert_inches

FORM = "Plant Height (to tassel tip) | {}"


def database(rows):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE inbreds (id INTEGER, germplasm_origin TEXT)")
    conn.executemany("INSERT INTO inbreds VALUES (?, ?)", [(1, "Pioneer"), (2, "Other"), (3, "Other"), (4, "Other")])
    conn.execute("""CREATE TABLE traits (id INTEGER PRIMARY KEY, inbred_id, trait_code, value_num REAL, value_text,
                    unit DEFAULT 'cm', environment, source_kind, source_ref, excerpt)""")
    conn.executemany("INSERT INTO traits (inbred_id, trait_code, value_num, source_kind, source_ref, excerpt)"
                     " VALUES (?,?,?,?,?,?)", rows)
    return conn


def test_inches_are_converted_only_where_something_proves_them():
    patent, height = "utility_patent", "plant_height"
    conn = database([
        (1, height, 89.0, patent, "A", FORM.format("89.0")), (1, "ear_height", 31.0, patent, "A", "Ear Height (to base) | 31.0"),
        (2, height, 90.0, patent, "B", "Plant Height | 90"), (2, height, 235.2, "pvp", "PVP1", "PVP certificate"),
        (3, height, 85.0, patent, "C", "Plant Height | 85.0"),
        (4, height, 72.0, patent, "D", "Plant height (to tassel tip) (inches): | 72"),
        (1, height, 121.0, patent, "E", "Plant Height (cm) 121"),  # short, but a real measurement
        (1, height, 118.3, patent, "F", "NLFBLT 5.4 PLTHT 118.3 SLFBLT 4.2"),
    ])
    convert_inches(conn)
    assert conn.execute("SELECT value_num, environment FROM traits ORDER BY id").fetchall() == [
        (226.1, None), (78.7, None), (228.6, None), (235.2, None), (85.0, UNIT_UNCLEAR), (182.9, None),
        (121.0, None), (300.5, "test hybrids")]
    assert not convert_inches(conn), "a second run must change nothing"
