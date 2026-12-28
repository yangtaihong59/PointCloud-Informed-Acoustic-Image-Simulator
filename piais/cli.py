"""Command line: run the whole pipeline or one step of it."""

import argparse
import sys
from pathlib import Path

import cv2
import matplotlib
import numpy as np
import yaml

from . import __version__
from .cloud import depth_to_cloud, read_depth, read_image, read_intrinsics, read_ply, write_ply
from .config import load_config, vary
from .demo import write_scene
from .materials import apply_materials
from .render import BlenderNotFound, find_blender, render_cloud
from .sonar import simulate


def save_image(path, rgb):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(path), rgb[..., ::-1]):
        raise OSError(f"cannot write {path}")
    print(path)


def save_sonar(out, name, points, colors, config, seed):
    """Write the noisy and clean images of one cloud, and the parameters that made them."""
    x, z = points[:, 0], points[:, 2]
    r, bearing = np.hypot(x, z), np.degrees(np.arctan2(x, z))
    seen = (r >= config.range_min) & (r <= config.range_max) & (abs(bearing) <= config.half_fov_deg)
    if seen.mean() < 0.9:
        print(
            f"note: {name}: {1 - seen.mean():.0%} of the points are outside the sonar field of view "
            f"(+/-{config.half_fov_deg:.1f} deg, {config.range_min:g} to {config.range_max:g} m)",
            file=sys.stderr,
        )
    for kind in ("noisy", "clean"):
        image = simulate(points, colors, config, seed, clean=kind == "clean")
        save_image(out / f"{name}_{kind}_polar.png", image.polar)
        save_image(out / f"{name}_{kind}_fan.png", image.fan)
    text = yaml.safe_dump(config.to_dict(), sort_keys=False)
    (out / f"{name}_params.yaml").write_text(
        f"# piais {__version__}, --seed {seed}, numpy {np.__version__}, "
        f"matplotlib {matplotlib.__version__}\n{text}"
    )


def cmd_demo(args):
    write_scene(args.out)
    print(f"wrote rgb.png, depth.png, labels.png and K.txt to {args.out}")


def cmd_cloud(args):
    depth = read_depth(args.depth, args.depth_scale)
    points, colors = depth_to_cloud(read_image(args.image), depth, read_intrinsics(args.intrinsics))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    write_ply(args.out, points, colors)
    print(args.out)


def cmd_render(args):
    args.out.parent.mkdir(parents=True, exist_ok=True)
    K = read_intrinsics(args.intrinsics)
    render_cloud(args.cloud, K, args.size, args.out, args.blender, args.threads)
    print(args.out)


def cmd_sonar(args):
    config = load_config(args.config)
    frames = vary(config, args.seed) if args.vary else iter(lambda: config, None)
    for i, (path, frame) in enumerate(zip(args.clouds, frames)):
        save_sonar(args.out, path.stem, *read_ply(path), frame, args.seed + i)


def cmd_run(args):
    config = load_config(args.config)
    if args.shading == "blender":
        find_blender(args.blender)  # fail before doing any work
    image = read_image(args.image)
    depth = read_depth(args.depth, args.depth_scale)
    K = read_intrinsics(args.intrinsics)
    points, colors = depth_to_cloud(image, depth, K)
    args.out.mkdir(parents=True, exist_ok=True)
    name = args.image.stem
    if args.shading == "blender":
        cloud = args.out / f"{name}_cloud.ply"
        shaded = args.out / f"{name}_render.png"
        write_ply(cloud, points, colors)
        render_cloud(cloud, K, depth.shape[::-1], shaded, args.blender, args.threads)
        print(cloud, shaded, sep="\n")
        image = read_image(shaded)
    if args.labels:
        labels = cv2.imread(str(args.labels), cv2.IMREAD_UNCHANGED)
        if labels is None or labels.ndim != 2:
            raise ValueError(f"cannot read {args.labels} as a one-channel label image")
        image = apply_materials(image, labels, yaml.safe_load(args.densities.read_text()))
    points, colors = depth_to_cloud(image, depth, K)
    points = points.astype(np.float32)  # as stored in the PLY file, so `piais sonar` gives the same image
    write_ply(args.out / f"{name}_shaded.ply", points, colors)
    print(args.out / f"{name}_shaded.ply")
    save_sonar(args.out, name, points, colors, config, args.seed)


def build_parser():
    parser = argparse.ArgumentParser(prog="piais", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, func, help):
        sub = commands.add_parser(name, help=help, description=help)
        sub.set_defaults(func=func)
        sub.add_argument("-o", "--out", type=Path, required=True, help="output file or folder")
        return sub

    def rgbd(sub):
        sub.add_argument("image", type=Path, help="colour image")
        sub.add_argument("depth", type=Path, help="depth image (.png, .tif) or .npy, same size")
        sub.add_argument("--depth-scale", type=float, default=1, help="stored value of 1 m (1000 for mm)")

    def camera(sub):
        sub.add_argument("--intrinsics", type=Path, required=True, help="3 x 3 camera matrix, text")

    def blender(sub):
        sub.add_argument("--blender", help="Blender executable (default: $BLENDER, then PATH)")
        sub.add_argument("--threads", type=int, default=8, help="CPU threads for Blender")

    def sonar(sub):
        sub.add_argument("--config", help="YAML file or preset name, such as 'legacy'")
        sub.add_argument("--seed", type=int, default=0, help="random seed")

    command("demo", cmd_demo, "write a synthetic RGB-D scene to try the other commands on")

    sub = command("run", cmd_run, "RGB-D image to sonar image, all steps")
    rgbd(sub), camera(sub), blender(sub), sonar(sub)
    sub.add_argument(
        "--shading",
        choices=["blender", "image"],
        default="blender",
        help="brightness from a Blender rendering, or straight from the colour image",
    )
    sub.add_argument("--labels", type=Path, help="label image for material reflectivity")
    sub.add_argument("--densities", type=Path, help="YAML file, label: density in kg/m^3")

    sub = command("cloud", cmd_cloud, "step 1: RGB-D image to point cloud (.ply)")
    rgbd(sub), camera(sub)

    sub = command("render", cmd_render, "step 2: shade a point cloud with Blender (.png)")
    sub.add_argument("cloud", type=Path)
    sub.add_argument("--size", type=int, nargs=2, metavar=("W", "H"), required=True)
    camera(sub), blender(sub)

    sub = command("sonar", cmd_sonar, "step 3: point cloud(s) to sonar images")
    sub.add_argument("clouds", type=Path, nargs="+")
    sonar(sub)
    sub.add_argument("--vary", action="store_true", help="let parameters drift from frame to frame")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "run" and bool(args.labels) != bool(args.densities):
        parser.error("--labels and --densities go together")
    try:
        args.func(args)
    except (BlenderNotFound, RuntimeError, ValueError, OSError) as error:
        sys.exit(f"piais: error: {error}")
