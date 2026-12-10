# What a DIGIPIN 3D twin costs to run, and who keeps it current

_Written 2026-12-10. It uses the cost split from the Dec 8 "What a digital twin costs" post: reality capture, modelling and asset data, sensors and connectivity, software and integration, people and validation, and ongoing updates. The accuracy numbers come from [ACCURACY_3D.md](ACCURACY_3D.md). All figures are indicative ranges, not quotes. Where no published Indian rate was found, the figure is marked as an assumption._

## Start with one bounded decision

The post's advice is to fund a twin for one decision, not "a twin of the city". For DIGIPIN, the strongest first candidate is:

> **Monsoon waterlogging in one ward cluster (~25 km²):** which streets flood, how deep, and where a drain or pump would help most.

There are three reasons to start there. The open model already fails the flood-grade terrain target: open DEMs reach 1–7 m RMSE, and drainage work needs ≤ 0.25 m. The decision has a clear owner, the ULB's storm-water drain department. And every monsoon tests the answer. Other good bounded decisions are tower-height checks for fire and airport clearance in one district, and rooftop solar for one ward.

## Who keeps it current

| Role | Who | Keeps |
|---|---|---|
| **Twin steward**, one named person | The ULB's GIS cell, or the Smart City SPV / ICCC that runs it | The authoritative captured model, the capture contract, the yearly budget line, and acceptance of each update |
| Platform and open layer | DigiPin team | DIGIPIN keying, the open-data layers, pipelines and re-bakes, the quarterly accuracy check (`scripts/check_3d_accuracy.py`), change flags, and publishing |
| Ground control | Survey of India (CORS network) and an empanelled DGPS surveyor | Independent checkpoints, kept out of model processing |
| Change feeds | Building permission system (OBPS), completion certificates, property-tax mutations, and the utilities | An event each time a building is approved, completed or demolished, so updates follow real change |
| Capture vendor | Selected by tender, with an AMC | Re-flights of changed areas each year, and a full re-capture every 3–4 years |

**Handover rule:** the capture contract names the steward, the update cadence, a budget line from year 2, and the acceptance test (the accuracy targets, checked against independent checkpoints). Without a named steward, a twin is about 3–5% stale after a year and misleading after three.

## How often it must be updated

Built-up area in the DigiPin cities grew about **2–6% a year** from 2016 to 2023. This is from Open Buildings Temporal, in `data/growth/ca_validation_*.json`: Delhi 3.7%, Bengaluru 2.7%, Hyderabad 3.8%, Pune 4.4%, Lucknow 5.7%. These figures count only new ground cover. Redevelopment upward is on top, and it is common in Mumbai, which reads −1.7% for exactly that reason.

| Layer | Update | Trigger |
|---|---|---|
| Footprints (open) | Quarterly | New Overture release (monthly) |
| Footprints (captured) | Yearly, for changed cells only | Satellite change detection on DIGIPIN L8 cells, plus OBPS completions |
| Heights | Yearly; tower districts on each completion certificate | Open Buildings Temporal is annual |
| Terrain | Every 3–5 years | Major earthworks, new flyovers or metro lines, or after a flood that changed the ground |
| Sensors | Live; recalibrate every 6–12 months | — |
| Accuracy check | Quarterly (open layer) and after every capture | — |

## Three-year cost (₹, indicative)

### A. Open-data twin, as today (13 cities, no new capture)

| Part | Year 1 | Years 2 and 3, each | Basis |
|---|---|---|---|
| Reality capture | 0 | 0 | Overture, Open Buildings, Copernicus, GEDI: all open |
| Modelling and asset data | 0 | 0 | Scripted re-bakes; labour sits under People |
| Sensors and connectivity | 0–0.5 L | 0–0.5 L | Public feeds (weather, AQI, river); paid API tiers only if needed |
| Software and integration | 8–13 L | 8–13 L | Earth Engine commercial Basic, $500/month ≈ ₹5.2 L/yr at ₹87/$; hosting and storage ₹1–2 L; DISHA LLM use ₹2–6 L (assumption) |
| People and validation | 18–34 L | 13–20 L | 1 GIS/data engineer ₹10–15 L loaded, plus 0.5 QA analyst ₹2–3 L (AmbitionBox GIS ranges). Year 1 adds 650 DGPS checkpoints (50 per city) at ₹1,000–2,500 each (assumption); later years refresh ~10%. |
| Ongoing updates | 0.5–1 L | 0.5–1 L | Earth Engine compute beyond the plan's included hours |
| **Total** | **₹27–48 L** | **₹22–35 L** | **3 years ≈ ₹0.7–1.2 cr** |

This buys planning-grade accuracy where the open data allows it. It does not buy flood-grade terrain or correct towers (see ACCURACY_3D.md).

### B. Bounded pilot: waterlogging in one ~25 km² ward cluster

