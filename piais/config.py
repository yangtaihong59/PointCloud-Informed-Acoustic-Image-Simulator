"""All simulation parameters, in one place."""

from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path

import numpy as np
import yaml


@dataclass
class Streaks:
    """Lines through the densest grid cells: one along bearing, one along range."""

    cells: int = 10  # number of densest grid cells that get streaks
    rate: float = 0.02  # points per cell and streak, relative to noise_rate * input points
    range_std: float = 2.0  # thickness of the bearing streak, in grid cells
    bearing_std: float = 1.0  # thickness of the range streak, in grid cells


@dataclass
class Glare:
    """Bright blobs (intensity 0.7 to 1) smeared along bearing around the densest cells."""

    cells: int = 20
    rate: float = 0.001
    range_std: float = 0.3
    bearing_std: float = 10.0


@dataclass
class Echo:
    """Copies of the densest cells, repeated at random bearing steps and pushed outwards."""

    enabled: float = 0.5  # drawn only when > 0.5; a number so that `vary` can switch it
    cells: int = 150
    rate: float = 0.01
    step: float = 0.09  # bearing distance between copies, radians
    max_steps: float = 15.0  # copies reach at most this many steps to either side
    range_std: float = 0.25
    bearing_std: float = 0.45
    range_shift: float = 5.0  # mean outward push is about 0.8 * range_shift grid cells


@dataclass
class SonarConfig:
    """Parameters of the point cloud to sonar step. Lengths are in metres."""

    # Field of view
    half_fov_deg: float = 20.468830853403723  # the image covers -half_fov_deg to +half_fov_deg
    range_min: float = 0.0
    range_max: float = 10.0

    # Grid used to find dense regions for streaks, glare and echo
    range_cells: int = 100
    bearing_cells: int = 100

    # Amount of signal and noise
    signal_rate: float = 0.5  # fraction of input points that are kept
    # Noise points relative to input points. Applied once to the background and twice to
    # streaks, glare and echo (point count, then subsampling), so those grow quadratically.
    noise_rate: float = 0.5
    background: float = 1.5  # uniform background points, relative to noise_rate * input points
    streaks: Streaks = field(default_factory=Streaks)
    glare: Glare = field(default_factory=Glare)
    echo: Echo = field(default_factory=Echo)

    # Position jitter that grows with distance:
    # standard deviation per axis = distance * spread * (1 - signal_rate)
    spread: float = 0.015
    spread_one_sided: bool = False  # True moves points only towards +x, +y, +z
    spread_in_clean: bool = False  # True also jitters the clean image

    # Drawing
    point_size: float = 1.0  # matplotlib marker area, points^2
    point_alpha: float = 0.1  # opacity of one point; overlapping points add up
    polar_height: int = 1500  # rows of the range-bearing image
    polar_aspect: float = 0.17862424621284784  # width / height of the range-bearing image
    fan_width: int = 1000  # columns of the fan image
    # Blank radius at the fan apex as a fraction of the fan radius. It is added on top of
    # the true range, so any value but 0 misplaces echoes in the fan.
    fan_apex_gap: float = 0.0

    def __post_init__(self):
        if not 0 < self.half_fov_deg < 90:
            raise ValueError("half_fov_deg must be between 0 and 90")
        if not 0 <= self.range_min < self.range_max:
            raise ValueError("need 0 <= range_min < range_max")
        if not 0 <= self.signal_rate <= 1 or self.noise_rate < 0:
            raise ValueError("need 0 <= signal_rate <= 1 and noise_rate >= 0")
        if not 0 <= self.fan_apex_gap < 1:
            raise ValueError("need 0 <= fan_apex_gap < 1")

    def to_dict(self):
        return asdict(self)


def _build(cls, data, where=""):
    known = {f.name: f for f in fields(cls)}
    unknown = set(data) - set(known)
    if unknown:
        raise ValueError(f"unknown parameter(s): {', '.join(where + k for k in sorted(unknown))}")
    values = {}
    for name, value in data.items():
        default = known[name].default_factory
        if is_dataclass(default):
            value = _build(default, value or {}, f"{where}{name}.")
        elif known[name].type is not bool:
            value = known[name].type(value)  # YAML reads "1e-3" as text and "1" as int
        values[name] = value
    return cls(**values)


def load_config(source=None):
    """Build a SonarConfig from a dict, a YAML/JSON file, a preset name, or None (defaults).

    Parameters that are left out keep their defaults; unknown names raise ValueError.
    """
    if source is None:
        return SonarConfig()
    if not isinstance(source, dict):
        path = Path(source)
        if path.suffix == "":
            path = Path(__file__).parent / "presets" / f"{source}.yaml"
        source = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return _build(SonarConfig, source)


# How far each parameter may drift from its base value in `vary`. The order fixes which
# random stream each parameter gets, so append new entries at the end.
DRIFT = {
    "spread": 0.015,
    "background": 1.2,
    "streaks.cells": 5, "streaks.rate": 0.02, "streaks.bearing_std": 0.3, "streaks.range_std": 0.4,
    "glare.cells": 10, "glare.rate": 0.001, "glare.bearing_std": 5, "glare.range_std": 0.1,
    "echo.cells": 50, "echo.enabled": 0.1, "echo.rate": 0.01, "echo.step": 0.03,
    "echo.max_steps": 10, "echo.bearing_std": 0.2, "echo.range_std": 0.1, "echo.range_shift": 3,
    "point_size": 0, "point_alpha": 0,
    "noise_rate": 0.25, "signal_rate": 0.25,
}  # fmt: skip


def vary(config, seed=42, drift=DRIFT, smoothness=20):
    """Yield one config per frame, with parameters that wander slowly around `config`.

    Each parameter follows its own random walk with step `drift / smoothness` and is
    clipped to base +/- drift. This gives a sequence smoothly changing image quality.
    """
    seeds = np.random.RandomState(seed).randint(0, 2**32 - 1, size=len(drift), dtype=np.int64)
    walkers = [np.random.RandomState(s) for s in seeds]
    offsets = np.zeros(len(drift))
    while True:
        frame = config.to_dict()
        for i, (name, limit) in enumerate(drift.items()):
            offsets[i] = np.clip(offsets[i] + walkers[i].normal(0, limit / smoothness), -limit, limit)
            group, _, key = name.rpartition(".")
            target = frame[group] if group else frame
            value = max(target[key] + offsets[i], 0)
            target[key] = int(value) if key == "cells" else min(value, 1) if key == "signal_rate" else value
        yield _build(SonarConfig, frame)
