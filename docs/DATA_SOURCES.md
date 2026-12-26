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
| Trials printed in hybrid and inbred patents (`data/curated/hybrid_trials.csv`) | Yield, moisture, standing, height and disease results of a hybrid beside its check hybrids, and the rankings drawn from them | Patents read **2026-12-25** | 186,904 values from 1,770 hybrid patents and 1,569 inbred patents. All 3,599 hybrid patents and 3,853 inbred patents on file were read; the rest print no trial against another hybrid, or none that could be read safely. US 9,090,905 was not available. See [Hybrid trials and rankings](#hybrid-trials-and-rankings) |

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

## Hybrid trials and rankings

**What is kept.** A number is kept when the table proves it (the printed difference or ratio agrees), when two separate readings of the page agree, or when it was read clearly and nothing contradicts it.

**Common scales.** Ratings run 1 to 9 with 9 best, so Bayer's (1 best) are turned round. Lodging is the percent lodged, though Pioneer prints the percent *not* lodged. Heights are in cm, yields in bu/ac. Older Bayer tables head a column "MST PTS" and call it moisture; where its values are about 8 to 12 it behaves as yield per point of moisture and is stored as that. This is our reading, not the patents'.

**Ranking.** Most hybrids never met in one trial, but many stood beside the same check hybrids. Within each comparison only the differences count; a hybrid's estimate comes from all of them together, pulled towards the average when there are few. Only hybrids connected through shared checks are ranked, and only within a company. Pioneer and Bayer share no check in their hybrid patents, and the few trials that hold both (Beck's, L & P) are too few to join them.

**"Hybrid with PH123".** Older Pioneer inbred patents test a hybrid of the line without naming its other parent. Tables that print the same means for it are taken as one hybrid; a second hybrid of the line is marked (2).

**How far to trust it.** Each block of 200,000 patent numbers (about a year) was left out in turn, and the difference between two checks in it was predicted from the rest. Correlation of predicted with printed differences:

| | Yield | Moisture | Test weight | Plant height | Stay green | Stalk lodging | Root lodging |
|---|---|---|---|---|---|---|---|
| Pioneer | 0.67 | 0.79 | 0.93 | 0.89 | 0.80 | 0.72 | 0.70 |
| Bayer | 0.75 | 0.78 | 0.89 | 0.88 | 0.87 | 0.63 | 0.86 |

Results are the companies' own, from trials they chose to print, and each hybrid was tested where it fits. Compare hybrids of like maturity.

**Not used.** Paired tables of Garst, Golden Harvest and some Syngenta patents name their checks only "Hybrid 1"; "inbred by tester" averages describe lines, not hybrids. Limagrain's results are stored but not ranked, because its long hybrid names are misread too often.

```bash
python scripts/read_hybrid_patents.py LIST FOLDER      # hours: downloads and reads, deletes each PDF
python scripts/read_hybrid_trials.py --hybrids FOLDER --inbreds FOLDER [FOLDER ...]
python scripts/ingest_hybrid_trials.py                 # seconds: tables and rankings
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

Limits: a line with one patent on file may still continue an application that is not on file, so its true end could be earlier. Patents of 2026 are not in the USPTO table yet, so any added days are missing.