| Part | Year 1 | Years 2 and 3, each | Basis |
|---|---|---|---|
| Reality capture | 29–81 L | — | Drone LiDAR and 5 cm photogrammetry at ₹1–3 L/km². Tamil Nadu ULB tenders for LiDAR and oblique-camera LoD1 work out near ₹1 L/km²; LiDAR runs 2–3× the cost of RGB. Ground scans of ~5 underpasses ₹3–5 L. 50 checkpoints ~₹1 L. |
| Modelling and asset data | 12–25 L | 2–5 L | LoD2 buildings, 0.5 m DTM and the drain network at ₹0.5–1 L/km² (assumption) |
| Sensors and connectivity | 17–33 L | 2–3 L | 15 water-level sensors and 5 rain gauges at ₹0.75–1.5 L each installed (assumption), plus SIMs and maintenance |
| Software and integration | 13–23 L | 8–13 L | The platform as in A, plus a one-off ₹5–10 L link to the ICCC and grievance system |
| People and validation | 17–22 L | 17–22 L | 1 GIS engineer and 0.5 field technician; a validation walk each monsoon |
| Ongoing updates | — | 3–15 L | Re-fly the 10–20% of cells flagged by change detection |
| **Total** | **₹0.9–1.8 cr** | **₹0.3–0.6 cr** | **3 years ≈ ₹1.5–3.0 cr** |

### C. Whole city at capture grade (Indore, ~280 km²)

| Part | Year 1 | Years 2 and 3, each | Basis |
|---|---|---|---|
| Reality capture | ₹3.4–7.4 cr | — | Aerial LiDAR and oblique imagery at ₹1–2 L/km². Mobile LiDAR on ~800 km of arterials at ₹5–15k/km (assumption; no published Indian rate). Ground scans of flyovers and the metro ₹0.2–0.5 cr. ~300 checkpoints. |
| Modelling and asset data | ₹1.4–2.8 cr | ₹0.2–0.4 cr | LoD2 city model |
| Sensors and connectivity | ₹0.9–1.7 cr | ₹0.15 cr | ~100-node flood network |
| Software and integration | ₹0.2–0.4 cr | ₹0.2–0.4 cr | |
| People and validation | ₹0.5–0.75 cr | ₹0.5–0.75 cr | A team of 4–5 |
| Ongoing updates | — | ₹0.5–1.1 cr | Yearly change capture of 15–20% of the area |
| **Total** | **₹6.4–13 cr** | **₹1.6–2.8 cr** | **3 years ≈ ₹10–19 cr** |

**Comparisons (public figures):**
- BMC (Genesys): ₹155.85 cr for Mumbai's 3D city model and change detection, with a 3-year maintenance contract. That is about ₹30 L/km², and it includes property-level surveys.
- Hubballi-Dharwad: ₹23.51 cr, about ₹11 L/km².
- Mysuru: ₹15 cr for an AI-led 3D property survey.
- Tamil Nadu ULB LoD1 tenders (Erode ₹1.04 cr, Vellore ₹0.84 cr, Cuddalore ₹0.26 cr): about ₹1 L/km², for capture and LoD1 only.

Scenario C, at ₹3.5–7 L/km² over three years, sits between the bare-capture tenders and the full property-survey programmes.

## Recommendation

1. **Keep running A.** It is cheap, and the accuracy check now shows where it falls short. Do the free fixes in ACCURACY_3D.md: Copernicus terrain, bias-corrected heights, and tower overrides.
2. **Sell B to one ULB** as the first paid twin. It costs ₹1.5–3 cr over three years, answers one decision, and has a named steward. Whether it worked shows up after the first monsoon.
3. **Grow to C only after B proves its value.** Reuse the B capture specs, area by area: photogrammetry for tower districts, drone LiDAR for low and tree-covered ground, and ground scans under structures.

## Keys and accounts this needs

- **Earth Engine commercial plan.** The `van-suraksha-alert` project reported "exceeded its noncommercial compute quota … restricted mode" during this run. The check still finished, but any paid or ULB work needs the commercial tier, Basic at $500/month.
- Nothing else. Overture, Copernicus, GEDI, Wikidata and the Terrarium tiles need no key.

## Sources

- BMC award: [Genesys exchange filing](https://bseindia.com/xml-data/corpfiling/AttachHis/1c72de6a-6184-453c-ace6-ee3613ef516a.pdf), [BMC RFP](https://www.mcgm.gov.in/irj/go/km/docs/documents/Tenders/ETH/ETH_8000054009_231023.pdf)
- Hubballi-Dharwad: [News Karnataka](https://newskarnataka.com/hubballi/hubballi-dharwad-gears-up-for-3d-gis-survey-to-boost-property-tax/04042025/). Mysuru: [Star of Mysore](https://starofmysore.com/digital-twin/amp/)
- Tamil Nadu ULB tenders: [tenderdetail #57060042](https://www.tenderdetail.com/Indian-Tenders/TenderNotice/57060042/c7c9c6eb60be3c687faa4766322debec), [#56467914](https://www.tenderdetail.com/Indian-Tenders/TenderNotice/56467914/712185370ec407902e10ea8e3cfd0b30)
- Drone survey rates: [Axesmap](https://blog.axesmap.com/drone-survey-cost-india/). Earth Engine pricing: [Google Cloud](https://cloud.google.com/earth-engine/pricing). Salaries: [AmbitionBox GIS Analyst](https://ambitionbox.com/profile/gis-analyst-salary), [Senior GIS Analyst](https://ambitionbox.com/profile/senior-gis-analyst-salary?page=1)
- Survey of India digital twins: [ThePrint](https://theprint.in/india/survey-of-india-ties-up-with-private-firm-for-dynamic-digital-mapping-cities-set-to-get-3d-twins/1855658)
