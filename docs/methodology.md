# Methodology

The OpenSkyFI Vertiport Atlas is a **screening model**. It finds out where vertiports for urban air mobility
(UAM) are physically, regulatorily, environmentally, socially and commercially plausible, and how much
evidence supports each conclusion. It is meant to shortlist sites for detailed studies. It does not replace
those studies.

```
raw open data ──► standard layers ──► candidate sites ──► indicators (32) ──► gates ──► MCDA + Monte Carlo
 (fetchers)        (normalise)         (rooftop/ground)     7 pillars          hard/cond.   scores, classes
                                                                                            readiness, network
```

## 1. Study areas and units

* Nine urban regions (`configs/cities.yaml`): Helsinki, Espoo, Vantaa, Tampere, Turku, Oulu, Jyväskylä,
  Kuopio, Lahti. Metric work is done in EPSG:3067 (ETRS-TM35FIN).
* **Sites** are the decision unit: building rooftops with roof area ≥ 400 m² and ground areas (parking,
  brownfield, industrial yards, waterfront, existing heliports).
* **H3 hexagons** (resolution 9, ~0.1 km²) summarise results for maps and the published dataset.

## 2. Use-case profiles and aircraft classes

| profile | aircraft class (D-value) | emphasis |
|---|---|---|
| `passenger_air_taxi` | vectored thrust, 4 pax (D = 15 m) | demand, noise, time savings |
| `airport_shuttle` | vectored thrust, 4 pax | time savings to EFHK/EFTP/…, intermodality |
| `medical_logistics` | multicopter, 2 seats (D = 11.5 m) | hospital proximity, weather availability |
| `cargo_drone_hub` | unmanned multicopter (D = 4 m) | ground risk, residential overflight, UAS zones |

Aircraft parameters (`configs/aircraft.yaml`) are generic placeholders. Noise source levels are
calibrated to published NASA flight-test values for a vectored-thrust eVTOL: about 45 dBA at 500 m in
cruise and about 65 dBA at 100 m from the take-off path. Swap in manufacturer data when it is available.

## 3. Geometric fit (EASA PTS-VPT-DSN, simplified)

For aircraft dimension D:

* FATO = 1.5 D; safety area = max(0.25 D, 3 m) beyond the FATO → required clear diameter
  `d_req = 1.5 D + 2 max(0.25 D, 3)` (30 m for D = 15 m).
* Usable diameter = diameter of the **maximum inscribed circle** of the footprint.
* Capacity = ⌊0.7 · area / (pad area + 2 stands)⌋, with stand diameter 1.2 D plus a 50 % taxi/walkway margin.
  ≥ 2 pads → *vertiport*, 1 → *vertistop*. Noise, capex and power use the **design pads**
  `min(capacity, max_design_pads)` of the aircraft class (4 passenger, 3 medical, 6 cargo), because a
  large roof does not mean a large facility will be built.

## 4. Obstacle environment (approach / take-off climb surfaces)

For 24 bearings (15° steps), a trapezoid starts at the safety-area edge with width `d_req`. It diverges
15 % per side, runs for 1,200 m and rises at 12.5 %. Obstacles are building outlines sampled every 4 m
(roof height above ground) and registered obstacles. Two variants are evaluated in one pass:

* **vertical** (default): the surface starts `h_v` = 30 m above the pad. This reflects the EASA
  obstacle-free-volume idea of a vertical segment before transition.
* **standard**: the surface starts at pad level (heliport-like, conservative).

A bearing is *clear* if no obstacle point inside the trapezoid rises above the surface. A site **passes**
when two clear bearings are ≥ 150° apart. Inner check: nothing may be higher than the pad within the
FATO + safety area. The indicator `ofv_score` is the mean clear fraction of the two modes.

*Known limitations:* flat terrain within each surface, and no trees unless a canopy-height obstacle layer
is supplied (strongly recommended in Finland). Rotor-wake interaction with nearby façades is not modelled.

## 5. Noise

The source is an omnidirectional point source with phase-dependent sound power `LwA`. The trajectory has a
vertical segment, then an accelerating transition (45 s), then cruise, sampled every 1 s.

`Lp = LwA − 20 log10 r − 11 − a·r/1000`   (a = 3 dB/km; receiver height 4 m)

Per event: SEL `LAE = 10 log10 Σ 10^(Lp/10) Δt` and `LAmax`. Daily exposure follows the Finnish END
periods (day 07–19, evening 19–22 +5 dB, night 22–07 +10 dB):

