"""Point cloud to forward-looking sonar image."""

from dataclasses import dataclass

import cv2
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from .config import SonarConfig


@dataclass
class SonarImage:
    """Images are uint8, H x W for grey input and H x W x 3 (RGB) for colour input."""

    polar: np.ndarray  # rows: range, farthest first; columns: bearing, left to right
    ranges: np.ndarray  # metres, centre of each polar row
    bearings: np.ndarray  # degrees, centre of each polar column, positive to the right
    fan: np.ndarray  # Cartesian view with the sonar at the bottom centre
    config: SonarConfig
    seed: int


def simulate(points, intensity, config=None, seed=0, clean=False):
    """Simulate one sonar image.

    points: N x 3, camera axes (x right, y down, z forward), metres.
    intensity: N or N x 3 (RGB), values in 0 to 1.
    clean: keep every point and add no noise, to get the matching clean image.
    """
    cfg = config or SonarConfig()
    points = np.asarray(points, dtype=float, order="C")
    intensity = np.clip(np.asarray(intensity, dtype=float), 0, 1)
    if points.ndim != 2 or points.shape[1] != 3 or len(points) == 0:
        raise ValueError("points must be a non-empty N x 3 array")
    if intensity.shape not in [(len(points),), (len(points), 3)]:
        raise ValueError("intensity must have shape N or N x 3")
    grey = intensity.ndim == 1
    colors = np.repeat(intensity[:, None], 3, axis=1) if grey else intensity

    rng = np.random.RandomState(seed)  # its random stream never changes between NumPy versions
    r, theta, colors = _sonar_points(points, colors, cfg, rng, clean)
    polar = _draw_polar(r, theta, colors, cfg)
    fan = _polar_to_fan(polar, cfg)

    rows, cols = polar.shape[:2]
    span = cfg.range_max - cfg.range_min
    ranges = cfg.range_max - (np.arange(rows) + 0.5) * span / rows
    bearings = ((np.arange(cols) + 0.5) / cols * 2 - 1) * cfg.half_fov_deg
    if grey:
        polar, fan = polar[..., 0], fan[..., 0]
    return SonarImage(polar, ranges, bearings, fan, cfg, seed)


def _to_polar(points):
    """Drop the height: a forward-looking sonar does not resolve elevation."""
    x, z = points[:, 0], points[:, 2]
    return np.sqrt(x**2 + z**2), np.arctan2(x, z)


def _sonar_points(points, colors, cfg, rng, clean):
    """Return range, bearing and colour of all points to draw: signal first, then noise."""
    signal_rate, noise_rate = (1.0, 0.0) if clean else (cfg.signal_rate, cfg.noise_rate)
    density = _density(*_to_polar(points), cfg)

    std = np.linalg.norm(points, axis=1) * cfg.spread * (1 - cfg.signal_rate)
    if clean and not cfg.spread_in_clean:
        std[:] = 0
    jitter = rng.normal(0, 1, points.shape) * std[:, None]
    r, theta = _to_polar(points + (np.abs(jitter) if cfg.spread_one_sided else jitter))

    n = int(noise_rate * len(points))
    noise = [_background(int(cfg.background * n), cfg, rng)]
    for make, part in [(_streaks, cfg.streaks), (_glare, cfg.glare), (_echo, cfg.echo)]:
        per_cell = int(part.rate * n)
        if per_cell > 0:
            extra = make(*_densest(density, part.cells, per_cell, cfg), part, cfg, rng)
            keep = _sample_by_range(extra[0], int(noise_rate * len(extra[0])), rng)
            noise.append([a[keep] for a in extra])

    keep = _sample_by_range(r, int(signal_rate * len(r)), rng)
    grey = np.concatenate([g for _, _, g in noise])
    return (
        np.concatenate([r[keep]] + [a for a, _, _ in noise]),
        np.concatenate([theta[keep]] + [a for _, a, _ in noise]),
        np.concatenate([colors[keep], np.repeat(grey[:, None], 3, axis=1)]),
    )


def _density(r, theta, cfg):
    """Point count per grid cell, scaled to 0..1 within each range row."""
    half = np.radians(cfg.half_fov_deg)
    hist, _, _ = np.histogram2d(
        r,
        theta,
        bins=[cfg.range_cells, cfg.bearing_cells],
        range=[[cfg.range_min, cfg.range_max], [-half, half]],
    )
    low, high = hist.min(axis=1, keepdims=True), hist.max(axis=1, keepdims=True)
    return (hist - low) / np.where(high > low, high - low, 1)


def _densest(density, count, repeat, cfg):
    """Centres (range, bearing) of the densest cells, each repeated `repeat` times."""
    count = min(count, density.size)
    flat = np.argpartition(density.ravel(), -count)[-count:]
    i, j = np.unravel_index(flat, density.shape)
    half = np.radians(cfg.half_fov_deg)
    r_edges = np.linspace(cfg.range_min, cfg.range_max, cfg.range_cells + 1)
    t_edges = np.linspace(-half, half, cfg.bearing_cells + 1)
    r = (r_edges[i] + r_edges[i + 1]) / 2
    theta = (t_edges[j] + t_edges[j + 1]) / 2
    return np.repeat(r, repeat), np.repeat(theta, repeat)


def _cell_size(cfg):
    return (
        (cfg.range_max - cfg.range_min) / cfg.range_cells,
        2 * np.radians(cfg.half_fov_deg) / cfg.bearing_cells,
    )


# Each noise function returns range, bearing and grey level of its points.


def _background(n, cfg, rng):
    half = np.radians(cfg.half_fov_deg)
    r = rng.uniform(cfg.range_min, cfg.range_max, n)
    theta = rng.uniform(-half, half, n)
    return r, theta, rng.uniform(0, 1, n)


