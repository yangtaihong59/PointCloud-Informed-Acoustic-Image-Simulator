"""Known targets must appear at the right range and bearing, within one pixel."""

from dataclasses import replace

import numpy as np
import pytest

from piais import SonarConfig, simulate
from piais.cloud import depth_to_cloud
from piais.demo import POST, SPHERES, make_scene
from piais.demo import K as DEMO_K


def target(r, bearing_deg, n=400):
    t = np.radians(bearing_deg)
    return np.tile([r * np.sin(t), 0.3, r * np.cos(t)], (n, 1))


def centroid(image):
    y, x = np.nonzero(image > image.max() / 2)
    return y.mean(), x.mean()


@pytest.mark.parametrize("range_min", [0, 2])
@pytest.mark.parametrize("r, bearing", [(2.2, 0), (2.5, -15), (6.0, 12), (9.5, -20), (9.5, 20)])
def test_point_target(r, bearing, range_min):
    cfg = SonarConfig(range_min=range_min)
    image = simulate(target(r, bearing), np.ones(400), cfg, clean=True)

    row, col = centroid(image.polar)
    assert abs(row - np.interp(-r, -image.ranges, np.arange(len(image.ranges)))) <= 1
    assert abs(col - np.interp(bearing, image.bearings, np.arange(len(image.bearings)))) <= 1

    height, width = image.fan.shape
    row, col = centroid(image.fan)
    scale = height / cfg.range_max  # pixels per metre; the sonar is at the bottom centre
    t = np.radians(bearing)
    assert abs((height - 0.5 - row) - r * np.cos(t) * scale) <= 1
    assert abs((col + 0.5 - width / 2) - r * np.sin(t) * scale) <= 1


def test_demo_objects():
    """Front edge and bearing extent of the demo objects, from depth image to sonar image."""
    image, depth, labels = make_scene()
    truth = {4: (np.hypot(*POST[0]), np.arctan2(*POST[0]), POST[1])}
    for i, ((x, _, z), radius) in enumerate(SPHERES.values(), start=2):
        truth[i] = (np.hypot(x, z), np.arctan2(x, z), radius)
    for label, (r, bearing, radius) in truth.items():
        points, colors = depth_to_cloud(image, np.where(labels == label, depth, 0), DEMO_K)
        out = simulate(points, colors[:, 0], replace(SonarConfig(), point_alpha=1.0), clean=True)
        rows, cols = np.nonzero(out.polar)
        dot = 1  # a dot is about 1.4 pixels wide, so it can touch one pixel more
        assert abs(rows.max() - np.interp(-(r - radius), -out.ranges, np.arange(1500))) <= 1 + dot
        middle = np.interp(np.degrees(bearing), out.bearings, np.arange(len(out.bearings)))
        assert abs((cols.min() + cols.max()) / 2 - middle) <= 1


def test_same_seed_same_image():
    rng = np.random.default_rng(0)
    points = rng.uniform([-1, -1, 2], [1, 1, 8], (20000, 3))
    a, b, c = (simulate(points, np.ones(20000), seed=s) for s in (3, 3, 4))
    np.testing.assert_array_equal(a.polar, b.polar)
    assert (a.polar != c.polar).any()


def test_spread_is_unbiased_unless_asked():
    from piais.sonar import _sonar_points

    points = np.tile([0.0, 0.0, 5.0], (20000, 1))
    colors = np.ones((20000, 3))
    for one_sided in (False, True):
        cfg = SonarConfig(signal_rate=0.999999, noise_rate=0, spread=1e4, spread_one_sided=one_sided)
        r, theta, _ = _sonar_points(points, colors, cfg, np.random.RandomState(0), False)
        assert (abs(theta.mean()) < 5e-4) != one_sided


def test_colour_input_and_empty_view():
    points = target(3, 0, 10)
    assert simulate(points, np.ones((10, 3)), clean=True).fan.shape[-1] == 3
    assert simulate(points + [0, 0, 50], np.ones(10), clean=True).polar.max() == 0
    with pytest.raises(ValueError):
        simulate(points, np.ones(9))


def test_wide_and_long_range_fan_has_no_holes():
    cfg = SonarConfig(half_fov_deg=60, range_max=40, polar_aspect=0.4, point_size=4, point_alpha=1)
    r, t = np.meshgrid(np.linspace(5, 40, 700), np.radians(np.linspace(-60, 60, 900)))
    points = np.column_stack([(r * np.sin(t)).ravel(), np.zeros(r.size), (r * np.cos(t)).ravel()])
    fan = simulate(points, np.ones(len(points)), cfg, clean=True).fan
    h, w = fan.shape
    y, x = np.mgrid[0:h, 0:w]
    radius = np.hypot(h - 0.5 - y, x + 0.5 - w / 2) / h * 40
    angle = np.degrees(np.arctan2(x + 0.5 - w / 2, h - 0.5 - y))
    inside = (radius > 6) & (radius < 39) & (abs(angle) < 58)
    assert (fan[inside] > 0).all()
