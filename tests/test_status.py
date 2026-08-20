from datetime import date

from cornpedia.status import classify_protection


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