`Lden = 10 log10 ( Σ_events 10^((LAE + P)/10) / 86400 )`

Movements = 24 per design pad per day (80 % day, 17 % evening, 3 % night), split between the two chosen
corridors. Indicators: persons above Lden 45/55 dB, persons with ≥ 10 events/day above 60 dB LAmax (N60),
and **highly annoyed** persons. For the last one, the WHO (2018) aircraft exposure-response curve
`%HA = −50.9693 + 1.0168 L + 0.0072 L²` is applied to Lden + 5 dB (UAM novelty penalty) where Lden ≥ 40 dB.
Ambient Lden from END noise maps is sampled at the receivers. A loud background masks UAM noise, which
counts as a benefit in the score.

This is an indicator model. Certified contours require ECAC Doc 29 / AEDT-class tools with certified
noise-power-distance data.

## 6. Spatial context

* **Airspace**: severity 1.0 for prohibited areas (P, a hard gate), 0.8 restricted (R), 0.6 danger (D),
  0.5 CTR, 0.3 TIZ. UAS geographical zones apply only to the unmanned profile.
* **Heritage** (Museovirasto RKY) and **nature** (Natura 2000, reserves): distance indicators. A site inside
  protected nature is excluded. Within 100 m of RKY, the site is conditional.
* **Intermodality**: decay score to the nearest rail/metro (weight 1.0), tram (0.75), ferry (0.6) and bus (0.5)
  stop, from full at 300 m to zero at 1,500 m.
* **Power**: distance to the nearest substation, plus 0.6 MW charging demand per pad.
* **Sensitive receivers**: schools, kindergartens, care homes and hospitals within 600 m.
* **Public service value**: hospital on site or nearby (full within 800 m, zero at 3 km).

## 7. Nordic weather

Per FMI station, hourly observations give P(mean wind > 12 m/s), P(gust > 17 m/s), P(icing: −12…+2 °C at
RH ≥ 90 %) and P(visibility < 1,500 m). Rooftop exposure scales the mean wind with `(z/10)^0.2` and
recomputes exceedance from a Rayleigh distribution. `weather_availability = Π (1 − p_i)`.
**Wind alignment** is the share of wind directions within ±30° of an operating corridor. Corridor choice
favours well-separated clear bearings aligned with the station wind rose.

## 8. Demand and customer impact

* Catchment: residents and jobs within 1 km (area-weighted from the statistical grid).
* Door-to-door times to key destinations (airport, CBD, hospitals):
  * car = 5 min + urban leg (first 8 km of road distance at 28 km/h ÷ congestion index) + remainder at 75 km/h,
    where road distance = 1.35 × straight-line distance;
  * air = access/egress (2 × 0.7 km at 15 km/h) + 10 min processing + vertical phases + cruise.
  * Where the Helsinki Region Travel Time Matrix is available, it replaces the car formula (`ground_time_fn`).
* Mode choice: binary logit on generalised cost (fare 15 € + 3 €/km, car 0.35 €/km, VoT 18 €/h) with an
  air constant of −1.5. Trips = 0.2 × (residents + 0.5 jobs) × share × 2.
* Unmanned cargo profile: daily movements = 0.004 drone-eligible parcels × (residents + 0.5 jobs) in the
  catchment, at 8 € per delivery (assumptions to calibrate with logistics operators).
* Outputs: time saving (min), indicative daily trips, revenue potential, fare for the reference trip,
  customer hours saved per day. **These are scenario indicators, not forecasts.** Calibrate the trip rate
  with the HSL travel survey / national travel survey before using them for business cases.

## 9. Emissions

`g_air/pkm = [E/η · EF_grid + E · EF_battery] / (seats · LF · d)` with E = hover power × vertical time
+ cruise power × d / v. The car baseline is 120 g/km × 1.35 detour ÷ 1.3 occupancy. Finland's
low-carbon grid (Fingrid real-time factor, dataset 266) typically makes eVTOL operating CO2 per pkm lower
than an ICE car, but not lower than public transport. As the car fleet electrifies, the car baseline must
fall. Vary `car_gco2_per_km` in the sensitivity runs.

## 10. Societal impacts

* **Ground risk**: population density under the first 2 km of the corridors (200 m wide) → persons/km²,
  binned into SORA-style density bands (<5, <50, <500, <5,000, <50,000, ≥50,000).
