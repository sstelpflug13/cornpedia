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
