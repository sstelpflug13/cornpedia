# Cornpedia backlog

Open work parked mid-stream. Newest first.

## Finish 2019–2026 inbred patent pedigrees (parked 2026-08-17)

**Why:** Catalog `n_patented_progeny` is undercounting because the seed workbook goes stale around 2019. Direct children is the correct definition; the gap is missing *new* inbred grants (Pioneer + Syngenta + Monsanto/Bayer), not the counter itself.

**Check lines:** `CV093813` should have ≥1 patented child (`CV953733` = `CV093813 × CV998548`, US12667066). `PH1V5T` was still 2 when we stopped.

**Parked state**
- ~315 recent inbreds inserted from FPO titles (`source` `uspto_recent`), most still without pedigrees.
- **35 Pioneer** pedigrees attached via USPTO PDF + Tesseract (`scripts/ocr_recent_pedigrees.py`).
- Monsanto/Bayer recent grants: **0** origin pedigrees. Those PDFs name hybrid partners, not “derived from a cross between the lines X and Y”.
- Syngenta title listing never finished (FPO 429 / connection reset).
- HTML full text still blocked: FPO reset, Google Patents 503, Lens/EPO/PatentsView unusable without keys.
- OCR cache: `data/processed/ocr_cache/`. Work list: `data/processed/recent_patents_todo.json`.
- Parser: `scripts/ingest_recent_patents.py` (`extract_parents`, I→1, spaced `PH1 K8A`, house-consistent parents).

**Resume this way — do not retry the mixed HTML scrape**

1. **Pioneer-only OCR** on remaining `PH*` / `1P*` in `uspto_recent` with no `pedigree_raw`. High hit rate on last-page right column (“A cross was made between inbred line A and inbred line B”). Cached pages should be a fast second pass (also `PH] DAM` → `PH1DAM`).
   ```bash
   cd ~/cornpedia && PYTHONPATH=. python3 scripts/ocr_recent_pedigrees.py --from-db
   ```
   Consider filtering the todo to Pioneer before a long run.
2. **Monsanto/Bayer:** do **not** OCR the whole utility PDF. Try AMS PVP Exhibit A / breeding-history text, or wait for HTML full text. Reject mixed-house pairs (`CV* / PH*`) — those are hybrid partners.
3. **Syngenta:** re-list only after FPO/Google recover (`TTL/"Corn line"`, `TTL/"Inbred corn line"`, `TTL/"Variety corn line"`).
4. Recompute `compute_status_and_metrics`, then verify `CV093813` and `PH1V5T`.

**Do not count G2F tester crosses as commercial hybrids.**
