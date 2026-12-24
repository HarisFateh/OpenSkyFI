# OpenSkySim

An open-source urban air mobility traffic simulator. Think of SUMO, but for electric air taxis over a city. It starts with Helsinki.

![Electric air taxis over Helsinki](docs/overview.jpg)

## Start

```bash
cd simulator
pip install -e .
openskysim gui                    # live 3D view at http://127.0.0.1:8000
openskysim run helsinki_storm     # no graphics, prints the results
openskysim scenarios
```

Drag to move over the map, right-drag to turn and tilt, scroll to zoom. The keys W A S D move, Q E turn, R F tilt and + − zoom. Select an aircraft to follow it or sit in its cockpit.

In the live view you can also change the wind and visibility while aircraft are flying, and send flights. `openskysim site out/` writes a static website of recorded runs.

## What it simulates

| Part | Model |
| --- | --- |
| City | 6,927 real Helsinki buildings as obstacles and shelter from wind, with coastline, parks and streets. |
| Vertiports | Pads, parking stands, charging, one take-off or landing at a time, arrivals first. |
| Flights | Random passenger demand, empty repositioning, routes around quiet zones, height layers by direction, holding when a vertiport is busy. |
| Motion | 3D point mass with acceleration, climb and airspeed limits and a response lag. |
| Wind | Grows with height, gusts from Dryden-style filters, sheltered and rougher near rooftops. |
| Energy | Hover, wing-borne and climb power from airspeed and air density. Cold reduces usable battery. |
| Rules | Departures stop above wind, gust or visibility limits. A flight needs its trip energy plus a reserve. |
| Safety | Counts separation losses, collisions, building strikes and landings off the pad. |

The same scenario and seed always give the same run.

## Test your own controller

A controller turns one observation into one acceleration command. Dispatch, pads, weather and safety checks stay the same for everyone, so results are comparable.

```python
# my_controller.py
class MyController:
    def act(self, obs):
        # obs has position, velocity, target, wind, soc, clearance, neighbours, separation ...
        return 0.5 * (obs.target - obs.position) - 1.5 * obs.velocity   # m/s2: east, north, up
```

```bash
openskysim gui helsinki_windy --controller my_controller.py:MyController
openskysim run helsinki_windy --controller examples/sampling_mpc.py:SamplingMPC
```

To compare controllers on the same traffic and weather:

```bash
openskysim compare baseline no-avoidance examples/sampling_mpc.py:SamplingMPC
```

| Scenario | Controller | Runs | Flights landed | Aircraft lost | Separation losses | Minutes per flight | kWh per flight | Touchdown error (m) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| helsinki_windy | baseline | 4 | 71 | 0 | 0 | 2.73 | 11.14 | 0.37 |
| helsinki_windy | no-avoidance | 4 | 70 | 0 | 0 | 2.71 | 11.05 | 0.36 |
| helsinki_windy | SamplingMPC | 4 | 72 | 0 | 0 | 2.79 | 11.36 | 0.37 |
| helsinki_storm | baseline | 4 | 43 | 0 | 1 | 2.59 | 11.4 | 0.42 |
| helsinki_storm | no-avoidance | 4 | 43 | 0 | 1 | 2.58 | 11.39 | 0.41 |
| helsinki_storm | SamplingMPC | 4 | 46 | 0 | 1 | 2.65 | 11.52 | 0.32 |
| helsinki_dense | baseline | 4 | 145 | 0 | 20 | 2.97 | 16.5 | 0.25 |
| helsinki_dense | no-avoidance | 4 | 141 | 8 | 32 | 3.03 | 16.85 | 0.25 |
| helsinki_dense | SamplingMPC | 4 | 144 | 0 | 18 | 3.05 | 17.15 | 0.25 |

These are totals over 4 runs of 20 minutes per scenario. The dense scenario has five times the demand on one height layer.

To fly one aircraft differently: `sim.set_controller("SKY01", MyController())`.

For reinforcement learning, `FlightEnv` follows the Gymnasium interface. The agent flies one aircraft from lift-off to touchdown among normal traffic. Install it with `pip install -e '.[rl]'`.

```python
from openskysim.env import FlightEnv
env = FlightEnv("helsinki_windy")
obs, info = env.reset(seed=1)
obs, reward, terminated, truncated, info = env.step(env.action_space.sample())
```

## Scenarios

Scenarios are JSON files in `openskysim/data/scenarios`: vertiports, fleet, demand, height layers, separation, limits and weather over time. A file can start from another one with `"extends"`. Pass your own with `openskysim gui my_scenario.json`.

## What is real and what is assumed

- **Buildings.** Outlines come from the city's building register. 6,041 heights are estimated from the floor count, 52 are measured roofs from the city's 2019 Kalasatama model and 13 are OpenStreetMap height tags. The other 821 have no height data, so houses are set to 12 m and sheds to 4 m. *Colour buildings by height source* in the map layers shows which is which.
- **Other obstacles.** Chimneys, masts, spires, cranes and trees are missing.
- **Ground.** It is flat. Measured roofs keep their height above sea level, so they include the height of the ground beneath them.
- **Map.** It covers 6.2 × 7.2 km around the Railway Square, from Suomenlinna to north Pasila. The area outside is blank.
- **Vertiports and the quiet zone** are examples, not proposed or approved sites. Real Helsinki airspace rules are not modelled.
- **Aircraft.** A generic four-passenger type. Mass, rotor area, wing span and battery size follow [arXiv:2604.06093](https://arxiv.org/abs/2604.06093). Drag, efficiency and motion limits are round assumptions.
- **Hover in wind.** Hovering aircraft are assumed to face the wind, which lowers hover power. That is why a windy day can use less energy per kilometre.
- **Weather.** The calm day uses Kaisaniemi's long-term average wind from [Windfinder](https://www.windfinder.com/windstatistics/helsinki), 8 knots from the south-west. Other values, and the operating limits, are assumptions.
- The built-in controller is a baseline. It still loses separation in very dense traffic.

This is research software. It is not for navigation or operational approval.

## Rebuild the city

```bash
pip install osmium shapely
python tools/build_helsinki_world.py --roofs ../docs/data/kalasatama_roofs_preview_3d.geojson \
  --osm Helsinki.osm.pbf --out openskysim/data/helsinki_world.json
```

The script downloads from the city's map server, [kartta.hel.fi](https://kartta.hel.fi). `--osm` is optional and only adds tagged heights. The committed file uses `Helsinki.osm.pbf` from the [pyrosm](https://pypi.org/project/pyrosm/) 0.7.0 source package. Change `AREA` in the script to cover more of the city.

## Licences

Code: MIT, as in the repository. `openskysim/data/helsinki_world.json` contains City of Helsinki data (CC BY 4.0) and 13 building heights © OpenStreetMap contributors under the [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The viewer includes three.js (MIT).
