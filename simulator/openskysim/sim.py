"""The simulation loop: demand, dispatch, pads, flight dynamics, energy and safety checks."""
from __future__ import annotations

import enum
import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from .aircraft import AircraftType
from .controllers import GuidanceController, Observation
from .scenario import load_scenario
from .weather import Weather
from .world import World

TAXI_S = 25.0
MIDAIR_M = 12.0          # centre to centre
TERMINAL_M = 350.0       # reduced separation applies this close to a vertiport
TERMINAL_SEPARATION = (50.0, 15.0)
PAD_RADIUS_M = 10.0
CLIMB_M = 450.0          # climb straight up until clear of every roof this close
SOC_TARGET = 0.8


class Phase(enum.IntEnum):
    PARKED = 0
    TAXI_OUT = 1
    TAKEOFF = 2
    ENROUTE = 3
    HOLD = 4
    APPROACH = 5
    LANDING = 6
    TAXI_IN = 7
    CRASHED = 8


AIRBORNE = {Phase.TAKEOFF, Phase.ENROUTE, Phase.HOLD, Phase.APPROACH, Phase.LANDING}


@dataclass
class Aircraft:
    id: str
    type: AircraftType
    port: str                       # current vertiport, or destination once assigned
    stand: int
    pos: np.ndarray
    heading: float = 0.0
    vel: np.ndarray = field(default_factory=lambda: np.zeros(3))
    acc: np.ndarray = field(default_factory=lambda: np.zeros(3))
    phase: Phase = Phase.PARKED
    soc: float = 0.8
    power: float = 0.0
    wind: np.ndarray = field(default_factory=lambda: np.zeros(3))
    flight: "Flight | None" = None
    path: list = field(default_factory=list)
    leg: int = 0
    pad: "int | None" = None
    slot: "int | None" = None
    since: float = 0.0              # time the current phase began
    taxi: tuple = ()
    home_stand: int = 0             # stand to go back to if departure is cancelled
    controller: object = None

    @property
    def airborne(self):
        return self.phase in AIRBORNE


@dataclass
class Flight:
    id: int
    origin: str
    dest: str
    requested: float
    empty: bool = False             # repositioning, no passengers
    aircraft: "str | None" = None
    departed: "float | None" = None
    landed: "float | None" = None
    energy: float = 0.0             # kWh
    held: float = 0.0               # s
    distance: float = 0.0           # m flown
    touchdown_error: "float | None" = None


