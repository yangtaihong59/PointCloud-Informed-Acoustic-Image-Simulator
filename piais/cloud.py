"""RGB-D images to point clouds, and a small PLY reader and writer."""

import cv2
import numpy as np

_PLY_TYPES = {
    "char": "i1", "uchar": "u1", "short": "i2", "ushort": "u2", "int": "i4", "uint": "u4",
    "float": "f4", "double": "f8", "int8": "i1", "uint8": "u1", "int16": "i2", "uint16": "u2",
    "int32": "i4", "uint32": "u4", "float32": "f4", "float64": "f8",
}  # fmt: skip


def read_image(path):
    """Read an image as uint8 RGB."""
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"cannot read image {path}")
    return image[..., ::-1]


def read_depth(path, scale=1.0):
    """Read a one-channel depth image (or .npy) and divide it by `scale` to get metres."""
    if str(path).endswith(".npy"):
        depth = np.load(path)
    else:
        depth = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if depth is None or depth.squeeze().ndim != 2:
        raise ValueError(f"cannot read {path} as a one-channel depth image")
    return depth.squeeze().astype(np.float64) / scale


def read_intrinsics(path):
    """Read a 3 x 3 camera matrix from a text file with nine numbers."""
    values = np.loadtxt(path).ravel()
    if values.size != 9:
        raise ValueError(f"{path} must contain nine numbers (a 3 x 3 camera matrix)")
    return values.reshape(3, 3)


def depth_to_cloud(image, depth, K):
    """Back-project every pixel with a valid depth through a pinhole camera.

    Returns N x 3 points in camera axes (x right, y down, z forward) and N x 3 colours, 0 to 1.
    """
    if image.shape[:2] != depth.shape:
        raise ValueError(f"image is {image.shape[:2]} but depth is {depth.shape} (rows, columns)")
    v, u = np.nonzero(np.isfinite(depth) & (depth > 0))
    if len(v) == 0:
        raise ValueError("depth has no valid (positive) pixels")
    z = depth[v, u]
    points = np.column_stack([(u - K[0, 2]) * z / K[0, 0], (v - K[1, 2]) * z / K[1, 1], z])
    return points, image[v, u] / 255.0


def write_ply(path, points, colors):
    """Write points and colours (N x 3, 0 to 1) as a binary PLY file."""
    names = ["x", "y", "z", "red", "green", "blue"]
    data = np.empty(len(points), dtype=[(n, "<f4" if n in "xyz" else "u1") for n in names])
    rgb = np.round(np.clip(colors, 0, 1) * 255)
    for name, column in zip(names, np.hstack([points, rgb]).T):
        data[name] = column
    header = ["ply", "format binary_little_endian 1.0", f"element vertex {len(points)}"]
    header += [f"property {'float' if n in 'xyz' else 'uchar'} {n}" for n in names]
    with open(path, "wb") as f:
        f.write("\n".join([*header, "end_header\n"]).encode())
        f.write(data.tobytes())


def read_ply(path):
    """Read points and colours (0 to 1) from an ASCII or binary PLY file."""
    with open(path, "rb") as f:
        if f.readline().strip() != b"ply":
            raise ValueError(f"{path} is not a PLY file")
        kind, count, element, props = None, 0, None, []
        while (words := f.readline().decode("ascii").split()) != ["end_header"]:
            if not words:
                raise ValueError(f"{path} has a broken PLY header")
            if words[0] == "format":
                kind = words[1]
            elif words[0] == "element":
                if element is None and words[1] != "vertex":
                    raise ValueError(f"{path}: the first PLY element must be 'vertex'")
                element = words[1]
                count = int(words[2]) if element == "vertex" else count
            elif words[0] == "property" and element == "vertex":
                props.append((words[-1], _PLY_TYPES[words[1]]))
        missing = {"x", "y", "z", "red", "green", "blue"} - {name for name, _ in props}
        if missing:
            raise ValueError(f"{path} lacks vertex properties: {', '.join(sorted(missing))}")
        if kind == "ascii":
            table = np.loadtxt(f, max_rows=count, ndmin=2)
            data = {name: table[:, i] for i, (name, _) in enumerate(props)}
        else:
            order = "<" if kind == "binary_little_endian" else ">"
            data = np.fromfile(f, dtype=[(n, order + t) for n, t in props], count=count)
    points = np.column_stack([data[n] for n in "xyz"]).astype(float)
    colors = np.column_stack([data[n] for n in ("red", "green", "blue")]).astype(float)
    return points, colors / (255 if dict(props)["red"] == "u1" else 1)
