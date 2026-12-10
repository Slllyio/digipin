# How accurate is the 3D city? Targets and a first check

_First run 2026-12-10. Re-run with `python3 scripts/check_3d_accuracy.py`; the numbers are in `data/qa/accuracy_3d.json`._

The 3D city has three parts, and each one comes from a different open source:

| Part | What the app draws | Source |
|---|---|---|
| Footprints | Overture buildings (release 2026-11-18.0) | OSM hand-traced, plus Microsoft and Google machine-learned outlines where OSM has none |
| Heights | Overture `height`/`num_floors` when tagged; otherwise the baked DIGIPIN L8 grid (~60 m cells), ±15% per building | Google Open Buildings 2.5D Temporal (2023), mean over built pixels |
| Terrain | AWS Terrarium tiles at z13 (`js/terrain.js`) | SRTM-based, ~30 m |

In the nine sample windows, the baked grid sets the height of **90–99.9% of buildings**. Only 0–8% carry an Overture height or floor tag, and up to 7% fall back to the footprint estimate. In practice, the height check is a check of the baked grid.

## Targets

These are **planning-grade** targets: what an open-data, DIGIPIN-keyed twin should reach for block-scale planning (heat, flood screening, density, solar). **Engineering-grade** work, such as drainage design, setback enforcement or property tax, needs fresh capture with surveyed control. Those targets are listed for comparison and are not tested here.

| Output | Planning-grade target (tested) | Engineering-grade (needs capture) |
|---|---|---|
| Footprint completeness | ≥ 90% of reference buildings present | ≥ 98% |
| Footprint position | 90% of centroids within 3 m; median IoU ≥ 0.6 | corners within 0.3 m (RMSE), against DGPS checkpoints |
| Building height | mean abs. error ≤ 3 m (≈ 1 floor); ≥ 70% within ±3 m | ≤ 1 m RMSE (LoD1/LoD2 from LiDAR or photogrammetry) |
| Tall buildings (≥ 50 m) | ≥ 80% within ±20% | within ±2% |
| Terrain (bare ground) | RMSE ≤ 3 m; 90% of errors ≤ 5 m | RMSE ≤ 0.25 m (the level Tamil Nadu ULB tenders ask for, 0.5 m DEM grid) |

The method follows the Dec 9 post: an agreed tolerance for each output, checked against points that did not go into the model. Point density is not accuracy, so every number below compares the model with a separate measurement.

## Reference data, and where it is weak

No open, surveyed checkpoints exist for Indian cities. Survey of India benchmark heights and CORS positions are not published as open point data, and municipal 3D surveys (BMC, Hubballi-Dharwad, Mysuru) are not open either. This check therefore uses the best independent open sources and states their limits:

| Check | Reference | Why it is independent | Weakness |
|---|---|---|---|
| Footprints | Google Open Buildings v3 polygons (confidence ≥ 0.75) | different imagery and model from OSM and Microsoft. Overture's own Google-sourced part is skipped as circular | machine-learned, not surveyed; has its own registration shift (see below) |
| Heights (per building) | OSM `height` / `building:levels` × 3.3 m (via Overture) | hand-entered by mappers | unverified; floor height varies 3–4.5 m; few tags outside Bengaluru, Delhi, Mumbai and Chennai (109 in Indore) |
| Heights (laser) | GEDI L2A rh98 (spaceborne lidar, 25 m shots), quality-filtered, on built-up shots with < 10% trees | a direct laser measurement | 25 m footprint and ~10 m position error; rh98 includes water tanks and stair towers; only 44–381 usable shots per city |
| Tall buildings | Wikidata buildings with a published height, or floors × 3.5 m | public record of named towers | coordinates often 20–80 m off; some entries are wrong (India Tower is listed at 441 m but was never finished) |
| Terrain | GEDI ground returns (`elev_lowestmode`) where rh98 < 3 m, ellipsoid converted to EGM96 | laser ground hits | ~1 m vertical noise on slopes, ~10 m position error; Mumbai has only 98 land shots |

## Results

### Footprints: mostly complete, but sources disagree by 3–8 m

| Window | Reference buildings found | OSM median IoU | OSM centroid offset, median / 90th pct | Shared shift (OSM vs Google) |
|---|---|---|---|---|
| Delhi, Connaught Place | 80% | 0.43 | 5.5 / 10.6 m | 3.7 m |
| Delhi, Dwarka | 81% | 0.40 | 4.9 / 8.7 m | 3.7 m |
| Mumbai, Lower Parel | 69% | 0.46 | 7.8 / 16.1 m | 6.6 m |
| Mumbai, Andheri East | 69% | 0.41 | 7.5 / 12.9 m | 6.7 m |
| Bengaluru, Koramangala | 90% | 0.38 | 4.3 / 6.7 m | 4.0 m |
| Bengaluru, Whitefield | 89% | 0.41 | 4.4 / 6.0 m | 3.9 m |
| Indore, Rajwada | 88% | 0.43 | 3.3 / 5.9 m | 1.2 m |
| Indore, Vijay Nagar | 90% | 0.45 | 3.1 / 5.4 m | 1.8 m |
| Chennai, T. Nagar | 87% | 0.46 | 4.1 / 7.0 m | 1.8 m |