* **Residential overflight**: share of corridor area over cells denser than 500 persons/km².
* **Equity ratio**: income of people under the corridors ÷ income of the catchment (needs income data).
  Values < 1 mean that people who bear the burden are poorer than those who benefit.

## 11. Gates

| gate | type |
|---|---|
| footprint smaller than d_req | hard |
| obstacle above pad inside FATO/safety area | hard |
| no clear bearing | hard |
| prohibited area (P), or UAS-prohibited for unmanned | hard |
| inside Natura 2000 / reserve | hard |
| fewer than two paths ≥ 150° apart | conditional |
| R/D area or CTR | conditional (ATC/airspace coordination) |
| < 100 m from RKY heritage | conditional |
| weak/unknown roof structure | conditional (structural survey) |

Status: EXCLUDED (any hard gate), CONDITIONAL, or FEASIBLE.

## 12. Multi-criteria aggregation

* Each of the 32 indicators is normalised to 0–1 with **fixed reference ranges** (`criteria.yaml`), so
  scores can be compared across cities. Cost indicators are inverted.
* Missing indicators score a neutral 0.5 and reduce `data_completeness`.
* Pillar score = weighted mean of its indicators. Total = Σ pillar weight × pillar score × min(1,
  min pillar / veto floor) × 100. The **veto** stops one excellent pillar from hiding a failing one.
* Weights come per use-case profile. `mcda.ahp_weights` turns pairwise comparisons from expert workshops
  into weights and reports the consistency ratio (accept CR < 0.1).
* Cross-check: TOPSIS closeness on the same normalised matrix.

## 13. Robustness (Monte Carlo)

500 draws: pillar weights ~ Dirichlet(60 × w), and each indicator is perturbed with its relative σ.
Outputs are the P10/P50/P90 score and **P(top-10)**, the share of draws in which the site ranks in the city's top 10
eligible sites (SMAA rank acceptability). Sites with high P(top-10) are robust choices. Sites whose rank
depends on the weights need stakeholder deliberation.

## 14. Feasibility outputs

* **Class**: A ≥ 70, B ≥ 58, C ≥ 46, D otherwise; X = excluded.
* **Implementation feasibility** sub-scores: technical, regulatory (penalised 15 % per open condition),
  societal (environment + social), operational, commercial (60 % demand + 40 % cost).
* **Vertiport Readiness Level (VRL)**: 1 screened → 2 geometry + two paths → 3 no hard gate, ≤ 1
  condition, data ≥ 70 % → 4 + public land or existing aviation use and grid within 1 km. VRL ≥ 5 needs
  field work (structural survey, aeronautical study, noise measurement, stakeholder process).
* **Horizon**: near term (2027–2030) for FEASIBLE class A/B sites with VRL ≥ 3. Mid term (2031–2035) for
  ≤ 2 conditions and class A–C. Long term otherwise.

## 15. Network design

Out of up to 120 diversified candidates (best 3 per 2-km square), the model selects k sites that maximise
score-weighted destination trips plus λ Σ √(catchment_i · catchment_j) × time saving_ij over the selected
pairs. Constraints: Σx ≤ k and 1.5 km minimum spacing. The MILP is solved with HiGHS via PuLP, with a
greedy fallback.

## 16. Validation plan

See `validation.md`. The plan covers face validity against published Helsinki City Aviation work, noise
spot checks, sensitivity to every placeholder parameter, and expert elicitation for weights.

## References (selection)

* EASA (2022). *Prototype Technical Specifications for the Design of VFR Vertiports (PTS-VPT-DSN)*.
* EASA, Regulation (EU) 2024/1111 and ED Decisions 2025/010–012/R (IAM, RMT.0230).
* Regulation (EU) 2021/664 (U-space); Regulation (EU) 2019/947 (UAS operations, geographical zones).
* WHO (2018). *Environmental Noise Guidelines for the European Region*; Guski, Schreckenberg & Schuemer (2017).
* Pascioni et al. (2022). Acoustic flight test of the Joby Aviation eVTOL, AIAA/CEAS Aeroacoustics Conference.
* Fink, Willberg, Toivonen et al. (2024). Helsinki Region Travel Time Matrix 2023. *Scientific Data*.
* JARUS (2024). SORA 2.5 (ground-risk population-density bands).
* City of Helsinki City Aviation project reports (2023–2026).
