"""Aircraft type: flight envelope, power and battery."""
from __future__ import annotations

import math
from dataclasses import dataclass

G = 9.81


@dataclass(frozen=True)
class AircraftType:
    """A generic winged eVTOL, roughly a pilot plus four seats.

    Mass, rotor area, wing span and battery size follow the tilt-rotor used in
    arXiv:2604.06093. Drag area, figure of merit and motion limits are round
    engineering assumptions, not manufacturer data.
    """
    name: str = "generic-evtol"
    mass: float = 2177.0            # kg
    disk_area: float = 39.7         # m2, all rotors
    figure_of_merit: float = 0.70
    efficiency: float = 0.85        # battery to shaft
    span: float = 10.66             # m
    oswald: float = 0.8
    drag_area: float = 0.42         # m2
    wing_speed: float = 38.0        # m/s airspeed at which the wing carries all the weight
    hotel: float = 2.0              # kW
    battery: float = 136.0          # kWh
    cruise: float = 45.0            # m/s airspeed
    max_airspeed: float = 60.0      # m/s
    climb: float = 5.0              # m/s
    descent: float = 4.0            # m/s
    accel_xy: float = 2.5           # m/s2
    accel_z: float = 2.0            # m/s2
    lag: float = 0.5                # s, response to an acceleration command
    gust_response: float = 0.25     # 1/s, how strongly gusts push the aircraft
    charge_kw: float = 300.0
    seats: int = 4

    def power(self, airspeed, climb_rate, rho):
        """Battery power in kW."""
        weight = self.mass * G
        wing = min(1.0, (airspeed / self.wing_speed) ** 2)
        thrust = weight * (1.0 - wing)
        shaft = 0.0
        if thrust > 1.0:
            vh2 = thrust / (2.0 * rho * self.disk_area)  # hover induced velocity squared
            vi = math.sqrt(math.sqrt(airspeed ** 4 / 4 + vh2 ** 2) - airspeed ** 2 / 2)
            shaft += thrust * vi / self.figure_of_merit
        if airspeed > 1.0:
            q = 0.5 * rho * airspeed ** 2
            induced = (weight * wing) ** 2 / (q * math.pi * self.span ** 2 * self.oswald)
            shaft += (q * self.drag_area + induced) * airspeed / 0.8  # propeller efficiency
        shaft += weight * climb_rate * (1.0 if climb_rate > 0 else 0.3)
        return max(shaft, 0.0) / self.efficiency / 1000.0 + self.hotel

    def usable_battery(self, temp_c):
        """Usable kWh. Assumes 100% at 20 C and above, falling to 75% at -20 C."""
        return self.battery * min(1.0, max(0.75, 1.0 - (20.0 - temp_c) * 0.25 / 40.0))

    def trip_energy(self, distance, wind_along, rho):
        """Planning estimate in kWh: 75 s of hover-like flight plus cruise."""
        ground = max(self.cruise + wind_along, 10.0)
        return (self.power(0.0, 1.0, rho) * 75.0 + self.power(self.cruise, 0.0, rho) * distance / ground) / 3600.0
