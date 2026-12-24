# OpenSkySim

An open-source urban air mobility traffic simulator. Think of SUMO, but for electric air taxis over a city. It starts with central Helsinki.

![Electric air taxis over central Helsinki](docs/overview.jpg)

## Start

```bash
cd simulator
pip install -e .
openskysim gui                    # live 3D view at http://127.0.0.1:8000
openskysim run helsinki_storm     # no graphics, prints the results
openskysim scenarios
```

In the live view you can change the wind and visibility while aircraft are flying, send flights and follow an aircraft. `openskysim site out/` writes a static website of recorded runs.

## What it simulates

| Part | Model |
| --- | --- |
| City | 496 real building outlines as obstacles and shelter from wind. |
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

- **Buildings.** 429 outlines come from a small OpenStreetMap extract of central Helsinki. 16 have a tagged height, 132 use their floor count and 281 have no height data, so they are set to 18 m. 67 more are measured roofs from the city's 2019 Kalasatama model. *Colour buildings by height source* in the map layers shows which is which.
- **Ground.** It is flat. Measured roofs keep their height above sea level, so they include the height of the ground beneath them.
- **Map.** The area outside the extract is blank. Pasila and West Harbour have no buildings yet, so flights there meet no obstacles.
- **Vertiports and the quiet zone** are examples, not proposed or approved sites. Real Helsinki airspace rules are not modelled.
- **Aircraft.** A generic four-passenger type. Mass, rotor area, wing span and battery size follow [arXiv:2604.06093](https://arxiv.org/abs/2604.06093). Drag, efficiency and motion limits are round assumptions.
- **Hover in wind.** Hovering aircraft are assumed to face the wind, which lowers hover power. That is why a windy day can use less energy per kilometre.
- **Weather.** The calm day uses Kaisaniemi's long-term average wind from [Windfinder](https://www.windfinder.com/windstatistics/helsinki), 8 knots from the south-west. Other values, and the operating limits, are assumptions.
- The built-in controller is a baseline. In very dense traffic it still loses separation and can collide.

This is research software. It is not for navigation or operational approval.

## Rebuild the city

```bash
pip install osmium shapely
python tools/build_helsinki_world.py --osm extract.osm.pbf \
  --roofs ../docs/data/kalasatama_roofs_preview_3d.geojson --out openskysim/data/helsinki_world.json
```

Any `.osm.pbf` extract works, so a larger area only needs a larger file. The committed one uses `Helsinki.osm.pbf` from the [pyrosm](https://pypi.org/project/pyrosm/) 0.7.0 source package.

## Licences

Code: MIT, as in the repository. `openskysim/data/helsinki_world.json` contains OpenStreetMap data, © OpenStreetMap contributors, under the [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), and City of Helsinki data under CC BY 4.0. The viewer includes three.js (MIT).
