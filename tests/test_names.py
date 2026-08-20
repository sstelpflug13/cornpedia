from cornpedia.names import display_name, name_key, parse_maturity_rm, slugify, strip_xofn


def test_xofn_and_casefold():
    assert name_key("Mo17") == name_key("MO17") == "MO17"
    assert name_key("I294213(1of2)") == name_key("I294213(2of2)") == "I294213"
    assert strip_xofn("PHCA5(3of3)") == "PHCA5"
    assert display_name("MO17") == "Mo17"
    assert slugify("PH 1W4R") == "ph1w4r"


def test_maturity():
    assert parse_maturity_rm("112") == 112
    assert parse_maturity_rm("MEDIUM LATE") == 114
    assert parse_maturity_rm(".") is None
