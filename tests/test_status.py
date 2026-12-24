from datetime import date

from cornpedia.status import classify_protection, patent_expiry, pvp_is_pending


def test_on_patent_beats_pvp():
    prot, p, v = classify_protection(
        [(date(2030, 1, 1), False)],
        [(date(2028, 1, 1), False)],
        as_of=date(2026, 8, 15),
        has_patent_record=True,
        has_pvp_record=True,
    )
    assert prot == "on-patent"
    assert p == "on-patent" and v == "on-pvp"


def test_off_patent():
    prot, p, v = classify_protection(
        [(date(2018, 1, 1), False)],
        [],
        as_of=date(2026, 8, 15),
        has_patent_record=True,
    )
    assert prot == "off-patent"


def test_never():
    prot, p, v = classify_protection([], [], as_of=date(2026, 8, 15))
    assert prot == "never-protected"


def test_company_line_without_records_is_not_called_unprotected():
    assert classify_protection([], [], known_public=False)[0] == "no-record"


def test_recent_patent_without_dates_is_in_force():
    exp = patent_expiry(None, "11058084")
    assert classify_protection([(exp, False)], [], has_patent_record=True)[0] == "on-patent"
    assert patent_expiry(None, "5444178") is None
    assert patent_expiry(None, "5444178", date(1994, 3, 1)) == date(2014, 3, 1)
    assert patent_expiry(date(2020, 1, 1), "11058084") == date(2020, 1, 1)


def test_pvp_without_a_certificate_is_pending():
    assert pvp_is_pending(None, None, False)
    assert not pvp_is_pending(None, None, True)
    assert not pvp_is_pending(None, date(2001, 1, 1), False)
    assert classify_protection([], [], has_pvp_record=True, pvp_pending=True)[0] == "pending-pvp"
