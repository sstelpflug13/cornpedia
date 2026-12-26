"""Protection status follows the calendar, without the database file changing."""

from datetime import date, timedelta

import pytest

from cornpedia import status
from cornpedia.analysis.free_dates import free_dates
from cornpedia.config import AS_OF
from cornpedia.db import connect
from cornpedia.queries import get_inbred, inbred_catalog


def _statuses(conn, table="inbreds"):
    return {r[0]: tuple(r)[1:] for r in conn.execute(
        "SELECT id, protection_status, patent_status, pvp_status FROM {}".format(table))}


def test_nothing_moves_on_the_date_the_file_was_built_for():
    """Also shows that the rule used here is the one that the file was built with."""
    assert status.bring_up_to_date(connect(), AS_OF) == 0


def test_a_line_turns_free_the_day_after_its_last_protection_ends():
    conn = connect()
    soon = free_dates(conn)
    soon = soon[soon["ends"].between((AS_OF + timedelta(days=1)).isoformat(), (AS_OF + timedelta(days=200)).isoformat())]
    line = soon.iloc[0]
    last = date.fromisoformat(line["ends"])

    on_the_day, after = connect(), connect()
    status.bring_up_to_date(on_the_day, last)
    status.bring_up_to_date(after, last + timedelta(days=1))
    assert get_inbred(on_the_day, line["slug"])["protection_status"] in ("on-patent", "on-pvp")
    assert get_inbred(after, line["slug"])["protection_status"] in ("off-patent", "ex-pvp")


def test_every_line_that_ran_out_moves_and_the_file_stays_as_it_was():
    conn, day = connect(), AS_OF + timedelta(days=400)
    stored = _statuses(conn)
    assert status.bring_up_to_date(conn, day) > 50
    assert _statuses(conn, "main.inbreds") == stored
    lines = free_dates(conn)
    past = lines["ends"] < day.isoformat()
    assert set(lines.loc[past, "protection_status"]) <= {"off-patent", "ex-pvp"}
    assert set(lines.loc[~past, "protection_status"]) <= {"on-patent", "on-pvp"}
    moved = {i for i, now in _statuses(conn).items() if now != stored[i]}
    assert all(stored[i][0] in ("on-patent", "on-pvp") for i in moved)
    assert list(inbred_catalog(conn).columns) == list(inbred_catalog(connect()).columns)


@pytest.mark.parametrize("clock, shown", [(date(2020, 1, 1), AS_OF), (date(2027, 3, 1), date(2027, 3, 1))])
def test_a_wrong_clock_never_goes_back_before_the_records(monkeypatch, clock, shown):
    class Clock(date):
        @classmethod
        def today(cls):
            return clock

    monkeypatch.setattr(status, "date", Clock)
    assert status.today() == shown
