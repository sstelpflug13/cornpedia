"""Paths, as-of date, and field-corn scope."""

from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw"
PUBLIC = DATA / "public"
PROCESSED = DATA / "processed"
GEO = DATA / "geo"
SAMPLE = DATA / "sample"
SQL = ROOT / "sql"
DB_PATH = DATA / "cornpedia.sqlite"

SEED_XLSX = RAW / "Maize_PF.xlsx"
AMS_PVP_XLSX = PUBLIC / "USPVPApplicationStatusReport.xlsx"
AMS_PVP_FIELD_CSV = PUBLIC / "ams_pvp_field_corn.csv"
PATENT_CACHE = PUBLIC / "patents"
PATENT_PDF_CACHE = PUBLIC / "patent_pdfs"
PVP_EXHIBIT_CACHE = PUBLIC / "pvp_exhibit_c"
G2F_DIR = PUBLIC / "g2f"
CPIS_IMPORT = DATA / "imports" / "cpis"

# Evaluation date for on/off-patent and ex-PVP status.
AS_OF = date(2026, 12, 24)

# Field corn only. Sweet corn and popcorn are out of scope.
FIELD_CORN_COMMON_NAMES = frozenset(
    {"Corn, Field", "Corn", "Corn, Maize, grain", "Field Corn", "Maize"}
)
EXCLUDED_CROPS = frozenset({"Corn, Sweet", "Corn, Popcorn", "Popcorn", "Sweet Corn"})

# Public founders used for contribution analysis.
# SS (female) and NSS (male) founders used for contribution + bottleneck.
#
# Core public lines terminate the *deep* walk used for opposite-pool admixture.
# Industry / derived founders (PHP02, PHG47, PHW52, …) count on the near
# founder-blood bar but are walked through so residual B14 etc. is visible.
CORE_SS_FOUNDERS = ("B73", "B74", "B14", "B37", "A632", "A634")
CORE_NSS_FOUNDERS = ("Mo17", "C103", "Oh43", "Oh7", "Oh07")
INDUSTRY_SS_FOUNDERS = (
    "PHG39", "PHJ40", "LH132", "PHW52", "LH119", "LH195", "LH244", "PB80",
)
# Only LH123 is an LH *founder*. LH123HT = LH123. LH51 ≈ Mo17; LH38 ≈ Oh43;
# H99 ≈ Oh43; LH59 ≈ ¾ Mo17 + ¼ H99; LH185 = LH59/LH123.
# Monsanto tropical prefixes (PA / M37 / BA / M3ZN / PZ) stop here as Tropical.
TROPICAL_FOUNDERS = (
    "PA2121", "M37AZ-25", "BA208", "M3ZN-1", "PZ7012",
)
INDUSTRY_NSS_FOUNDERS = (
    "PHG29", "PHP02", "PHG47", "PHZ51", "LH82", "PHR03", "PH207",
    "LH123", "PHR25",
) + TROPICAL_FOUNDERS
SS_FOUNDERS = CORE_SS_FOUNDERS + INDUSTRY_SS_FOUNDERS
NSS_FOUNDERS = CORE_NSS_FOUNDERS + INDUSTRY_NSS_FOUNDERS
FOUNDER_NAMES = SS_FOUNDERS + NSS_FOUNDERS
CORE_FOUNDERS = CORE_SS_FOUNDERS + CORE_NSS_FOUNDERS
INDUSTRY_FOUNDERS = INDUSTRY_SS_FOUNDERS + INDUSTRY_NSS_FOUNDERS

MISSING_TOKENS = frozenset({".", "", "nan", "none", "na", "n/a", "-", "--", "null"})
