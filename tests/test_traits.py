from cornpedia.traits import extract_claims, extract_traits_from_text


def test_table_and_named_traits():
    text = (
        "TABLE 1 Physiological and Morphological Traits for Corn Variety CV995128 "
        "CHARACTERISTIC CV995128 I900420 "
        "Plant Height (cm.) 196.3 197.5 Ear Height (cm) 57.7 71.7 "
        "Root lodging 4.2 Stalk lodging 8.1 Moisture 18.4 Yield 214.0 "
        "Test weight 57.2 Kernel rows 16 Tassel branches 8 "
        "Brittle snap 1.1 Green snap 0.4 Northern leaf blight 3.0"
    )
    rows = extract_traits_from_text(text, "CV995128")
    codes = {r["trait_code"] for r in rows}
    assert "plant_height" in codes
    assert "yield" in codes
    assert "root_lodging" in codes
    assert "nlb" in codes or "stalk_lodging" in codes


def test_pvp_exhibit_c_value_first():
    text = (
        "Exhibit C (Field Corn) Application Variety Data\n"
        "256.3 cm Plant Height (to tassel tip) 11.3 15\n"
        "100.3 cm Ear Height (to base of top ear node) 8.1 15\n"
        "15.9 cm Length of Top Ear Internode 1.1 15\n"
        "14.0 Number of Kernel Rows 0.8 15\n"
        "23.2 mm Cob Diameter at mid-point 0.9 15\n"
        "11.1 cm Width of Ear Node Leaf 0.6 15\n"
        "Mean Standard Deviation SampleSize\n"
        "251.7 cm Plant Height 8.7 15\n"
    )
    rows = extract_traits_from_text(text)
    by = {r["trait_code"]: r for r in rows}
    assert abs(by["plant_height"]["value_num"] - 256.3) < 0.01
    assert abs(by["ear_height"]["value_num"] - 100.3) < 0.01
    assert abs(by["kernel_rows"]["value_num"] - 14.0) < 0.01
    assert abs(by["cob_diameter"]["value_num"] - 2.32) < 0.01  # mm → cm
    assert abs(by["leaf_width"]["value_num"] - 11.1) < 0.01
    assert by["leaf_width"]["trait_code"] == "leaf_width"


def test_pvp_st470_two_column_block():
    text = (
        "Exhibit C (Field Corn)\n"
        "LFX6244 NP2744\n"
        "221.6 6.1 25 232.9 8.7 25\n"
        "84.9 6.6 25 070.3 7.5 25\n"
        "014.0 1.2 45 012.2 3.0 45\n"
        "007.4 0.5 45 007.3 0.9 45\n"
        "074.3 3.0 45 075.1 3.1 45\n"
        "02.2 1.1 45 03.8 1.2 40\n"
        "32.3 2.4 40 41.6 2.8 40\n"
        "5.9 1.7 40 13.2 1.9 40\n"
        "23.1 2.4 40 21.7 2.3 40\n"
        "4.3 1.1 40 7.2 1.1 35\n"
        "20.9 1.2 40 25.7 2.3 35\n"
        "15.1 1.0 40 16.7 1.2 40\n"
        "39.4 3.0 40 31.9 1.8 40\n"
        "086.3 12.0 40 047.1 11.9 40\n"
        "14 1.2 25 12 1.0 15\n"
        "18.3 3.0 25 16.5 1.8 15\n"
        "07.6 1.5 40 09.1 1.6 35\n"
        "11.1 0.6 25 08.7 0.4 15\n"
        "08.6 0.6 25 07.8 0.5 15\n"
        "25.2 3.2 15 29.6 2.8 45\n"
        "23.5 2.0 40 21.9 1.4 40\n"
    )
    rows = extract_traits_from_text(text)
    by = {r["trait_code"]: r["value_num"] for r in rows}
    assert abs(by["plant_height"] - 221.6) < 0.01
    assert abs(by["ear_height"] - 84.9) < 0.01
    assert abs(by["kernel_rows"] - 14) < 0.01
    assert abs(by["ear_diameter"] - 3.94) < 0.01  # 39.4 mm
    assert abs(by["cob_diameter"] - 2.35) < 0.01
    assert abs(by["leaf_width"] - 7.4) < 0.01


def test_claims():
    text = "1. A maize plant of inbred line PHB18.\n2. A seed of the plant of claim 1."
    claims = extract_claims(text)
    assert claims and "maize plant" in claims[0].lower()
