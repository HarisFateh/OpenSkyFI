# Data sources

Generated from `openskyfi/configs/sources.yaml` (`openskyfi catalog --markdown`), with notes on access
added below. **Redistribution classes are enforced by the export step.**

* `open`: can be redistributed and sold with attribution
* `share_alike`: derived *databases* must stay under the same licence (ODbL)
* `internal`: analysis inside the organisation only
* `prohibited`: never enters the pipeline

| id | dataset | publisher | licence | redistribution | layers | verified |
|---|---|---|---|---|---|---|
| `mml_topo_ogc` | [MML Topographic Database (OGC API Features)](https://avoin-paikkatieto.maanmittauslaitos.fi/maastotiedot/features/v1) | National Land Survey of Finland (Maanmittauslaitos) | CC BY 4.0 (MML open data) | **open** | buildings_2d, roads, land_use, water, elevation_points, power_lines | 2026-12-09 |
| `mml_buildings_3d` | [MML Buildings 3D (KMTK)](https://www.maanmittauslaitos.fi/en/node/14734) | National Land Survey of Finland | CC BY 4.0 (MML open data) | **open** | buildings_3d | 2026-12-09 |
| `mml_dem_2m` | [MML Elevation model 2 m (KM2) via WCS](https://avoin-karttakuva.maanmittauslaitos.fi/ortokuvat-ja-korkeusmallit/wcs/v2) | National Land Survey of Finland | CC BY 4.0 (MML open data) | **open** | dem | 2026-12-09 |
| `mml_laser_05p` | [MML Laser scanning data 0.5 p (open)](https://www.maanmittauslaitos.fi/en/node/398) | National Land Survey of Finland | CC BY 4.0 (MML open data) | **open** | dsm, roof_flatness | 2026-12-09 |
| `mml_laser_5p` | [MML Laser scanning data 5 p (licensed)](https://www.maanmittauslaitos.fi/en/node/398) | National Land Survey of Finland | MML licence for laser scanning 5 p (use inside the organisation) | **internal** | dsm_hd, roof_obstacles_hd | 2026-12-09 |
| `mml_orthophoto` | [MML Orthophotos](https://www.maanmittauslaitos.fi/en/maps-and-spatial-data/datasets-and-interfaces/product-descriptions/orthophotos) | National Land Survey of Finland | CC BY 4.0 (MML open data) | **open** | orthophoto, roof_segmentation | — |
| `statfi_pop_1km` | [Population grid 1 km x 1 km](https://geo.stat.fi/geoserver/vaestoruutu/wfs) | Statistics Finland (Tilastokeskus) | CC BY 4.0 | **open** | population | 2026-12-09 |
| `statfi_grid_db_250m` | [Grid Database 250 m (Ruututietokanta, paid)](https://stat.fi/en/services/statistical-data-services/geographic-data/grid-database) | Statistics Finland | Statistics Finland terms for the Grid Database (subject to charge) | **internal** | population_250m, income_250m, jobs_250m | 2026-12-09 |
| `statfi_paavo` | [Paavo - open data by postal code area](https://geo.stat.fi/geoserver/postialue/wfs) | Statistics Finland | CC BY 4.0 | **open** | income, jobs, demography | 2026-12-09 |
| `statfi_municipalities` | [Municipality boundaries (tilastointialueet)](https://geo.stat.fi/geoserver/tilastointialueet/wfs) | Statistics Finland | CC BY 4.0 | **open** | city_boundary | 2026-12-09 |
| `syke_noise_2022` | [Environmental noise maps 2022 (END)](https://www.syke.fi/en/environmental-data/downloadable-spatial-datasets) | Finnish Environment Institute (Syke) | CC BY 4.0 | **open** | ambient_noise | 2026-12-09 |
| `syke_protected_areas` | [Nature protected areas and Natura 2000 (INSPIRE PS)](https://paikkatiedot.ymparisto.fi/geoserver/inspire_ps/wfs) | Finnish Environment Institute (Syke) | CC BY 4.0 | **open** | protected_nature | 2026-12-09 |
| `syke_ykr` | [YKR urban structure (localities, urban zones)](https://www.syke.fi/en/environmental-data/downloadable-spatial-datasets) | Finnish Environment Institute (Syke) | CC BY 4.0 | **open** | urban_zones | — |
| `museovirasto_protected` | [Finnish Heritage Agency - protected sites incl. RKY (WFS)](https://geoserver.museovirasto.fi/geoserver/rajapinta_suojellut/wfs) | Finnish Heritage Agency (Museovirasto) | CC BY 4.0 | **open** | heritage | 2026-12-09 |
| `hel_3d_citygml` | [Helsinki 3D city information model (CityGML LoD2, WFS)](https://kartta.hel.fi/3d/citydb-wfs/wfs) | City of Helsinki | CC BY 4.0 | **open** | buildings_3d | 2026-12-09 |
| `hel_noise` | [Helsinki EU noise survey (road, rail, metro, tram)](https://kartta.hel.fi/ws/geoserver/avoindata/wfs) | City of Helsinki | CC BY 4.0 | **open** | ambient_noise | 2026-12-09 |
| `espoo_3d` | [Espoo 3D city model (CityGML)](https://hri.fi/data/en/dataset/espoon-3d-kaupunkimalli) | City of Espoo | CC BY 4.0 | **open** | buildings_3d | 2026-12-09 |
| `hel_servicemap` | [Helsinki Region service map API (schools, hospitals, care homes)](https://api.hel.fi/servicemap/v2/) | City of Helsinki | CC BY 4.0 | **open** | sensitive_receptors | — |
| `traficom_uas_zones` | [UAS geographical zones (machine-readable, ED-269)](https://traficom.fi/en/uas-geographical-zones/how-apply-uas-geographical-zones) | Finnish Transport and Communications Agency (Traficom) | Traficom open data terms (check on download) | **open** | airspace_zones | 2026-12-09 |
| `ais_obstacles` | [Air navigation obstacle data (CSV, Area 1 and aerodrome OLS)](https://www.ais.fi/obstacles-suomi-finland) | Traficom obstacle register, published by Fintraffic ANS (ais.fi) | AIS publication terms (check) | **open** | obstacles | 2026-12-09 |
| `ais_airspace` | [AIP Finland airspace (CTR/TIZ, P, R, D areas) - ENR 2.1 / 5.1](https://www.ais.fi/en/aeronautical-information-products) | Fintraffic ANS | AIS publication terms (check) | **open** | airspace_restrictions | — |
| `fmi_open_data` | [FMI open data (observations, climate normals, HARMONIE forecasts)](https://opendata.fmi.fi/wfs) | Finnish Meteorological Institute | CC BY 4.0 | **open** | weather_stations, wind_stats, icing_stats | 2026-12-09 |
| `fingrid_open_data` | [Fingrid open data (CO2 emission factor of electricity)](https://data.fingrid.fi/api) | Fingrid Oyj | CC BY 4.0 | **open** | grid_emission_factor | 2026-12-09 |
| `digitraffic_tms` | [Digitraffic road traffic measurement system (TMS/LAM)](https://tie.digitraffic.fi/api/tms/v1) | Fintraffic | CC BY 4.0 | **open** | traffic_stations, congestion | 2026-12-09 |
| `hsl_gtfs` | [HSL GTFS (Helsinki region public transport)](https://infopalvelut.storage.hsldev.com/gtfs/hsl.zip) | Helsinki Regional Transport Authority (HSL) | CC BY 4.0 | **open** | transit_stops | — |
| `finap_gtfs` | [National Access Point (FINAP) GTFS feeds for other cities (Waltti, Nysse, Föli ...)](https://finap.fi) | Fintraffic / Traficom NAP | per feed (mostly CC BY 4.0) | **open** | transit_stops | — |
| `dgl_ttm2023` | [Helsinki Region Travel Time Matrix 2023](https://zenodo.org/records/11220980) | Digital Geography Lab, University of Helsinki | CC BY 4.0 | **open** | ground_travel_times | 2026-12-09 |
| `osm` | [OpenStreetMap (Geofabrik Finland extract)](https://download.geofabrik.de/europe/finland-latest.osm.pbf) | OpenStreetMap contributors | ODbL 1.0 | **share_alike** | helipads, parking, substations, hospitals, schools, rail_stations | — |
| `eea_noise_end` | [EEA noise contours reported under the END (2022 round)](https://www.eea.europa.eu/data-and-maps/data/data-on-noise-exposure-2) | European Environment Agency | EEA standard re-use policy (attribution) | **open** | ambient_noise | 2026-12-09 |
| `copernicus_sentinel2` | [Copernicus Sentinel-2 imagery / Urban Atlas](https://dataspace.copernicus.eu) | European Union, Copernicus | Copernicus free, full and open data policy (attribution) | **open** | land_cover, imperviousness | — |
| `hel_buildings_wfs` | [Helsinki building footprints (WFS avoindata:Rakennukset_alue)](https://kartta.hel.fi/ws/geoserver/avoindata/wfs) | City of Helsinki, City Survey Services | CC BY 4.0 (verify exact layer terms) | **internal** | buildings_2d | — |
| `hel_planning` | [Helsinki WFS - zoning / local detailed plans](https://avoindata.suomi.fi/data/en_GB/apiset/helsingin-kaupungin-wfs-palvelu) | City of Helsinki | review pending | **internal** | zoning | — |
| `hsy_seutudata` | [HSY SeutuData (land cover, building register derivatives)](https://www.hsy.fi/en/environmental-information/geographic-information/seutudata/) | Helsinki Region Environmental Services HSY | per layer (review pending) | **internal** | land_cover, buildings_2d | — |
| `oulu_3d` | [Oulu 3D city model](https://api.ouka.fi/3d/index_en.html) | City of Oulu | review pending | **internal** | buildings_3d | — |
| `turku_city_model` | [Turku city model and map data](https://www.turku.fi/tietoa-turusta/kartat-ja-paikkatieto) | City of Turku | review pending | **internal** | buildings_3d | — |
| `digitransit` | [Digitransit routing API (journey planning, travel times)](https://digitransit.fi/en/) | Fintraffic / HSL / Waltti | API terms (key and terms review) | **internal** | ground_travel_times | — |
| `google_maps_3d` | [Google Maps Platform (Photorealistic 3D Tiles, satellite, Street View)](https://developers.google.com/maps/documentation/tile/policies) | Google | Google Maps Platform Terms of Service | **prohibited** |  | 2026-12-09 |


## Access notes and gaps (December 2026)

| Theme | What exists | Gap / action |
|---|---|---|
| Buildings and heights | MML Topographic Database buildings (floors) via OGC API Features (free API key). MML Buildings 3D covers only part of the country so far. Helsinki and Espoo publish CityGML 3D models (CC BY 4.0). | Other cities: heights from floors × 3.2 m, or from DSM − DEM (MML laser 0.5 p, open). Tampere, Turku and Oulu have their own 3D/BIM programmes: ask for open releases. |
| Terrain and surface | MML DEM 2 m (WCS), laser scanning 0.5 p (open), 5 p (licensed: internal only) | Build DSM mosaics with PDAL; tree canopy (CHM) should become an obstacle layer, because trees are the main hidden obstacles in Finnish cities. |
| Imagery | MML orthophotos (open). Copernicus Sentinel-2 / Urban Atlas. Drone imagery from cities on request. | **Google satellite/3D/Street View cannot be used for analysis or derived data (Google Maps Platform terms).** Use them only as a live basemap in a viewer, if at all. |
| Population and socio-economics | 1 km population grid and Paavo postal-code data (open). 250 m Grid Database (paid; results must not reveal single cells). | Use 250 m data internally. Publish only aggregated indicators, e.g. per site or per H3 res-8 cell. |
| Noise (ambient) | Syke END noise maps 2022 (national roads/rail/airports), Helsinki/Espoo city noise surveys, EEA END contours | Smaller cities have only END major roads: ambient defaults to 45 dB elsewhere. |
| Airspace | AIP Finland ENR 2.1 / 5.1 (CTR, P/R/D areas), Traficom UAS geographical zones (machine-readable), obstacle CSVs (ais.fi) | No machine-readable AIXM feed for CTR/P/R polygons is wired in yet. Digitise permanent areas once (they change rarely) and record the AIRAC date. |
| U-space | EU 2021/664 applies. Traficom designates U-space airspace. Per Traficom and the April 2026 EUROCONTROL Helsinki meeting, Finland had no designated U-space airspace or certified USSP/CISP. | Track Helsinki City Aviation and Fintraffic; add a `u_space` airspace kind when designated. |
| Traffic and congestion | Digitraffic TMS real-time and history (CC BY 4.0). Helsinki Region Travel Time Matrix 2023 (CC BY 4.0). HSL / FINAP GTFS. | Congestion history: schedule TMS snapshots at peak hours, or use the Väylävirasto history files. |
| Weather | FMI open data (hourly observations, HARMONIE forecasts) | The hourly query has no visibility; add the 10-min `vis` parameter or aerodrome METAR (IWXXM) for low-visibility probability. |
| Energy | Fingrid real-time CO2 factor (dataset 266, production). Grid capacity is not public. | Ask DSOs (Helen Sähköverkko, Caruna, Elenia, Tampereen Sähköverkko) about connection capacity: this is a paid-data opportunity. |
| Heritage and nature | Museovirasto RKY and protected sites (WFS), Syke protected areas / Natura 2000 (WFS) | Local detailed plans (asemakaava) from the national Ryhti system: add when the API is stable. |
| Land ownership | City-owned land layers on HRI for some cities. Cadastral open data (no owner names). | Owner type for private parcels needs the restricted cadastral register. |
