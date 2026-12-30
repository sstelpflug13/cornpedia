from cornpedia.config import DB_PATH
from cornpedia.db import connect
from cornpedia.ingest.founders import FOUNDERS


def test_ames_19288_is_oh43_and_not_b37():
    assert {f["name"]: f["grin"] for f in FOUNDERS}["B37"] == "PI 550467"
    conn = connect(DB_PATH)
    owners = {key: name for key, name in conn.execute(
        "SELECT a.alias_key, i.display_name FROM aliases a JOIN inbreds i ON i.id = a.inbred_id "
        "WHERE a.alias_key IN ('AMES19288', 'PI550467')")}
    assert owners == {"AMES19288": "Oh43", "PI550467": "B37"}


def test_lh38_note_names_oh43e():
    conn = connect(DB_PATH)
    note = conn.execute("SELECT notes FROM inbreds WHERE display_name='LH38'").fetchone()[0]
    assert "Oh43E" in note and "essentially Oh43." not in note
