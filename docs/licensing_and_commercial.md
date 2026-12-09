# Licensing, data rights and commercialisation

> This note is project guidance, not legal advice. Before the first sale, have a lawyer check the
> product licence and the terms of every source used (data terms change).

## 1. What can be sold

| source class | examples | in a sold product? |
|---|---|---|
| **open** (CC BY 4.0 and similar) | MML open data (topographic DB, buildings 3D, DEM, laser 0.5 p, orthophotos), Statistics Finland open grids and Paavo, Syke, FMI, Fingrid, Digitraffic, HRI city data, Museovirasto, travel-time matrix | **Yes**, with attribution (`ATTRIBUTION.md` is generated automatically) |
| **share-alike** (ODbL) | OpenStreetMap | Yes. A derived *database* must be offered under ODbL, so ship OSM-derived layers as a separate ODbL product. Rendered maps/PDFs are "produced works" and need only the notice. |
| **internal** | MML laser 5 p, Statistics Finland 250 m Grid Database | **No** raw data or same-accuracy derivatives. Coarse indicators only after checking the terms (Statistics Finland: no single-cell disclosure). |
| **prohibited** | Google Maps Platform (satellite, Photorealistic 3D Tiles, Street View) | **Never** in the pipeline. The terms forbid caching, scraping, tracing features from imagery and building 3D models from the content. |

The code licence is **MIT** (permissive and compatible with commercial services). The code licence never covers third-party data.
The open-data product is **CC BY 4.0**, which matches most Finnish public sources and keeps the
attribution chain simple.

## 2. Product tiers (proposal)

1. **Open atlas** (free, Hugging Face / Zenodo, CC BY 4.0). Site-level scores and classes for nine cities,
   H3 summaries and methodology. Builds credibility and citations (a Scientific Data / Data in Brief paper,
   plus JOSS for the software).
2. **Professional data package** (paid licence or subscription). Quarterly refresh, all four profiles,
   noise footprints for every eligible site, sensitivity runs, GeoPackage + PostGIS dump, documentation
   and support. The value lies in curation, refresh, QA and the model, not in reselling the open inputs.
3. **Site studies** (consulting). Custom scenarios (fleet, ops/day, operating hours), field verification
   (structure, noise measurement, wind on the roof), stakeholder and acceptance work, and VRL 5+ studies.
4. **API** (later). Feasibility check for any address or footprint, for property owners and planners.

## 3. Likely customers in Finland

* **Cities**: Helsinki City Aviation, Espoo, Vantaa (Aviapolis), Tampere, Turku, Oulu. Uses: zoning, master
  plans, sustainable urban mobility plan (SUMP) integration, preparing U-space.
* **Aviation and traffic bodies**: Finavia (airport shuttle), Fintraffic (ANS/U-space), Traficom
  (evidence for zones/U-space).
* **Healthcare**: wellbeing services counties and university hospitals (HUS, Tays, TYKS, OYS, KYS) for
  medical logistics and HEMS-adjacent planning.
* **Property owners**: retail/office portfolio owners, parking operators and real-estate funds asking
  "is my roof a vertiport asset?".
* **Operators and OEMs** entering the Nordic market, and **consultancies** (engineering and planning firms)
  who resell it inside studies.
* **Insurers and energy companies** (DSOs: charging connection planning).

## 4. Before selling: checklist

- [ ] Re-verify the licence of every source in `sources.yaml` (`verified` field) and every attribution string.
- [ ] Run `openskyfi export … --channel commercial`. It must pass with no internal sources.
- [ ] Keep ODbL layers out of the CC BY package, or ship them as a separate ODbL product.
- [ ] Remove or aggregate anything that could identify individuals (no personal data is used; keep it so).
- [ ] Product disclaimer: screening results only, not an aeronautical, structural or environmental approval.
- [ ] Data-product licence (e.g. a commercial EULA for tier 2). Cite the CC BY sources inside it.
- [ ] Liability insurance for consulting deliverables.
- [ ] Trademark/name check for the product name in Finland and the EU (PRH / EUIPO).