- **Completeness:** 69–90%. Bengaluru, Indore and Chennai are close to the 90% target. The Mumbai windows miss about 31% of buildings, and so do the Delhi windows about 20%.
- **Position fails the 3 m target in every city.** Much of the gap is one shared shift, not random error. OSM outlines sit 1–7 m **west** of Google's in all nine windows, and Microsoft's outlines lean the same way in seven of eight. Two independent sources agreeing points to Google's imagery registration as the likely outlier. Without surveyed corners, though, we cannot say which source is right. The app mixes all three sources, so neighbouring buildings drawn from different sources can be offset from each other by this much. Mumbai is worst, at 6.6 m.
- **IoU of 0.38–0.46 is under the 0.6 target.** Part of this is the shift, and part is that OSM often draws a whole terrace or block as one polygon where the ML layer splits it.

### Heights: right on average for low-rise, far off for towers

Baked grid against OSM tags (signed error = model − reference):

| City | Tagged buildings | Median error | Mean abs. error | Within ±3 m |
|---|---|---|---|---|
| Delhi | 8,998 | −3.2 m | 5.1 m | 37% |
| Mumbai | 8,332 | −0.2 m | 10.0 m | 37% |
| Bengaluru | 13,029 | −1.6 m | 6.5 m | 47% |
| Indore | 109 | −1.7 m | 4.2 m | 49% |
| Chennai | 7,967 | −1.3 m | 4.0 m | 53% |
| Kolkata | 1,593 | −2.1 m | 5.2 m | 50% |

Against GEDI lidar on built-up shots, both Open Buildings 2.5D and the baked grid read **3–6 m low** (median), with a spread (NMAD) of 3–4 m. Mumbai's spread is 7–9 m. Tall buildings (n = 62, Wikidata):

| Band | Buildings | Baked grid within ±20% | App (with Overture tags) within ±20% | Baked median error |
|---|---|---|---|---|
| 30–50 m | 17 | 35% | 41% | −0.4% |
| ≥ 50 m | 45 | 13% | 29% | −51% |
| ≥ 100 m | 28 | 4% | 25% | −63% |

- **Every city misses the 3 m target.** The model is about one floor too low (−1 to −3 m), and only 37–53% of buildings fall within ±3 m. Chennai and Indore come closest.
- **Towers are the big failure.** Open Buildings heights stop near 99 m, and averaging over a 60 m cell dilutes a slim tower further. A 250–360 m Mumbai tower draws at 60–100 m unless OSM carries its height. Where a mapper tagged it (World One, The 42, Palais Royale), the app is right.

### Terrain: within target; a better open DEM exists

| City | Ground shots | App DEM (Terrarium) RMSE / LE90 | Copernicus GLO-30 RMSE / LE90 |
|---|---|---|---|
| Delhi | 1,264 | 2.8 / 4.2 m | **1.1 / 1.5 m** |
| Mumbai | 98 | 7.2 / 9.3 m | 5.7 / 7.0 m |
| Bengaluru | 572 | 3.0 / 4.6 m | **1.8 / 2.5 m** |
| Indore | 764 | 1.9 / 2.6 m | **1.3 / 1.7 m** |
| Chennai | 217 | 5.3 / 5.7 m | 4.6 / 4.6 m |
| Kolkata | 215 | 4.2 / 5.6 m | **3.0 / 2.1 m** |

- **Delhi, Bengaluru and Indore meet the 3 m target. Mumbai, Chennai and Kolkata do not.** Those three are coastal or deltaic, with few clean ground shots, so their reference is the weakest. GEDI also sees water and mangrove surfaces there.
- **Copernicus GLO-30 beats the app's Terrarium DEM in every city,** by roughly half the error in the inland ones. This is the cheapest accuracy gain available.
- No open DEM gets near the 0.25 m that flood drainage work needs. Only LiDAR capture does.

## What this means for capture (the Dec 9 post, applied)

Pick the capture method area by area, where open data fails the target:

| Where the open model fails | Method | Why |
|---|---|---|
| Tower districts (Mumbai Lower Parel, Worli, BKC; Gurugram/Noida edges; Kolkata New Town) | Oblique **photogrammetry** (drone or aircraft) | roofs and facades are visible; fixes the −50% tower heights |
| Low-lying and tree-covered ground (Mumbai, Chennai and Kolkata flood zones; Bengaluru lake beds) | **Drone LiDAR** | reaches ground through canopy gaps (not dense cover); gets terrain from 3–7 m to < 0.25 m |
| Under flyovers, metro viaducts, subways, covered markets | **Ground or mobile laser scanning** | aircraft can't see under structures |
| Everywhere else (low-rise, open) | Keep open data; patch with OSM height tags | already near target; capture would buy little |

Each capture needs its own **independent checkpoints**: DGPS or Survey of India CORS-tied points (about 50 per city, half on roofs and corners, half on bare ground), kept out of the processing.

## Cheap fixes we can make without new capture

1. **Switch the terrain to Copernicus GLO-30.** It halves the terrain error inland, and it is open (ESA licence).
2. **Use GEDI rh98 and OSM tags to correct the baked grid.** It is biased 3–6 m low. A per-city offset would bring the median close to zero (the spread stays).
3. **Lift the tower cap.** Where Wikidata or OSM give a height or floor count for a named tower, use it ahead of the baked grid.
4. **Flag the footprint source on hover,** so users know which buildings carry the 3–7 m Google shift.
5. **Run this check in CI quarterly** after each Overture or Open Buildings refresh. It takes about 25 minutes and needs no keys beyond Earth Engine.
