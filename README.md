# Cornpedia

Open field-corn instrument for **inbred pedigrees**, **patent / PVP state**, **disclosed hybrid partners**, and **which lines were crossed with which**.

Built as a more complete, inspectable alternative to closed commercial query systems. Field corn only.

## The two questions

1. How many **patented progeny** did this inbred create as a parent?
2. How many **commercial hybrids** did it create, and with which complementary lines?

Every count is precomputed, indexed, and traceable to a source row.

## Quick start

```bash
cd cornpedia
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m cornpedia.ingest.build
streamlit run app/Home.py
```

## Share a stable URL (Streamlit Community Cloud)

This is a Streamlit + SQLite app, so it cannot live on `*.grok.me` (that host is for Grok Build Mode front-ends). Testers should use a Streamlit URL.

1. Push this repo to GitHub (public is simplest for the free Cloud tier).
2. Open [share.streamlit.io](https://share.streamlit.io), sign in with GitHub, **New app**.
3. Set **Main file path** to `app/Home.py`.
4. Deploy. You get a stable link like `https://<app-name>.streamlit.app`.

The committed `data/cornpedia.sqlite` (~47 MB) is the running graph. Patent/PVP PDF caches are not in git. Local `streamlit run app/Home.py` remains the place to beta-test changes; push to GitHub to update the public app.

Optional: pull quantitative traits from public utility-patent full text (FreePatentsOnline) before building:

```bash
python scripts/fetch_patents.py --limit 200
python -m cornpedia.ingest.build
```

To add parents read from a patent, append the line to `data/curated/published_pedigrees.csv` and run `python scripts/ingest_published_pedigrees.py`. It only fills blanks.

To join two records that are one line, or to correct parents or hybrid parents, edit `same_line.csv`, `pedigree_corrections.csv` or `hybrid_parents.csv` in `data/curated/`, then run `python scripts/fix_line_counts.py` and `python scripts/ingest_hybrid_trials.py`.

## What you get

- Searchable catalog with protection, heterotic group, RM, assignee/origin, progeny and hybrid counts
- Inbred dossier: pedigree network, patent/PVP timeline, progeny list, hybrid partners, extracted traits, breeding cards
- Compare 2–4 lines (shared founders, trait panels, pair score)
- Pedigree explorer: ancestor and descendant trees drawn as branches as wide as the expected share, and which lines trace to a Pioneer commercial hybrid
- Founder contribution + genetic-bottleneck view (B73, Mo17, …)
- Heterotic pairing heatmap + ranked complementary partners
- Home: Stiff Stalk and Non-Stiff Stalk lines as two joined spirals; click a line for its pedigree tree, hybrids, core data and patent totals
- Stories on the map: a few steps each on P3737, FBLL, B73, Iodent and Pioneer tassels, counted from the database (`cornpedia/analysis/stories.py`)
- The map's address keeps the chosen line, color, filters and story, so a copied link reopens the same view
- Product names decoded: search P1197 to reach X08D492, its patent and its parents
- Any recorded trait shown along a line's family tree, and a one-page card per line that prints on one sheet
- Links to USDA GRIN ear photos for lines GRIN holds (`data/curated/grin_photos.csv`; no images are stored)
- On each line's page: the line beside its two parents, what its progeny tend to have in common, and the nearest lines in recorded traits, unprotected ones first (`cornpedia/analysis/families.py`)
- Trait trends: any plant or ear trait by decade, pool, maturity group and company
- Pool admixture: expected share of each line's pedigree from the opposing heterotic pool, by company and decade
- Protection that has just ended or is about to end
- CSV + full SQLite export

## Architecture

```
cornpedia/
  cornpedia/           # library
    ingest/build.py    # workbook + AMS PVP + founders + patent cache
    names.py           # aggressive identity
    pedigree.py        # Purdy notation, including <n< backcross
    status.py          # on-patent / on-pvp / pending-pvp / off-patent / ex-pvp / no-record
    traits.py          # yield, moisture, lodging, snap, disease…
    analysis/          # pair scores, expiring protection
    viz/               # home galaxy, family trees, timeline
  app/                 # Streamlit HUD
  data/raw/Maize_PF.xlsx
  data/public/         # AMS PVP, patent HTML cache
  sql/schema.sql
```

Heterotic convention in this build: **female = SS (stiff stalk)**, **male = NSS**. Founder cores: B73/B74/B14/B37/A632/PHG39/PHJ40 (SS) and PHR03/PH207/C103/Mo17/Oh43/Oh7/LH82 (NSS).

G2F public phenotypes (2014–2023) and the PHG genotyped-inbred key are ingested.

Pair scores are not official recommendations. See [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).

## License

MIT. Patent and PVP texts remain the works of their assignees / USDA; Cornpedia stores derived facts with provenance.