def _streaks(r0, theta0, part, cfg, rng):
    dr, dt = _cell_size(cfg)
    half, n = np.radians(cfg.half_fov_deg), len(r0)
    along_bearing = rng.normal(r0, part.range_std * dr), rng.uniform(-half, half, n)
    theta = rng.normal(theta0, part.bearing_std * dt)
    along_range = rng.uniform(cfg.range_min, cfg.range_max, n), theta
    r, theta = np.hstack([along_bearing, along_range])
    return r, theta, rng.uniform(0, 1, 2 * n)


def _glare(r0, theta0, part, cfg, rng):
    dr, dt = _cell_size(cfg)
    r = rng.normal(r0, part.range_std * dr)
    theta = rng.normal(theta0, part.bearing_std * dt)
    return r, theta, rng.uniform(0.7, 1.0, len(r0))


def _echo(r0, theta0, part, cfg, rng):
    dr, dt = _cell_size(cfg)
    n = len(r0) if part.enabled > 0.5 else 0
    r0, theta0 = r0[:n], theta0[:n]
    r = r0 + rng.standard_normal(n) * part.range_std * dr
    r += np.abs(rng.standard_normal(n)) * part.range_shift * dr
    steps = rng.randint(0, int(part.max_steps) + 1, size=n)
    side = np.sign(rng.standard_normal(n))
    theta = theta0 + side * steps * part.step + rng.standard_normal(n) * part.bearing_std * dt
    return r, theta, rng.uniform(0, 1, n)


def _sample_by_range(r, count, rng):
    """Indices of `count` points, drawn without replacement with probability ~ range.

    Near surfaces are sampled more densely by the camera; this evens them out.
    """
    n = len(r)
    if count >= n:
        return np.arange(n)
    if count <= 0:
        return np.arange(0)
    weights = np.clip(r, 1e-10, None)
    weights = weights / weights.sum()
    if n <= 10000:
        return rng.choice(n, size=count, replace=False, p=weights)
    # rng.choice is slow for large n: draw with replacement, then top up the duplicates.
    cdf = np.cumsum(weights)
    picked = np.searchsorted(cdf, rng.uniform(0, cdf[-1], size=count), side="right")
    picked = np.unique(np.clip(picked, 0, n - 1))
    rest = np.setdiff1d(np.arange(n), picked)
    p = weights[rest] / weights[rest].sum()
    return np.concatenate([picked, rng.choice(rest, size=count - len(picked), replace=False, p=p)])


def _canvas(width, height):
    """A black matplotlib figure of the given pixel size (100 dpi), without global state."""
    # matplotlib truncates inches * dpi, so 0.57 in would become 56 pixels; round up if needed.
    inches = [n / 100 if int(n / 100 * 100) == n else np.nextafter(n / 100, n) for n in (width, height)]
    fig = Figure(figsize=inches, dpi=100, facecolor="black")
    FigureCanvasAgg(fig)
    return fig


def _pixels(fig):
    fig.canvas.draw()
    return np.asarray(fig.canvas.buffer_rgba())[..., :3].copy()


def _draw_polar(r, theta, colors, cfg):
    """Draw the points as small translucent dots; brightness builds up where they overlap."""
    height, width = cfg.polar_height, cfg.polar_height * cfg.polar_aspect
    cols = int(np.ceil(width))
    fig = _canvas(cols, height)
    ax = fig.add_axes([(1 - width / cols) / 2, 0, width / cols, 1])
    ax.axis("off")
    half = np.radians(cfg.half_fov_deg)
    ax.set_xlim(-half, half)
    ax.set_ylim(cfg.range_min, cfg.range_max)
    # Small clouds get matplotlib's marker outline, which makes each dot slightly larger.
    edge = "none" if len(r) > 50000 else None
    ax.scatter(theta, r, s=cfg.point_size, c=colors, alpha=cfg.point_alpha, edgecolors=edge)
    return _pixels(fig)


def _polar_to_fan(polar, cfg):
    """Warp the range-bearing image to a fan with the sonar at the bottom centre."""
    rows = polar.shape[0]
    half = np.radians(cfg.half_fov_deg)
    # Rows from the apex to range_max; the first `start` of them lie before range_min.
    shown = 1 - cfg.range_min / cfg.range_max
    height = int(np.ceil(rows / shown / (1 - cfg.fan_apex_gap)))
    start = height - rows
    width = 2 * int(np.ceil(height * np.sin(half)))

    # Widen the image until neighbouring columns stay under 2 pixels apart at the far edge.
    factor = max(3, int(np.ceil(height * 2 * half / polar.shape[1] / 1.9)))
    near_first = cv2.resize(polar[::-1], None, fx=factor, fy=1, interpolation=cv2.INTER_LINEAR)
    angle = np.linspace(-half, half, near_first.shape[1])[:, None]
    radius = (start + np.arange(rows))[None, :]
    y = (np.ceil(np.cos(angle) * radius) - 1).astype(int)
    x = (np.ceil(np.sin(angle) * radius + width / 2) - 1).astype(int)
    col, row = np.nonzero((y >= 0) & (y < height) & (x >= 0) & (x < width))
    y, x, values = y[col, row], x[col, row], near_first[row, col]

    # One spare row and column take the overflow of the neighbours that close the gaps.
    fan = np.zeros((height + 1, width + 1, 3), np.uint8)
    for dy, dx in [(0, 0), (0, 1), (1, 0)]:
        fan[y + dy, x + dx] = values
    fan = fan[:height, :width][::-1]

    out_height = cfg.fan_width * height / width
    fig = _canvas(cfg.fan_width, int(out_height))
    ax = fig.add_axes([0, 0, 1, out_height / int(out_height)])
    ax.axis("off")
    ax.imshow(fan, aspect="auto")
    return _pixels(fig)
