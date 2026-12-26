# Data sources and coverage

Cornpedia is field-corn only. Sweet corn and popcorn are dropped at ingest.

## Loaded in the current snapshot

| Source | Role | Freshness | Coverage note |
|---|---|---|---|
| `data/raw/Maize_PF.xlsx` | Primary identity + pedigrees + Hybrid_n partners + patent/PVP columns | The maintainer's own flat file; ends in 2019 | ~4,259 inbred rows, 2,275 patented hybrids, 16 synthetics |
| USDA-AMS PVP Application Status Report | Official PVP applications / certificates | File dated **2026-06-03** | 3,114 **field corn** rows; 143 pending; newest issued **2026-04-03** |
| USPTO utility patents via FreePatentsOnline | Quantitative traits + claims | Cached HTML under `data/public/patents/` | Prioritized by disclosed hybrid count, then remaining patent numbers |
| USDA PVP certificates (scanned descriptions, Exhibit C) | Plant, ear, leaf and kernel measurements, days and heat units, disease ratings | `apps.ams.usda.gov/CMS/AdobeImages`, read 2026-12-24 | `data/curated/pvp_traits.csv`: 39,820 values, 2,097 certificates. A number is kept only when separate readings of the page support it. 40 certificates were not available and 170 gave no usable values |
| Public founder catalog | B73, Mo17, Oh43, A632… | Curated | Completes ancestry walks; GRIN PI numbers stored as aliases |
| Product names (`data/curated/product_names.csv`) | Links a name a hybrid was sold or registered under to its breeder's code, and so to its patent and parents | Collected **2026-12-25** | USDA and OECD seed certification lists (codes printed as synonyms) and the EU plant variety office register (breeder's reference). 154 patented hybrids, nearly all Pioneer. Bayer's CH codes are on none of these lists |
| Trials printed in hybrid and inbred patents (`data/curated/hybrid_trials.csv`) | Yield, moisture, standing, height and disease results of a hybrid beside its check hybrids, and the combining ability of inbreds drawn from them | Patents read **2026-12-25** | 186,904 values from 1,770 hybrid patents and 1,569 inbred patents. All 3,599 hybrid patents and 3,853 inbred patents on file were read; the rest print no trial against another hybrid, or none that could be read safely. US 9,090,905 was not available. See [Hybrid trials and combining ability](#hybrid-trials-and-combining-ability) |
| Patent page images, US Patent and Trademark Office (`data/curated/patent_records.csv`) | Seed deposit (accession) numbers and inventors | `image-ppubs.uspto.gov`, read **2026-12-26** | 1,069 inbred patents the seed workbook lacked, and about 130 re-read because their entry looked wrong or cut the inventors short. Every inbred patent has inventors and dates. 46 lines have no accession number: 39 share a patent that deposits another line or none, and 7 patents (US 6849790, 7368641, 7453030, 7456342, 9258959, 9371542, 12419251) were printed with the number left blank. Nine numbers are printed in the patents of two or more lines and are kept as printed. Where a patent contradicts itself, the number in its deposit statement is used (G2202 PTA-5973, G6103 PTA-6946). Older PTA numbers agreed with 2,227 of 2,244 page readings and the rest were settled by hand; 529 were not checked this way |

## Not comprehensively live (and why)

- **GRIN-Global NPGS** returned HTTP 503 during the build. PI numbers for founders are stored; a live accession pull is a next step.
- **MaizeGDB** is behind Cloudflare; pedigree viewer / stock dumps were not harvested.
- **Google Patents** blocked automated queries. FPO + USPTO PDF endpoints are the working path.
- The seed workbook stops in 2019, so later grants come from patent office records.

## Are we sure we have every actively patented field-corn inbred?

**No.** We have a large, normalized, multi-source graph, not a legal completeness guarantee.

Grants since 2016, hybrids above all, are known to be incomplete.

Verification checklist for a given line:

1. Open the inbred page → Protection tab. Confirm patent number, issue, expiration, maintenance-fee flag.
2. Cross-check the number on USPTO / FPO (`US{number}`).
3. If PVP exists, match AMS application # and certificate status.
4. Treat `completeness` and confidence badges as data-density, not truth.

## Hybrid trials and combining ability

**What is kept.** A number is kept when the table proves it (the printed difference or ratio agrees), when two separate readings of the page agree, or when it was read clearly and nothing contradicts it.

**Common scales.** Ratings run 1 to 9 with 9 best, so Bayer's (1 best) are turned round. Lodging is the percent lodged, though Pioneer prints the percent *not* lodged. Heights are in cm, yields in bu/ac. Older Bayer tables head a column "MST PTS" and call it moisture; where its values are about 8 to 12 it behaves as yield per point of moisture and is stored as that. This is our reading, not the patents'.

**General combining ability (GCA)** is what a line adds to its hybrids, whoever the other parent is. The site ranks inbreds by it, not hybrids. A line has one of three, the surest first, and lists never mix them:

| Shown as | Source | Lines ranked for yield |
|---|---|---|
| Pioneer's breeding values | "BLUP" tables Pioneer printed, patents 2012 to 2020 | 502 |
| Pioneer's combining ability reports | How the line's hybrids did in percent of the trial mean, patents 2005 to 2014 | 280 |
| Worked out from trials | Our estimate from every printed comparison | Bayer 280, Pioneer 345 |

- **Worked out from trials** (`cornpedia/combining_ability.py`): a hybrid is the sum of its two parents and a rest of its own. Only differences inside one printed comparison count. A parent the patent does not name is treated as an unknown draw. Only lines connected through shared hybrids and checks are used. A line is ranked with two hybrids or more, or for yield with a table over several testers.
- **Beside like lines**: each value is what is left after maturity, year and pool are taken out by regression within the company. Lines at either end of the maturity range are held against the nearest maturity with enough lines. The maturity may be an estimate (see [Relative maturity](#relative-maturity-erm)); a line with none gets no value.
- **Companies stay apart**: Pioneer and Bayer (DeKalb, Monsanto, Holden and Asgrow) share no check hybrid in these patents.

**Naming both parents** (`cornpedia/ingest/same_trials.py`). Older Pioneer inbred patents test "hybrid containing PH123" and do not name the other parent. Pioneer printed the same trial in several patents, so equal means trait after trait, for the hybrid and its check, show that "hybrid with PH8CW", "hybrid with PH6WA" and 34D71 are one hybrid: PH6WA × PH8CW. Of 1,261 such trial rows, 701 remain unnamed. 76 hybrids sold under a name got one or both parents this way; no patent states these parents, so the hybrid's page says how they were found. Two hybrids whose patents do name the parents agreed.

**How far to trust it.** One hybrid in ten was left out in turn, and its result predicted from its two parents:

| Correlation of predicted with printed | Yield | Moisture | Plant height | Test weight |
|---|---|---|---|---|
| Bayer (680 hybrids for yield) | 0.62 | 0.51 | 0.59 | 0.71 |
| Pioneer (197 hybrids for yield) | 0.56 | 0.33 | 0.77 | 0.79 |

- Leaving out a year of patents at a time was harder: 0.55 for Pioneer yield and 0.26 for Bayer, and 0.10 for Bayer hybrids seen nowhere else. It ranks lines within known trials better than it foresees new ones.
- Our Pioneer estimates agree only weakly with Pioneer's own reports (about 0.3), which is why the printed values come first.
- Pioneer's breeding values still differ by about 11 bu/ac after maturity and year, partly from where lines were tested.
- Results are the companies' own, from trials they chose to print.

**Not used.** Paired tables of Garst, Golden Harvest and some Syngenta patents name their checks only "Hybrid 1"; Limagrain's results are stored but not used for combining ability, because its long hybrid names are misread too often.

```bash
python scripts/read_hybrid_patents.py LIST FOLDER      # hours: downloads and reads, deletes each PDF
python scripts/read_hybrid_trials.py --hybrids FOLDER --inbreds FOLDER [FOLDER ...]
python scripts/read_combining_ability.py FOLDER [FOLDER ...]   # Pioneer's printed GCA tables
python scripts/ingest_hybrid_trials.py                 # a minute: tables, parents and combining ability; run again when maturities change
                                                       # (it also renews the estimated maturities)
```

## Expanding coverage

Parked: finish 2019–2026 inbred pedigrees (Pioneer OCR works; Monsanto/Syngenta still open). See **[BACKLOG.md](BACKLOG.md)**.

```bash
python scripts/fetch_patents.py --limit 400
python -m cornpedia.ingest.build
```

Drop newer AMS monthly XLSX into `data/public/` and re-run the field-corn filter + build.

## Checks on trait values

`python -m cornpedia.ingest.trait_checks` applies them and can be run again safely.

- Lengths and heights are in centimetres, yields in bu/ac, and every rating runs 1 to 9 with 9 the most resistant.
- Misreadings are corrected or removed. A number printed for a hybrid is filed under "test hybrids", not under its parent.
- A printed number that could not be settled stays on file with a mark in `traits.environment` (`cornpedia/ingest/marks.py`) and is not ranked. Values looked up one by one are in `data/curated/trait_checks.csv`, with reasons.
- Days and heat units are ranked only when counted from emergence. `scripts/check_day_counts.py` works out which certificates counted from planting.
- A patent and a certificate are never averaged. One value is ranked, and the line's page shows the other where they differ by more than 1%, marked "Far apart" past half the usual range (4 points for ratings).
- Patents on several lines: `scripts/read_many_line_patents.py FOLDER --write` gives each line only the table headed with its name. A table reprinted in several patents counts once.

## Relative maturity (ERM)

`maturity_rm` holds printed values only, and `maturity_basis` says what kind: a number, the middle of a printed range (up to 15 days wide), or a word such as MEDIUM LATE, for which a usual value stands in. `data/curated/line_maturity.csv` lists 171 figures read from patents and certificates that the first reading missed. Where a Syngenta patent prints both the line's own days and a hybrid RM, the hybrid RM is used.

A line not given a number has an estimate in `maturity_est`, kept apart and labelled on every page: the average of its hybrids, which is shown ahead of a printed range or word. A line with neither a range nor hybrids takes the average of its two parents. Checked against lines with a printed number, one hybrid lands within 3 days for 78% (551 lines), six or more for 84% (216), and both parents for 69% (751). The hybrid figures may flatter, because some printed numbers may themselves come from hybrids. Trends, family comparisons and pair scores use printed values only. Load: `python scripts/ingest_maturity.py`, after anything that adds hybrids or parents.

## Patent end dates

`cornpedia/ingest/patent_terms.py` holds the rule and `data/curated/patent_terms.csv` the USPTO's added days and disclaimer dates; `python scripts/ingest_uspto_dates.py` applies both. Against Google Patents on 2026-12-26, 45 later patents on a line and 15 others were read; two, US 8,884,126 and US 6,222,104, print an earlier date than the rule gives, and the printed date is used.

Limits: a line with one patent on file may still continue an application that is not on file, so its true end could be earlier. Patents of 2026 are not in the USPTO table yet; for those on inbred lines the added days were read from the patents themselves, and for hybrids they are missing.
