"""Measurement quantities, canonical units and conversions for the hardware interface."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Quantity:
    canonical: str
    units: dict  # unit -> (scale, offset): canonical = value * scale + offset
    kinds: tuple  # permitted measurement kinds
    low: float
    high: float


def _linear(**factors):
    return {unit: (scale, 0.0) for unit, scale in factors.items()}


QUANTITIES = {
    "water_volume": Quantity("L", _linear(L=1, mL=1e-3, kL=1000, m3=1000, gal=3.785411784), ("counter", "interval"), 0, 1e12),
    "water_flow": Quantity("L/min", _linear(**{"L/min": 1, "L/s": 60, "L/h": 1 / 60, "m3/h": 1000 / 60}), ("instant",), 0, 1e7),
    "tank_level_pct": Quantity("%", _linear(**{"%": 1}), ("instant",), 0, 100),
    "tank_level": Quantity("m", _linear(m=1, cm=1e-2, mm=1e-3), ("instant",), 0, 1000),
    "electricity_energy": Quantity("kWh", _linear(Wh=1e-3, kWh=1, MWh=1000), ("counter", "interval"), 0, 1e12),
    "electricity_power": Quantity("kW", _linear(W=1e-3, kW=1, MW=1000), ("instant",), 0, 1e7),
    "voltage": Quantity("V", _linear(V=1, kV=1000), ("instant",), 0, 1e6),
    "current": Quantity("A", _linear(A=1, mA=1e-3, kA=1000), ("instant",), 0, 1e6),
    "power_factor": Quantity("ratio", _linear(ratio=1), ("instant",), -1, 1),
    "equipment_state": Quantity("state", _linear(state=1), ("state",), 0, 1),
    "runtime": Quantity("s", _linear(s=1, min=60, h=3600), ("counter", "interval"), 0, 1e12),
    "temperature": Quantity("degC", {"degC": (1.0, 0.0), "degF": (5 / 9, -160 / 9), "K": (1.0, -273.15)}, ("instant",), -100, 1500),
    "humidity": Quantity("%RH", _linear(**{"%RH": 1}), ("instant",), 0, 100),
    "waste_weight": Quantity("kg", _linear(g=1e-3, kg=1, t=1000), ("counter", "interval", "instant"), 0, 1e9),
    "occupancy": Quantity("count", _linear(count=1), ("instant", "counter", "interval"), 0, 1e7),
    "solar_energy": Quantity("kWh", _linear(Wh=1e-3, kWh=1, MWh=1000), ("counter", "interval"), 0, 1e12),
    "solar_power": Quantity("kW", _linear(W=1e-3, kW=1, MW=1000), ("instant",), 0, 1e7),
}
KINDS = ("counter", "interval", "instant", "state")


def normalize(quantity, unit, value, custom_unit=None):
    """Return the canonical value, or raise ValueError for an unsupported unit."""
    if quantity == "custom":
        if unit != custom_unit:
            raise ValueError("Unit does not match the declared custom unit.")
        return float(value)
    spec = QUANTITIES[quantity]
    if unit not in spec.units:
        raise ValueError("Unsupported unit for " + quantity + ".")
    scale, offset = spec.units[unit]
    return float(value) * scale + offset


def canonical_unit(quantity, custom_unit=None):
    return custom_unit if quantity == "custom" else QUANTITIES[quantity].canonical
