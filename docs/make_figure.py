"""Draw docs/pipeline.png from the output of the README quick start (folders demo/ and out/)."""

from pathlib import Path

import cv2
import matplotlib.pyplot as plt
import numpy as np

root = Path(__file__).resolve().parent.parent
depth = cv2.imread(str(root / "demo/depth.png"), cv2.IMREAD_UNCHANGED) / 1000
panels = [
    ("Colour image", root / "demo/rgb.png"),
    ("Depth image (m)", np.where(depth > 0, depth, np.nan)),
    ("Point cloud shaded in Blender", root / "out/rgb_render.png"),
    ("Sonar, range-bearing", root / "out/rgb_noisy_polar.png"),
    ("Sonar, fan", root / "out/rgb_noisy_fan.png"),
    ("Clean fan", root / "out/rgb_clean_fan.png"),
]
fig, axes = plt.subplots(2, 3, figsize=(12, 8.4), layout="constrained")
for number, (ax, (title, source)) in enumerate(zip(axes.flat, panels), start=1):
    if isinstance(source, Path):
        image = cv2.imread(str(source))[..., ::-1]
        # Sonar images are dark on a page; brighten them for display only.
        ax.imshow(np.clip(image * (2.5 if number > 3 else 1), 0, 255).astype(np.uint8))
    else:
        fig.colorbar(ax.imshow(source, cmap="viridis_r"), ax=ax, shrink=0.7)
    ax.set_title(f"{number}. {title}")
    ax.axis("off")
fig.savefig(root / "docs/pipeline.png", dpi=80)
