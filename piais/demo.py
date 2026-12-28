"""A small synthetic RGB-D scene with known geometry, computed by ray casting."""

import cv2
import numpy as np

WIDTH, HEIGHT = 968, 726
K = np.array([[1296.0, 0, 484], [0, 1296.0, 363], [0, 0, 1]])
MAX_DEPTH = 9.5  # metres; no depth beyond this

# Camera axes: x right, y down, z forward. The camera is 1.2 m above the seabed, pitched 12
# degrees down, so "down" has a forward component.
DOWN = np.array([0, np.cos(np.radians(12)), np.sin(np.radians(12))])
SEABED = 1.2
SPHERES = {"left": ((-0.9, 0.3, 4.0), 0.3), "right": ((0.7, 0.2, 5.5), 0.35)}  # centre, radius
POST = ((0.25, 7.5), 0.15)  # (x, z) of a post parallel to the y axis, and its radius
COLORS = np.array([(0, 0, 0), (170, 150, 110), (190, 90, 60), (90, 140, 170), (120, 130, 90)])


def _near_root(a, b, c):
    """Smallest solution of a t^2 - 2 b t + c = 0, or infinity."""
    disc = b**2 - a * c
    return np.where(disc >= 0, (b - np.sqrt(np.maximum(disc, 0))) / a, np.inf)


def make_scene():
    """Return the RGB image, depth in metres (0 = none) and object labels (0 = none).

    Labels: 1 seabed, 2 left sphere, 3 right sphere, 4 post.
    """
    v, u = np.mgrid[0:HEIGHT, 0:WIDTH]
    # With z = 1 rays, the distance along the ray is the depth.
    rays = np.stack([(u - K[0, 2]) / K[0, 0], (v - K[1, 2]) / K[1, 1], np.ones(u.shape)], axis=-1)
    slope = rays @ DOWN
    depths = [np.full(u.shape, MAX_DEPTH), np.where(slope > 0, SEABED / np.maximum(slope, 1e-9), np.inf)]
    for center, radius in SPHERES.values():
        center = np.array(center)
        depths.append(_near_root((rays**2).sum(-1), rays @ center, center @ center - radius**2))
    axis, radius = np.array(POST[0]), POST[1]
    flat = rays[..., [0, 2]]
    depths.append(_near_root((flat**2).sum(-1), flat @ axis, axis @ axis - radius**2))
    labels = np.argmin(depths, axis=0)
    depth = np.where(labels > 0, np.min(depths, axis=0), 0)

    points = rays * depth[..., None]
    normals = np.zeros_like(points)
    normals[labels == 1] = -DOWN
    for i, (center, radius) in enumerate(SPHERES.values(), start=2):
        normals[labels == i] = (points[labels == i] - center) / radius
    normals[labels == 4] = (points[labels == 4] - [axis[0], 0, axis[1]]) * [1, 0, 1] / POST[1]
    facing = -(rays * normals).sum(-1) / np.linalg.norm(rays, axis=-1)
    image = COLORS[labels] * (0.3 + 0.7 * np.clip(facing, 0, 1))[..., None]
    return image.astype(np.uint8), depth, labels


def write_scene(folder):
    """Write rgb.png, depth.png (16 bit, millimetres), labels.png and K.txt."""
    folder.mkdir(parents=True, exist_ok=True)
    image, depth, labels = make_scene()
    cv2.imwrite(str(folder / "rgb.png"), image[..., ::-1])
    cv2.imwrite(str(folder / "depth.png"), np.round(depth * 1000).astype(np.uint16))
    cv2.imwrite(str(folder / "labels.png"), labels.astype(np.uint8))
    np.savetxt(folder / "K.txt", K, fmt="%.6f")
