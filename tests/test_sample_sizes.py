"""The number of plants measured is not the measurement."""

import sqlite3

import pytest

from cornpedia.config import DB_PATH
from cornpedia.ingest.sample_sizes import average_after, undo_sample_sizes


@pytest.mark.parametrize("code, excerpt, average", [
    ("ear_height", "EAR HEIGHT(CM) 15 87.80 9.10 37.38 ", 87.8),
    ("tassel_length", "PLANT HEIGHT (CM) 15 158.7 TASSEL LENGTH (CM) | 15 | 37.60 | 2.1", 37.6),
    ("ear_length", "Ear Length (cm) | 15 | 2", None),  # nothing that could be an average
    ("kernel_rows", "Number of kernel rows: 15 Row alignment 1.5", None),
])
def test_average_behind_a_sample_size(code, excerpt, average):
    assert average_after(code, 15.0, excerpt) == average


def database(rows):
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE traits (id INTEGER PRIMARY KEY, inbred_id, trait_code, value_num REAL, value_text,
                    excerpt, source_ref, source_kind DEFAULT 'utility_patent')""")
    conn.executemany("INSERT INTO traits (inbred_id, trait_code, value_num, excerpt, source_ref) VALUES (1,?,?,?,'US1')", rows)
    return conn


def test_the_average_stays_and_the_sample_size_goes():
    conn = database([
        ("ear_height", 71.5, "Ear Height (Average in cm) | 71.5"), ("ear_height", 20, "Ear Height (No Sampled) | 20"),
        ("tassel_branches", 3.1, "Number of Primary Tassel Branches (Average) | 3.1"),
        ("tassel_branches", 20, "Number of Primary Tassel Branches | 20"),
        ("tassel_branches", 0.2, "Number of Secondary Tassel Branches (Average) | 0.2"),
        ("husk_extension", 3, "Husk Extension Length | 3"),  # the only one of its kind: may be the average
    ])
    undo_sample_sizes(conn)
    assert [r[0] for r in conn.execute("SELECT value_num FROM traits ORDER BY id")] == [71.5, 3.1, 3]
    assert not undo_sample_sizes(conn)


def test_one_lone_fifteen_is_left_alone():
    conn = database([("kernel_rows", 15, "KERNEL ROWS 15 15.07")])
    assert not undo_sample_sizes(conn)


def test_none_left_on_the_site():
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    assert conn.execute("SELECT COUNT(*) FROM traits WHERE excerpt LIKE '%(No Sampled)%'").fetchone()[0] == 0