class Simulation:
    """A UAM traffic simulation.

    >>> sim = Simulation("helsinki_calm")
    >>> sim.run()
    >>> sim.metrics()["completed"]
    """

    def __init__(self, scenario="helsinki_calm", controller=None, seed=None):
        self.scenario = load_scenario(scenario)
        self.world = World.load(self.scenario["world"], self.scenario["vertiports"], self.scenario.get("zones", ()))
        self.controller = controller or GuidanceController()
        self.dt = float(self.scenario["dt"])
        self.duration = float(self.scenario["duration"])
        self.separation = (float(self.scenario["separation"]["horizontal"]),
                           float(self.scenario["separation"]["vertical"]))
        self.limits = self.scenario["limits"]
        ports = self.world.vertiports
        self.transition = {k: max(60.0, self.world.max_height_near(v.x, v.y, CLIMB_M) + 35.0) for k, v in ports.items()}
        self.routes = {(a, b): self.world.route((ports[a].x, ports[a].y), (ports[b].x, ports[b].y))
                       for a in ports for b in ports if a != b}
        self.hold_angles = {k: self._hold_angles(k) for k in ports}
        self.reset(seed)

    # ---- control surface ---------------------------------------------------

    def reset(self, seed=None):
        seed = self.scenario.get("seed", 0) if seed is None else seed
        demand, weather = np.random.SeedSequence(seed).spawn(2)
        self.rng = np.random.default_rng(demand)
        self.weather = Weather(self.scenario["weather"], np.random.default_rng(weather))
        self.t = 0.0
        self.steps = 0
        self.aircraft: dict[str, Aircraft] = {}
        self.flights: list[Flight] = []
        self.queue: deque[Flight] = deque()
        self.events: list[dict] = []
        self.mover = {k: None for k in self.world.vertiports}      # one take-off or landing at a time
        self.last_departure = {k: -1e9 for k in self.world.vertiports}
        self.ground_stop = False
        self.conflicts = 0
        self.crashes = 0
        self.min_separation = math.inf
        self._close: set = set()
        for port, count in self.scenario["fleet"].items():
            if count > self.world.vertiports[port].stands:
                raise ValueError(f"{port} has fewer stands than aircraft")
            for i in range(count):
                self.add_aircraft(port, i)
        self._next_demand = self._gap()
        return self

    def add_aircraft(self, port, stand, soc=0.8, type=None, controller=None):
        v = self.world.vertiports[port]
        x, y = v.stand(stand)
        id = f"SKY{len(self.aircraft) + 1:02d}"
        ac = Aircraft(id, type or AircraftType(), port, stand, np.array([x, y, 0.0]),
                      math.radians(v.heading + 90), soc=soc, controller=controller)
        self.aircraft[id] = ac
        return ac

    def request_flight(self, origin, dest, empty=False):
        if origin == dest or origin not in self.world.vertiports or dest not in self.world.vertiports:
            raise ValueError("origin and destination must be two different vertiports")
        f = Flight(len(self.flights) + 1, origin, dest, self.t, empty)
        self.flights.append(f)
        self.queue.append(f)
        return f

    def set_controller(self, aircraft_id, controller):
        """Fly one aircraft with its own controller. None returns it to the shared one."""
        self.aircraft[aircraft_id].controller = controller

    def run(self, until=None):
        until = self.duration if until is None else until
        while self.t < until - 1e-9:
            self.step()
        return self

    # ---- one step ----------------------------------------------------------

    def step(self, actions=None):
        """Advance by dt. `actions` maps aircraft ids to accelerations that replace their controller."""
        dt, first_event = self.dt, len(self.events)
        self.weather.update(self.t)
        self._check_weather()
        self._demand()
        self._dispatch()
        flying = [a for a in self.aircraft.values() if a.airborne]
        commands = []
        for ac in flying:  # decide from one common state, then move everyone
            if actions and ac.id in actions:
                cmd = actions[ac.id]
            else:
                cmd = (ac.controller or self.controller).act(self.observe(ac.id))
            cmd = np.asarray(cmd, float)
            if cmd.shape != (3,) or not np.isfinite(cmd).all():
                raise ValueError(f"controller for {ac.id} returned {cmd!r}, expected three finite numbers")
            commands.append(cmd)
        for ac, cmd in zip(flying, commands):
            self._fly(ac, cmd, dt)
        for ac in self.aircraft.values():
            if not ac.airborne:
                self._ground(ac, dt)
        self.steps += 1
        self.t = self.steps * dt
        for ac in flying:
            if ac.airborne:
                self._advance(ac)
        self._safety()
        return self.events[first_event:]

    def _event(self, kind, text, **extra):
        self.events.append({"t": round(self.t, 1), "kind": kind, "text": text, **extra})

    def _check_weather(self):
        w, lim = self.weather.now, self.limits
        reasons = [name for name, bad in (("wind", w["wind"] > lim["wind"]), ("gusts", w["gust"] > lim["gust"]),
                                          ("visibility", w["visibility"] < lim["visibility"])) if bad]
        if bool(reasons) != self.ground_stop:
            self.ground_stop = bool(reasons)
            self._event("weather", f"Departures stopped: {', '.join(reasons)} outside limits" if reasons
                        else "Weather back inside limits, departures resume")

    def _gap(self):
        rate = self.scenario["demand_per_hour"] / 3600.0
        return self.t + float(self.rng.exponential(1 / rate)) if rate > 0 else math.inf

    def _demand(self):
        while self.t >= self._next_demand:
            a, b = self.rng.choice(list(self.world.vertiports), 2, replace=False)
            self.request_flight(str(a), str(b))
            self._next_demand = self._gap()

    # ---- dispatch ----------------------------------------------------------

    def _bound_for(self, port):
        return [a for a in self.aircraft.values() if a.port == port and a.phase != Phase.CRASHED]

    def _free_stand(self, port):
        used = {a.stand for a in self._bound_for(port)}
        used |= {a.home_stand for a in self.aircraft.values() if a.phase == Phase.TAXI_OUT and a.flight.origin == port}
        return next((i for i in range(self.world.vertiports[port].stands) if i not in used), None)

    def _free_pad(self, port):
        used = {a.pad for a in self.aircraft.values() if a.port == port or (a.flight and a.flight.origin == port)}
        return next((i for i in range(self.world.vertiports[port].pads) if i not in used), None)

    def _ready(self, port):
        idle = [a for a in self._bound_for(port) if a.phase == Phase.PARKED and a.flight is None]
        return max(idle, key=lambda a: a.soc, default=None)

    def trip_soc(self, ac, origin, dest):
        """Planned state-of-charge use for a trip in the current weather."""
        path = self.routes[origin, dest]
        rho, energy = self.weather.air_density, 0.0
        wind = self.weather.mean_wind(self.scenario["layers"][0])[:2]
        for i, (a, b) in enumerate(zip(path[:-1], path[1:])):
            leg = b - a
            d = float(np.linalg.norm(leg))
            e = ac.type.trip_energy(d, float(wind @ leg) / d, rho)
            energy += e if i == 0 else e - ac.type.trip_energy(0.0, 0.0, rho)
        return energy / ac.type.usable_battery(self.weather.now["temp"])

    def _dispatch(self):
        if self.ground_stop or not self.queue:
            return
        waiting, self.queue = self.queue, deque()
        blocked = set()
        for f in waiting:
            # First come, first served at each vertiport, but a full destination does not
            # hold up passengers going elsewhere: that could lock two full vertiports together.
            if f.origin in blocked:
                self.queue.append(f)
            elif self._free_stand(f.dest) is None:
                self.queue.append(f)
            elif not self._start(f):
                blocked.add(f.origin)
                self.queue.append(f)
        if self.steps % int(20 / self.dt) == 0:
            self._reposition()

    def _start(self, f):
        if self.mover[f.origin] or self.t - self.last_departure[f.origin] < 40.0:
            return False
        if any(a.phase == Phase.HOLD and a.port == f.origin for a in self.aircraft.values()):
            return False  # arrivals first
        ac = self._ready(f.origin)
        pad, stand = self._free_pad(f.origin), self._free_stand(f.dest)
        if ac is None or pad is None or stand is None:
            return False
        if ac.soc - self.trip_soc(ac, f.origin, f.dest) < self.limits["reserve_soc"]:
            return False
        v = self.world.vertiports[f.origin]
        self.mover[f.origin] = ac.id
        ac.flight, f.aircraft = f, ac.id
        ac.home_stand = ac.stand
        ac.pad, ac.port, ac.stand = pad, f.dest, stand
        self._phase(ac, Phase.TAXI_OUT)
        ac.taxi = (ac.pos.copy(), np.array([*v.pad(pad), 0.0]))
        return True

    def _reposition(self):
        """Send an idle aircraft to a vertiport where passengers wait and none is coming."""
        for f in list(self.queue):
            if f.empty or self._bound_for(f.origin):
                continue
            if any(q.empty and q.dest == f.origin for q in self.queue):
                continue
            donors = [p for p in self.world.vertiports if p != f.origin and self._ready(p)]
            if donors:
                best = max(donors, key=lambda p: len(self._bound_for(p)))
                e = self.request_flight(best, f.origin, empty=True)
                self.queue.remove(e)
                self.queue.appendleft(e)
            return

    def _phase(self, ac, phase):
        ac.phase, ac.since = phase, self.t

    # ---- motion ------------------------------------------------------------

    def _roof(self, pos):
        return self.world.max_height_near(pos[0], pos[1], 40.0)

    def _fly(self, ac, cmd, dt):
        ty = ac.type
        roof = self._roof(ac.pos)
        ac.wind = self.weather.mean_wind(ac.pos[2], roof)
        air = ac.vel - ac.wind
        gust = self.weather.turbulence(ac.id, ac.pos[2], float(np.linalg.norm(air)), roof, dt)
        cmd = cmd.copy()
        size = math.hypot(cmd[0], cmd[1])
        if size > ty.accel_xy:
            cmd[:2] *= ty.accel_xy / size
        cmd[2] = min(max(cmd[2], -ty.accel_z), ty.accel_z)
        ac.acc += (cmd - ac.acc) * (1.0 - math.exp(-dt / ty.lag))
        vel = ac.vel + (ac.acc + ty.gust_response * gust) * dt
        air = vel[:2] - ac.wind[:2]
        speed = math.hypot(*air)
        if speed > ty.max_airspeed:
            vel[:2] = ac.wind[:2] + air * ty.max_airspeed / speed
        vel[2] = min(max(vel[2], -1.5 * ty.descent), 1.3 * ty.climb)
        step = (ac.vel + vel) / 2 * dt
        ac.pos = ac.pos + step
        ac.vel = vel
        if ac.phase == Phase.TAKEOFF and ac.pos[2] <= 0.0 and self.t - ac.since < 5.0:
            ac.pos[2], ac.vel[2] = 0.0, max(vel[2], 0.0)  # still standing on the pad
        if math.hypot(vel[0], vel[1]) > 4.0:
            ac.heading = math.atan2(vel[1], vel[0])
        ac.power = ty.power(math.hypot(vel[0] - ac.wind[0], vel[1] - ac.wind[1]), vel[2], self.weather.air_density)
        energy = ac.power * dt / 3600.0
        ac.soc = max(ac.soc - energy / ty.usable_battery(self.weather.now["temp"]), 0.0)
        if ac.flight:
            ac.flight.energy += energy
            ac.flight.distance += float(np.linalg.norm(step))
            if ac.phase == Phase.HOLD:
                ac.flight.held += dt
        if ac.soc <= 0.0:
            self._crash(ac, "ran out of battery")

    def _ground(self, ac, dt):
        ac.power = 0.0
        if ac.phase in (Phase.TAXI_OUT, Phase.TAXI_IN):
            a, b = ac.taxi
            s = min((self.t + dt - ac.since) / TAXI_S, 1.0)
            ac.pos = a + (b - a) * s
            if s >= 1.0:
                if ac.phase == Phase.TAXI_IN:
                    ac.pad = None
                    self._phase(ac, Phase.PARKED)
                elif self.ground_stop:
                    self._return_to_stand(ac)
                else:
                    self._take_off(ac)
        elif ac.phase == Phase.PARKED and ac.soc < SOC_TARGET:
            usable = ac.type.usable_battery(self.weather.now["temp"])
            ac.soc = min(ac.soc + ac.type.charge_kw * dt / 3600.0 / usable, SOC_TARGET)
            ac.power = -ac.type.charge_kw

    def _return_to_stand(self, ac):
        """Weather closed while taxiing: free the pad so arrivals can use it."""
        f = ac.flight
        self.mover[f.origin] = ac.flight = f.aircraft = None
        self.queue.appendleft(f)
        ac.port, ac.stand = f.origin, ac.home_stand
        ac.taxi = (ac.pos.copy(), np.array([*self.world.vertiports[f.origin].stand(ac.stand), 0.0]))
        self._phase(ac, Phase.TAXI_IN)

    def _take_off(self, ac):
        f = ac.flight
        f.departed = self.last_departure[f.origin] = self.t
        path = self.routes[f.origin, f.dest]
        track = math.degrees(math.atan2(*(path[-1] - path[0]))) % 360  # compass bearing
        layers = self.scenario["layers"]
        z = float(layers[int(track // (360 / len(layers))) % len(layers)])
        ac.path = [np.array([*p, z]) for p in path[1:]]
        ac.leg = 0
        self._phase(ac, Phase.TAKEOFF)
        names = self.world.vertiports
        what = "repositions empty" if f.empty else "departs"
        self._event("departure", f"{ac.id} {what} from {names[f.origin].name} to {names[f.dest].name}", id=ac.id)

    # ---- flight phases -----------------------------------------------------

    def _pad_xy(self, ac):
        return self.world.vertiports[ac.port].pad(ac.pad)

    def _hold_angles(self, port):
        """Four holding directions around a vertiport, as far as possible from its flight paths."""
        tracks = [math.atan2(*(path[1] - path[0])[::-1]) for (a, _), path in self.routes.items() if a == port]

        def apart(a, b):
            return abs((a - b + math.pi) % (2 * math.pi) - math.pi)
        options = sorted((2 * math.pi * i / 36 for i in range(36)),
                         key=lambda a: -min((apart(a, t) for t in tracks), default=0.0))
        chosen = []
        for a in options:
            if len(chosen) < 4 and all(apart(a, c) > math.radians(30) for c in chosen):
                chosen.append(a)
        return chosen

    def _hold_point(self, ac):
        v = self.world.vertiports[ac.port]
        a = self.hold_angles[ac.port][ac.slot % 4]
        return np.array([v.x + 260 * math.cos(a), v.y + 260 * math.sin(a), self.transition[ac.port] + 30.0 * (1 + ac.slot // 4)])

    def _target(self, ac):
        """(target, the point after it, whether to stop there)"""
        if ac.phase == Phase.TAKEOFF:
            v = self.world.vertiports[ac.flight.origin].pad(ac.pad)
            p = np.array([*v, self.transition[ac.flight.origin]])
            return p, ac.path[0], True
        if ac.phase == Phase.ENROUTE:
            p = ac.path[ac.leg]
            last = ac.leg == len(ac.path) - 1
            return p, p if last else ac.path[ac.leg + 1], last
        if ac.phase == Phase.HOLD:
            p = self._hold_point(ac)
            return p, p, True
        xy = self._pad_xy(ac)
        if ac.phase == Phase.APPROACH:
            # Glide down towards the top of the vertical landing column.
            dist = float(np.hypot(*(xy - ac.pos[:2])))
            z = self.transition[ac.port] + max(dist - 80.0, 0.0) * 0.2
            p = np.array([*xy, min(z, max(ac.pos[2], self.transition[ac.port]))])
            return p, np.array([*xy, 0.0]), True
        p = np.array([*xy, -0.5])
        return p, p, True

    def observe(self, aircraft_id):
        ac = self.aircraft[aircraft_id]
        if not ac.airborne:
            raise ValueError(f"{aircraft_id} is on the ground")
        target, after, stop = self._target(ac)
        others = [(o.id, o.pos.copy(), o.vel.copy()) for o in self.aircraft.values()
                  if o is not ac and o.airborne and np.hypot(*(o.pos - ac.pos)[:2]) < 3000.0]
        others.sort(key=lambda o: float(np.linalg.norm(o[1] - ac.pos)))
        descent = ac.type.descent
        if ac.phase == Phase.LANDING and ac.pos[2] < 15.0:
            descent = 1.0
        return Observation(
            t=self.t, dt=self.dt, id=ac.id, phase=ac.phase.name, position=ac.pos.copy(), velocity=ac.vel.copy(),
            target=target, next_target=after, stop_at_target=stop, climb_limit=ac.type.climb, descent_limit=descent,
            cruise_speed=ac.type.cruise, max_accel=np.array([ac.type.accel_xy, ac.type.accel_z]),
            wind=self.weather.mean_wind(ac.pos[2], self._roof(ac.pos)), soc=ac.soc,
            clearance=float(ac.pos[2] - self.world.height_at(ac.pos[0], ac.pos[1])),
            separation=self._required(ac.pos), neighbours=others)

    def _clear_to_land(self, ac):
        """Reserve the vertiport for this arrival if nothing else is using it."""
        if self.mover[ac.port]:
            return False
        first = min((a for a in self.aircraft.values() if a.port == ac.port and a.phase == Phase.HOLD),
                    key=lambda a: a.since, default=ac)
        if first is not ac:
            return False
        pad = self._free_pad(ac.port)
        if pad is None:
            return False
        self.mover[ac.port], ac.pad, ac.slot = ac.id, pad, None
        self._phase(ac, Phase.APPROACH)
        return True

    def _advance(self, ac):
        target, _, _ = self._target(ac)
        gap = float(np.hypot(*(target - ac.pos)[:2]))
        if ac.phase == Phase.TAKEOFF:
            if ac.pos[2] > target[2] - 3.0:
                self._phase(ac, Phase.ENROUTE)
        elif ac.phase == Phase.ENROUTE:
            origin = self.world.vertiports[ac.flight.origin]
            if ac.pad is not None and math.hypot(ac.pos[0] - origin.x, ac.pos[1] - origin.y) > 200.0:
                self.mover[ac.flight.origin] = ac.pad = None
            if ac.leg < len(ac.path) - 1:
                if gap < 70.0:
                    ac.leg += 1
            elif ac.pad is None and gap < 700.0 and not self._clear_to_land(ac):
                used = {a.slot for a in self.aircraft.values() if a.port == ac.port and a.slot is not None}
                free = [i for i in range(16) if i not in used]
                level = min(i // 4 for i in free)

                def away(i):
                    ac.slot = i
                    return float(np.hypot(*(self._hold_point(ac) - ac.pos)[:2]))
                ac.slot = min([i for i in free if i // 4 == level], key=away)
                self._phase(ac, Phase.HOLD)
                self._event("hold", f"{ac.id} holds near {self.world.vertiports[ac.port].name}", id=ac.id)
        elif ac.phase == Phase.HOLD:
            self._clear_to_land(ac)
        elif ac.phase == Phase.APPROACH:
            if gap < 2.5 and math.hypot(ac.vel[0], ac.vel[1]) < 2.0 and ac.pos[2] < self.transition[ac.port] + 5.0:
                self._phase(ac, Phase.LANDING)
        elif ac.phase == Phase.LANDING and ac.pos[2] <= 0.0:
            if gap > PAD_RADIUS_M:
                self._crash(ac, "landed off the pad")
            else:
                self._touch_down(ac, gap)

    def _touch_down(self, ac, error):
        f, v = ac.flight, self.world.vertiports[ac.port]
        f.landed, f.touchdown_error = self.t, error
        self.mover[ac.port] = ac.flight = None
        ac.pos[2] = 0.0
        ac.vel, ac.acc = np.zeros(3), np.zeros(3)
        self._phase(ac, Phase.TAXI_IN)
        ac.taxi = (ac.pos.copy(), np.array([*v.stand(ac.stand), 0.0]))
        self._event("landing", f"{ac.id} lands at {v.name}, {ac.soc:.0%} battery left", id=ac.id)

    # ---- safety ------------------------------------------------------------

    def _required(self, pos):
        for v in self.world.vertiports.values():
            if math.hypot(pos[0] - v.x, pos[1] - v.y) < TERMINAL_M:
                return TERMINAL_SEPARATION
        return self.separation

    def _crash(self, ac, why):
        if ac.phase == Phase.CRASHED:
            return
        self.crashes += 1
        for port, holder in self.mover.items():
            if holder == ac.id:
                self.mover[port] = None
        ac.vel, ac.acc, ac.power, ac.pad, ac.slot = np.zeros(3), np.zeros(3), 0.0, None, None
        ac.pos[2] = max(ac.pos[2], 0.0)
        self._phase(ac, Phase.CRASHED)
        self._event("crash", f"{ac.id} {why}", id=ac.id)

    def _safety(self):
        fleet = [a for a in self.aircraft.values() if a.airborne]
        for ac in fleet:
            if ac.phase == Phase.LANDING:
                continue
            roof = self.world.height_at(ac.pos[0], ac.pos[1])
            if 0.0 < roof and ac.pos[2] < roof:
                self._crash(ac, "hit a building")
            elif ac.pos[2] < 0.0:
                self._crash(ac, "hit the ground")
        close = set()
        for i, a in enumerate(fleet):
            for b in fleet[i + 1:]:
                d = b.pos - a.pos
                h, v = math.hypot(d[0], d[1]), abs(d[2])
                if h > self.separation[0]:
                    continue
                if math.hypot(h, v) < MIDAIR_M:
                    self._crash(a, f"collided with {b.id}")
                    self._crash(b, f"collided with {a.id}")
                    continue
                need = min(self._required(a.pos), self._required(b.pos))
                if v < need[1]:
                    self.min_separation = min(self.min_separation, h)
                if h < need[0] and v < need[1]:
                    close.add((a.id, b.id))
                    if (a.id, b.id) not in self._close:
                        self.conflicts += 1
                        self._event("conflict", f"{a.id} and {b.id} lose separation: {h:.0f} m apart, {v:.0f} m vertically",
                                    id=a.id, other=b.id)
        self._close = close

    # ---- results -----------------------------------------------------------

    def metrics(self):
        done = [f for f in self.flights if f.landed is not None]
        trips = [f for f in done if not f.empty]
        gone = [f for f in self.flights if f.departed is not None and not f.empty]

        def mean(values):
            values = list(values)
            return round(float(np.mean(values)), 2) if values else None
        return {
            "requested": sum(not f.empty for f in self.flights),
            "departed": len(gone),
            "completed": len(trips),
            "empty_flights": sum(f.empty for f in done),
            "airborne": sum(a.airborne for a in self.aircraft.values()),
            "waiting": sum(not f.empty for f in self.queue),
            "mean_departure_delay_s": mean(f.departed - f.requested for f in gone),
            "mean_flight_time_s": mean(f.landed - f.departed for f in done),
            "mean_hold_s": mean(f.held for f in done),
            "mean_energy_kwh": mean(f.energy for f in done),
            "kwh_per_km": round(float(sum(f.energy for f in done) / (sum(f.distance for f in done) / 1000)), 2) if done else None,
            "lowest_soc": round(float(min(a.soc for a in self.aircraft.values())), 3) if self.aircraft else None,
            "mean_touchdown_error_m": mean(f.touchdown_error for f in done),
            "separation_losses": self.conflicts,
            "min_separation_m": None if math.isinf(self.min_separation) else round(float(self.min_separation), 1),
            "crashes": self.crashes,
        }
