import re
import sqlite3

import pytest

from cornpedia.analysis.company_flow import MAIN, company
from cornpedia.analysis.trends import owner
from cornpedia.config import DB_PATH, ROOT
from cornpedia.names import OWNERS, company_fold
from cornpedia.viz import colours
from cornpedia.viz.colours import (
    COMPANY_COLOUR, GROUP_COLOUR, MAP_COLOURS, SHADES, line_colours, paint, parent_company)
from cornpedia.viz.galaxy import galaxy_data


def _is_pink(colour):
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return r > b > g


def _is_blue(colour):
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return b > r and b > g


def test_stiff_stalk_is_pink_and_every_non_stiff_stalk_family_is_blue():
    assert all(map(_is_pink, (colours.SS, GROUP_COLOUR["ft-ss"], MAP_COLOURS[0], *SHADES["SS"])))
    blues = [colours.NSS, GROUP_COLOUR["ft-nss"], GROUP_COLOUR["ft-iodent"], *MAP_COLOURS[1:4]]
    assert all(map(_is_blue, blues + [c for f in ("NSS", "Iodent", "Other NSS") for c in SHADES[f]]))


def test_each_parent_company_has_its_own_colour_that_is_neither_group():
    used = list(COMPANY_COLOUR.values())
    assert len(set(used)) == len(used) and not set(used) & set(MAP_COLOURS)


@pytest.mark.parametrize("origin, company", [
    ("Pioneer / Corteva", "Pioneer"), ("DeKalb", "Bayer"), ("Holden", "Bayer"), ("Monsanto / Bayer", "Bayer"),
    ("Garst", "Syngenta"), ("KWS", "KWS"), ("Iowa State University", "Public"), ("Hoegemeyer", "Other companies"), ("OFSI", "Public"),
    (None, "Not recorded"), ("", "Not recorded"),
])
def test_a_line_takes_the_colour_of_the_company_that_owns_it_today(origin, company):
    assert parent_company(origin) == company


def test_every_grouping_of_companies_agrees():
    for parent, names in OWNERS.items():
        assert {f(name) for name in names for f in (company, company_fold, owner, parent_company)} == {parent}
    assert set(MAIN) < set(COMPANY_COLOUR)


def test_lines_of_one_group_get_different_shades():
    assert line_colours(["SS", "NSS", "SS"]) == [SHADES["SS"][0], SHADES["NSS"][0], SHADES["SS"][1]]


def test_no_page_writes_a_group_colour_of_its_own():
    home = ROOT / "cornpedia" / "viz" / "colours.py"
    for path in [*(ROOT / "app").rglob("*.py"), *(ROOT / "cornpedia").rglob("*.py"), *(ROOT / "cornpedia").rglob("*.html")]:
        text = path.read_text(encoding="utf-8").lower()
        if path != home:
            assert not re.search("|".join((colours.SS, colours.NSS, colours.IODENT)), text), path
            assert not re.search(r"@[a-z]+@", paint(path.read_text(encoding="utf-8"))), path


def test_the_map_gives_each_line_its_group_and_company():
    conn = sqlite3.connect("file:{}?mode=ro".format(DB_PATH), uri=True)
    data = galaxy_data(conn)
    company = data["co"]
    assert len(company["values"]) == len(data["n"]) and len(company["names"]) == len(company["colors"])
    seen = {n[0]: (n[2], company["names"][c]) for n, c in zip(data["n"], company["values"])}
    assert seen["B73"] == (0, "Public") and seen["PHG47"] == (2, "Pioneer") and seen["PHG29"] == (1, "Pioneer")
    assert all((n[2] == 0) == (n[1] == 0) and (n[2] == 4) == (n[1] == 2) for n in data["n"])


def test_every_founder_has_a_group_and_a_company():
    from cornpedia.analysis.recommend import bottleneck

    founders = bottleneck(sqlite3.connect("file:{}?mode=ro".format(DB_PATH), uri=True)).set_index("founder")
    group = {f: colours.founder_group(r["pool"], r["heterotic_primary"]) for f, r in founders.iterrows()}
    house = {f: parent_company(r["germplasm_origin"]) for f, r in founders.iterrows()}
    assert set(group.values()) <= set(colours.FOUNDER_GROUP_COLOUR) and "Not placed" not in group.values()
    assert (group["B73"], group["PHG29"], group["Oh43"]) == ("Stiff Stalk", "Iodent", "Lancaster")
    assert (house["B73"], house["Oh43"], house["LH82"], house["PHG47"]) == ("Public", "Public", "Bayer", "Pioneer")
