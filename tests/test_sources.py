"""Every row names a source in the registry, and hybrid links follow the hybrid's own parents."""

import pytest

from cornpedia.config import DB_PATH
from cornpedia.db import connect


@pytest.fixture(scope="module")
def conn():
    if not DB_PATH.exists():
        pytest.skip("no database")
    return connect(DB_PATH)


def test_source_ids_exist(conn):
    for table in ("aliases", "protection", "hybrid_links", "pedigree_edges", "traits"):
        missing = conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE source_id NOT IN (SELECT id FROM sources)"
        ).fetchone()[0]
        assert missing == 0, table


def test_hybrid_links_name_a_parent_of_the_hybrid(conn):
    stray = conn.execute(
        """SELECT COUNT(*) FROM hybrid_links l JOIN hybrids h ON h.id = l.hybrid_id
           WHERE l.inbred_id NOT IN (IFNULL(h.female_id, 0), IFNULL(h.female2_id, 0),
                                     IFNULL(h.male_id, 0), IFNULL(h.male2_id, 0))"""
    ).fetchone()[0]
    assert stray == 0


def test_unverified_lines_have_no_protection_record(conn):
    protected = conn.execute(
        """SELECT COUNT(*) FROM inbreds i JOIN protection p ON p.inbred_id = i.id
           WHERE i.notes LIKE 'Source not verified: this line%'"""
    ).fetchone()[0]
    assert protected == 0
