# PIAIS: PointCloud-Informed Acoustic Image Simulator

English | [简体中文](README_ZH.md)

PIAIS turns an RGB-D image (a colour image with a depth image) into a simulated forward-looking sonar image, together with a noise-free version of the same view.

![From RGB-D image to sonar image](docs/pipeline.png)

The figure shows the built-in demo scene, made with the commands under [Five-minute start](#five-minute-start). The sonar panels are brightened 2.5 times for display.

1. The depth image is turned into a point cloud.
2. Blender renders the point cloud with a lamp at the camera. The rendering gives each point its brightness, so surfaces facing the sonar are bright.
3. The points are projected to range and bearing, noise is added, and the result is drawn as a range-bearing image and as a fan.

The brightness comes from optical rendering, not from acoustic physics. Read [Limitations](#limitations) before using the images as a stand-in for real sonar data.

## Install

You need Python 3.10 or later. A GPU is not needed.

```bash
git clone https://github.com/yangtaihong59/PointCloud-Informed-Acoustic-Image-Simulator.git
cd PointCloud-Informed-Acoustic-Image-Simulator
python3 -m venv .venv
source .venv/bin/activate
pip install .
```

Step 2 also needs [Blender](https://www.blender.org/download/) 4.0 or later; it was tested with 4.0.2 on Linux. Unpack it anywhere and tell PIAIS where it is:

```bash
export BLENDER=/path/to/blender
```

On macOS the executable is usually `/Applications/Blender.app/Contents/MacOS/Blender`. PIAIS has not been tested on macOS.

Without Blender, everything except step 2 still works; see the end of the next section.

## Five-minute start

```bash
piais demo -o demo
piais run demo/rgb.png demo/depth.png --depth-scale 1000 --intrinsics demo/K.txt -o out
```

The first command writes a synthetic scene: a seabed, two spheres and a post. The second runs all steps. The results are in `out/`:

| File | Content |
|---|---|
| `rgb_noisy_polar.png`, `rgb_noisy_fan.png` | simulated sonar image, range-bearing and fan |
| `rgb_clean_polar.png`, `rgb_clean_fan.png` | the same view with all points and no noise |
| `rgb_params.yaml` | the parameters, seed and library versions used |
| `rgb_cloud.ply`, `rgb_render.png`, `rgb_shaded.ply` | intermediate results of steps 1 and 2 |

Blender 4.0 writes one metadata block twice, so the message `libpng warning: eXIf: duplicate` may appear. It is harmless.

If Blender is not installed, the second command stops with a message that says so. Add `--shading image` to take the brightness directly from the colour image:

```bash
piais run demo/rgb.png demo/depth.png --depth-scale 1000 --intrinsics demo/K.txt -o out --shading image
```

This checks the installation and the geometry, but the brightness then depends on the colour of the objects and the light in the photo.

## The steps one by one

| Step | Command | Input | Output |
|---|---|---|---|
| 1 | `piais cloud` | colour image, depth image, camera matrix | point cloud (`.ply`) in the colours of the image |
| 2 | `piais render` | point cloud, camera matrix, image size | grey rendering (`.png`), same size as the input image |
| 1 again | `piais cloud` | the rendering, depth image, camera matrix | point cloud with the rendered brightness |
| 3 | `piais sonar` | one or more point clouds | noisy and clean sonar images, parameters |

```bash
piais cloud demo/rgb.png demo/depth.png --depth-scale 1000 --intrinsics demo/K.txt -o out/cloud.ply
piais render out/cloud.ply --size 968 726 --intrinsics demo/K.txt -o out/render.png
piais cloud out/render.png demo/depth.png --depth-scale 1000 --intrinsics demo/K.txt -o out/shaded.ply
piais sonar out/shaded.ply -o out
```

Step 3 accepts any PLY file with `x, y, z, red, green, blue` per vertex, in the axes described under [Geometry](#geometry). `piais <command> --help` lists all options.

From Python, step 3 is one function:

```python
from piais import SonarConfig, simulate
from piais.cloud import read_ply

points, colors = read_ply("out/shaded.ply")
image = simulate(points, colors, SonarConfig(range_max=8), seed=1)
image.polar, image.fan  # uint8 images
image.ranges, image.bearings  # metres per row, degrees per column of image.polar
```

### Material reflectivity (optional)

`piais run` can scale the brightness by material. It needs a label image (one integer per pixel) and a YAML file with the density of each label in kg/m³:

```bash
echo "{1: 1900, 2: 7800, 3: 7800, 4: 2400}" > densities.yaml
piais run demo/rgb.png demo/depth.png --depth-scale 1000 --intrinsics demo/K.txt -o out_materials \
    --labels demo/labels.png --densities densities.yaml
```

Each pixel is multiplied by 0.8 + R with R = ((ρ − 1025) / (ρ + 1025))², where ρ is the density and 1025 kg/m³ is sea water. Pixels whose label is not in the file get R = 0. R is the reflection coefficient at normal incidence if the speed of sound were the same in both media, which is a rough approximation.

### Image sequences

`piais sonar a.ply b.ply c.ply -o out --vary` lets the noise parameters drift slowly from frame to frame, so that image quality changes over the sequence. The order of the files is the order of the frames.

## Your own RGB-D data

You need:

- A colour image and a depth image of the same size, aligned pixel by pixel and without lens distortion.
- Depth along the optical axis (z), not distance along the ray. `--depth-scale` is the stored value that means one metre: 1000 for millimetres, 1 for metres (the default). PNG, TIFF and `.npy` are accepted. Pixels with 0, negative or non-finite depth are skipped.
- A text file with the 3 × 3 camera matrix `fx 0 cx / 0 fy cy / 0 0 1`, in pixels of that image size. If you resized the images, scale the matrix too.

Then set the field of view of the sonar. The defaults, ±20.5° and 0 to 10 m, match the camera of the demo. Points outside the field of view are not drawn, and `piais` prints a note when more than 10 % of them are outside. The sonar cannot see more than the camera saw: if `half_fov_deg` is larger than the camera's horizontal half angle, `atan(width / (2 fx))`, the sides of the image contain only noise. Blender does not render points beyond 20 m, so they come out as dark background.

Example `my_sonar.yaml`, with only the parameters you want to change:

```yaml
half_fov_deg: 30
range_max: 15
polar_aspect: 0.26
noise_rate: 0.3
echo: {enabled: 1}
```

```bash
piais run image.png depth.png --intrinsics K.txt --config my_sonar.yaml -o out
```

`piais run` processes one image at a time. For a folder of images, use a loop. In this example `images/` and `depth/` hold PNG files with matching names, and the depth is in millimetres:

```bash
seed=0
for image in images/*.png; do
    name=$(basename "$image" .png)
    piais run "$image" "depth/$name.png" --depth-scale 1000 --intrinsics K.txt --seed "$seed" -o out
    seed=$((seed + 1))
done
```

The loop gives each image its own `--seed`. With the same seed and the same number of points, the background noise would be identical in every image.

## Parameters

A misspelt name is an error. The same names work in `SonarConfig(...)`. [`piais/config.py`](piais/config.py) has all defaults with comments.

| Parameter | Default | Meaning |
|---|---|---|
| `half_fov_deg` | 20.47 | the image covers bearings from −`half_fov_deg` to +`half_fov_deg` |
| `range_min`, `range_max` | 0, 10 | range covered by the image, metres |
| `signal_rate` | 0.5 | fraction of the points that is kept; far points are more likely to be kept |
| `noise_rate` | 0.5 | overall amount of noise; 0 turns all added noise points off |
| `background` | 1.5 | uniform noise points, as a multiple of `noise_rate` × number of input points |
| `spread` | 0.015 | position jitter; the standard deviation per axis is distance × `spread` × (1 − `signal_rate`) |
| `streaks.*` | | lines along bearing and along range through the densest parts of the image |
| `glare.*` | | bright smears along bearing at the densest parts |
| `echo.*` | off | repeated copies of the densest parts, to the sides and farther out; `enabled` above 0.5 turns them on |
| `range_cells`, `bearing_cells` | 100, 100 | grid used to find the densest parts |
| `point_size`, `point_alpha` | 1, 0.1 | size (matplotlib marker area) and opacity of one drawn point |
| `polar_height`, `polar_aspect` | 1500, 0.179 | rows of the range-bearing image, and its width divided by its height |
| `fan_width` | 1000 | columns of the fan image |
| `spread_one_sided`, `spread_in_clean`, `fan_apex_gap` | false, false, 0 | older behaviour, see below |

`streaks`, `glare` and `echo` each have `cells` (how many of the densest grid cells are used), `rate` (how many points are added per cell) and `range_std`, `bearing_std` (size, in grid cells). `echo` also has `step`, `max_steps` and `range_shift`. The number of streak, glare and echo points grows with the square of `noise_rate`, while the background grows linearly.

Overlapping points add up, so brightness also depends on how many points fall on a pixel. If your images have many more or fewer pixels than the demo (968 × 726), adjust `point_alpha` or `polar_height`.

### Results of the older research code

`--config legacy` selects the settings of the research code from January 2026 that this package replaces. Three of them distort the image and are off by default:

- `spread_one_sided: true` moves points only to the right, down and away from the sonar, which shifts the whole image.
- `spread_in_clean: true` applies that shift to the clean image as well.
- `fan_apex_gap: 0.1` draws every echo in the fan too far out. A target at 5 m appears at 5.5 m on a 10 m fan.

### Random seeds

The same input, parameters, seed and library versions give the same sonar image. A different version of NumPy or matplotlib can change pixels; `*_params.yaml` records both versions.

## Geometry

- The sonar sits at the camera and looks the same way. There is no parameter for an offset between them.
- Point clouds use camera axes in metres: x right, y down, z forward.
- Range is `sqrt(x² + z²)` and bearing is `atan2(x, z)`, positive to the right. The height y is dropped, because a forward-looking sonar does not resolve elevation. This range leaves out y, so it is shorter than the slant range `sqrt(x² + y² + z²)` that a real sonar measures.
- In the range-bearing image, the top row is `range_max` and the left column is −`half_fov_deg`. Rows and columns are evenly spaced in range and bearing.
- In the fan image the sonar is at the bottom centre, straight ahead is up, and the scale is the same in both directions: image height divided by `range_max` pixels per metre.

The tests place point targets at known positions and check that they appear within one pixel in both images.

## Limitations

- Brightness is not acoustic. It comes from an optical rendering of grey points lit by a lamp, so frequency, grazing-angle scattering laws, source level and absorption are not modelled.
- Multipath, reverberation, beam patterns, side lobes and Doppler are not modelled. Streaks, glare and echoes are random patterns placed at dense parts of the image to look like artefacts of real images. They do not follow from the scene.
- Noise is made of random points. It has not been fitted to the speckle statistics of a particular sonar.
- Only surfaces visible to the camera exist. Acoustic shadows appear where the camera saw nothing, so they are camera shadows. Errors and holes in the depth image carry over.
- The images have not been compared here with a real sonar looking at the same scene. Check them against your own sensor before relying on them.

## Related work

- [SFLS-Q](https://www.kaggle.com/datasets/taihongyang59/quantitative-simulated-forward-looking-sonar/data) is a dataset of simulated forward-looking sonar images by the same author, made with earlier versions of this simulator. The code version and settings behind each image are not recorded with the dataset, so do not expect this repository, including `--config legacy`, to reproduce SFLS-Q image by image. The dataset has its own license.
- [Rethink_Acoustic_Image_Enhancement](https://github.com/yangtaihong59/Rethink_Acoustic_Image_Enhancement) contains methods for denoising sonar and ultrasound images and for scoring their quality. PIAIS can produce noisy and clean image pairs for that kind of work.

## Tests

```bash
pip install ".[test]"
pytest
```

The Blender test is skipped if Blender is not found.

## Citation

If you use PIAIS, please cite this paper:

```bibtex
@article{yang2026re,
  title={Re-thinking Acoustic Image Enhancement Across Underwater Sonar and Medical Ultrasound},
  author={Yang, Taihong and Yao, Yiqing and Zhuang, Long and Li, Nuo and Zhang, Tao and Liu, Shede},
  journal={Expert Systems with Applications},
  pages={132159},
  year={2026},
  publisher={Elsevier}
}
```

The SFLS-Q dataset used in the paper was made with earlier versions of PIAIS. [`CITATION.cff`](CITATION.cff) has the same reference and the details of the software itself.

## License

[Apache License 2.0](LICENSE), except [`piais/blender_scene.py`](piais/blender_scene.py). That script runs inside Blender and uses Blender's Python interface, so it is under the [GNU GPL, version 3 or later](LICENSES/GPL-3.0-or-later.txt). PIAIS starts it as a separate program.
