"""Shade a point cloud by running Blender in the background."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

SCRIPT = Path(__file__).with_name("blender_scene.py")


class BlenderNotFound(RuntimeError):
    pass


def find_blender(path=None):
    """Return the Blender executable: `path`, then $BLENDER, then `blender` on PATH."""
    wanted = path or os.environ.get("BLENDER") or "blender"
    found = shutil.which(wanted)
    if found is None:
        raise BlenderNotFound(
            f"Blender not found (looked for '{wanted}'). Install Blender 4.0 or later from "
            "https://www.blender.org/download/ and pass --blender PATH or set $BLENDER. "
            "To go on without it, use --shading image."
        )
    return found


def render_cloud(ply, K, size, output, blender=None, threads=8):
    """Render the cloud in `ply` as seen by camera matrix K and write a PNG image.

    size: (width, height) in pixels.
    """
    job = {
        "ply": str(Path(ply).resolve()),
        "K": np.asarray(K).tolist(),
        "width": int(size[0]),
        "height": int(size[1]),
        "output": str(Path(output).resolve()),
        "threads": threads,
    }
    executable = find_blender(blender)
    Path(output).unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        scene = Path(tmp) / "scene.json"
        scene.write_text(json.dumps(job))
        command = [executable, "-b", "--factory-startup", "--python-exit-code", "1"]
        command += ["--python", str(SCRIPT), "--", str(scene)]
        result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode or not Path(output).exists():
        log = "\n".join((result.stdout + result.stderr).splitlines()[-20:])
        raise RuntimeError(f"Blender failed (exit code {result.returncode}):\n{log}")
