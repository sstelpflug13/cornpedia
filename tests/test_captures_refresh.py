from pathlib import Path

from cornpedia.db import connect, init_schema
from cornpedia.ingest.captures import refresh_hybrid_parents


def test_refresh_replaces_superseded_hybrid_parent(tmp_path: Path):
    conn = connect(tmp_path / "t.sqlite")
    init_schema(conn)
    conn.execute("INSERT INTO sources (id, code, name) VALUES (1, 'industry_captures', 'x')")
    for i, (name, ped) in enumerate(
        [("P3737", None), ("PHP02", None), ("PHG29", None), ("PHG47", None),
         ("P3751", None), ("NP2052", "P3751")], start=1
    ):
        conn.execute(
            "INSERT INTO inbreds (id, canonical_name, display_name, slug, pedigree_raw) "
            "VALUES (?,?,?,?,?)", (i, name, name, name.lower(), ped))
    conn.execute(
        "INSERT INTO pedigree_edges (child_id, parent_id, parent_name, role, contribution, "
        "source_id, raw_token) VALUES (1, 2, 'PHP02', 'female', 0.5, 1, 'old')")
    conn.execute("UPDATE inbreds SET female_parent_id=2 WHERE id=1")

    def parents(child):
        return {r[0] for r in conn.execute(
            "SELECT parent_id FROM pedigree_edges WHERE child_id=?", (child,))}

    assert refresh_hybrid_parents(conn, 1) > 0
    assert parents(1) == {3, 4}
    assert parents(5) == {2, 4}
    assert parents(6) == {5}
    assert conn.execute("SELECT female_parent_id FROM inbreds WHERE id=1").fetchone()[0] == 3
    assert refresh_hybrid_parents(conn, 1) == 0
