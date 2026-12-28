import numpy as np
import pytest

from piais.cloud import depth_to_cloud, read_ply, write_ply
from piais.materials import apply_materials

K = np.array([[100.0, 0, 2], [0, 200.0, 1], [0, 0, 1]])


def test_back_projection():
    depth = np.zeros((3, 5))
    depth[2, 4] = 10
    depth[0, 0] = np.nan
    image = np.full((3, 5, 3), 51, np.uint8)
    points, colors = depth_to_cloud(image, depth, K)
    np.testing.assert_allclose(points, [[0.2, 0.05, 10]])
    np.testing.assert_allclose(colors, [[0.2, 0.2, 0.2]])


def test_size_mismatch_is_an_error():
    with pytest.raises(ValueError, match="depth"):
        depth_to_cloud(np.zeros((3, 5, 3), np.uint8), np.ones((3, 4)), K)


def test_ply_round_trip_and_ascii(tmp_path):
    points = np.array([[0.5, -1, 2], [3, 4, 5]])
    colors = np.array([[0, 0.2, 1], [1, 0, 0]])
    write_ply(tmp_path / "b.ply", points, colors)
    (tmp_path / "a.ply").write_text(
        "ply\nformat ascii 1.0\ncomment x\nelement vertex 2\nproperty float x\nproperty float y\n"
        "property float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\n"
        "property uchar alpha\nend_header\n0.5 -1 2 0 51 255 0\n3 4 5 255 0 0 0\n"
    )
    for name in ("a.ply", "b.ply"):
        p, c = read_ply(tmp_path / name)
        np.testing.assert_allclose(p, points)
        np.testing.assert_allclose(c, colors)


def test_materials():
    image = np.full((1, 3, 3), 100, np.uint8)
    out = apply_materials(image, np.array([[0, 1, 2]]), {1: 3075, 2: 1025}, water=1025)
    assert out[0, :, 0].tolist() == [80, 105, 80]  # R = ((3 - 1) / (3 + 1))^2 = 0.25
