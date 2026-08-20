# Data sources and coverage

Cornpedia is field-corn only. Sweet corn and popcorn are dropped at ingest.

## Loaded in the current snapshot

| Source | Role | Freshness | Coverage note |
|---|---|---|---|
| `data/raw/Maize_PF.xlsx` | Primary identity + pedigrees + Hybrid_n partners + patent/PVP columns | User extract (CPIS-style) | ~4,259 inbred rows, 2,275 patented hybrids, 16 synthetics |
| USDA-AMS PVP Application Status Report | Official PVP applications / certificates | File dated **2026-06-03** | 3,114 **field corn** rows; 143 pending; newest issued **2026-04-03** |
| USPTO utility patents via FreePatentsOnline | Quantitative traits + claims | Cached HTML under `data/public/patents/` | Prioritized by disclosed hybrid count, then remaining patent numbers |
| Public founder catalog | B73, Mo17, Oh43, A632… | Curated | Completes ancestry walks; GRIN PI numbers stored as aliases |
| CPIS public pages | Heterotic definitions, patent-term rules | 2026-08 | **Paywalled CPIS search is not scraped** |
| TIGER/Line counties (Plotly GeoJSON) | Adaptation choropleth | Bundled | Corn Belt FIPS used by the G×E demo layer |

## Not comprehensively live (and why)

- **GRIN-Global NPGS** returned HTTP 503 during the build. PI numbers for founders are stored; a live accession pull is a next step.
- **MaizeGDB** is behind Cloudflare; pedigree viewer / stock dumps were not harvested.
- **Google Patents** blocked automated queries. FPO + USPTO PDF endpoints are the working path.
- **CPIS weekly commercial DB** is subscription-only. The seed workbook is treated as a CPIS-style extract, **not** as a guaranteed current dump of every 2026 issue.

## Are we sure we have every actively patented field-corn inbred?

**No.** We have a large, normalized, multi-source graph, not a legal completeness guarantee.

CPIS public “What’s New” (week of 2026-08-05) reports **85 inbred patents and 180 hybrid patents issued in 2026-current**. Those recent grants are only in Cornpedia if they already appear in the seed workbook or if a later patent fetch / PVP match added them. Utility patents are **not** in the AMS PVP spreadsheet.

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
