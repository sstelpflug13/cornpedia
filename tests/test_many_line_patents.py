"""Patents that describe several lines: each line gets only the table that names it."""

import sqlite3

from scripts.ingest_patent_tables import drop_unlisted
from scripts.read_many_line_patents import page_lines, plain, read_patent

KNOWN = {plain(n): n for n in ("WKBC5", "2MA22", "01CSI2", "FBPN", "RQAA8", "BB208")}


def read(text):
    return {(r.line, r.trait): r.value for r in read_patent(("<html><body>%s</body></html>" % text).encode(), KNOWN)}


def test_first_column_only_and_labels_follow_their_section():
    got = read("""<pre>TABLE 3
MORPHOLOGICAL TRAITS FOR THE WKBC5 PHENOTYPE
CHARACTERISTIC
WKBC5 2MA22 8M116
3 TASSEL
Length cm. 46.0 39.0 36.7
Branch Number -- 4.2 5.5
4 EAR
Length cm. 16.0 13.2 16.4
Cob Diameter cm. 22.0 2.1 2.2
Shank Length cm. 93 11.6 8.5
TABLE 4
Isozymes</pre>""")
    # a dash is no value, the next column is another line, a cob of 22 "cm" is 22 mm and a shank of 93 cm lost its point
    assert got == {("WKBC5", "tassel_length"): 46.0, ("WKBC5", "ear_length"): 16.0, ("WKBC5", "cob_diameter"): 2.2}


def test_tables_of_hybrids_and_of_lines_not_on_file_are_left():
    body = "<pre>TABLE 1\nMORPHOLOGICAL TRAITS FOR THE {} PHENOTYPE\nCHARACTERISTIC VALUE\n4 EAR\nLength cm. 18.0</pre>"
    assert read(body.format("2030300")) == {}
    assert read(body.format("O1CSI2")) == {("01CSI2", "ear_length"): 18.0}


def test_a_misread_heading_gives_way_to_the_column_name():
    text = "<pre>TABLE 14\nMORPHOLOGICAL TRAITS\nFOR THE {} PHENOTYPE\nCHARACTERISTIC\n{} 2FACC\n4 EAR\nLength cm. 14.3 15.0</pre>"
    assert read(text.format("PBPN", "FBPN")) == {("FBPN", "ear_length"): 14.3}
    assert read(text.format("RQAA8", "FBPN")) == {}


def test_rows_broken_over_lines():
    got = read("""<pre>TABLE 9
MORPHOLOGICAL TRAITS FOR
THE RQAA8 PHENOTYPE
CHARACTERISTIC
RQAA8 2FADB FBLL LH132
2. Leaf
Length cm.
81.4 72.8 72.2 79.5
Width cm.
9.7 8.6 8.8 8.3
3. Tassel
Spike 25.8 20.1 17.9 24.9
Length cm.
Peduncle 6.4 6.5 9.5 10.5
Length cm.</pre>""")
    assert {t: v for (_, t), v in got.items()} == {
        "leaf_length": 81.4, "leaf_width": 9.7, "tassel_spike_length": 25.8, "tassel_peduncle_length": 6.4}


def test_form_in_millimetres_and_ranges():
    got = read("""<table><tr><td>TABLE 1A</td></tr><tr><td>1. Type: BB208 is a yellow, dent corn inbred</td></tr>
<tr><td>1. Plant height to tassel tip: 197.5 cm</td></tr><tr><td>1. Number of lateral branches: 4-5</td></tr>
<tr><td>1. Cob diameter at mid-point: 21.4 mm</td></tr></table>""")
    assert got == {("BB208", "plant_height"): 197.5, ("BB208", "cob_diameter"): 2.14}


def test_a_table_row_is_one_line():
    assert page_lines(b"<table><tr><td>Ear\n length</td><td>14 cm</td></tr></table>") == ["Ear length | 14 cm"]


def test_a_value_taken_off_the_list_leaves_the_database():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE inbreds (id INTEGER, display_name TEXT)")
    conn.execute("INSERT INTO inbreds VALUES (1, 'BB208')")
    conn.execute("CREATE TABLE traits (id INTEGER PRIMARY KEY, inbred_id, trait_code, environment, source_kind, source_ref)")
    conn.executemany("INSERT INTO traits (inbred_id, trait_code, source_kind, source_ref) VALUES (1, 'ear_length', ?, ?)", [
        ("utility_patent_table", "US1"), ("utility_patent_table", "US2"), ("utility_patent", "US2")])
    listed = [{"patent": "1", "line": "BB208", "trait": "ear_length", "environment": ""}]
    assert drop_unlisted(conn, listed) == 1
    assert conn.execute("SELECT source_kind, source_ref FROM traits ORDER BY id").fetchall() == [
        ("utility_patent_table", "US1"), ("utility_patent", "US2")]
