# PIAIS：点云引导的声呐图像仿真器

[English](README.md) | 简体中文

PIAIS（PointCloud-Informed Acoustic Image Simulator）把一张 RGB-D 图像（彩色图加深度图）变成一张仿真的前视声呐图像，并给出同一视角下没有噪声的图像。

![从 RGB-D 图像到声呐图像](docs/pipeline.png)

图中是自带的演示场景，由[五分钟上手](#五分钟上手)里的命令生成。三张声呐图显示时调亮到 2.5 倍。

1. 用深度图算出点云。
2. 在相机处放一盏灯，用 Blender 渲染点云。渲染结果就是每个点的亮度，所以正对声呐的表面更亮。
3. 把点投影到距离和方位上，加入噪声，画成距离-方位图和扇形图。

亮度来自光学渲染，不是声学物理计算。把这些图像当作真实声呐数据的替代品之前，请先读[局限](#局限)。

## 安装

需要 Python 3.10 或更高版本，不需要显卡。

```bash
git clone https://github.com/yangtaihong59/PointCloud-Informed-Acoustic-Image-Simulator.git
cd PointCloud-Informed-Acoustic-Image-Simulator
python3 -m venv .venv
source .venv/bin/activate
pip install .
```

第 2 步还需要 [Blender](https://www.blender.org/download/) 4.0 或更高版本，已在 Linux 上用 4.0.2 测试。解压到任意位置，再告诉 PIAIS 它在哪里：

```bash
export BLENDER=/path/to/blender
```

macOS 上可执行文件通常是 `/Applications/Blender.app/Contents/MacOS/Blender`。PIAIS 没有在 macOS 上测试过。

没有 Blender 时，除第 2 步外都能运行，做法见下一节末尾。

## 五分钟上手

```bash
piais demo -o demo
piais run demo/rgb.png demo/depth.png --depth-scale 1000 --intrinsics demo/K.txt -o out
```

第一条命令写出一个合成场景：海底、两个球和一根立柱。第二条命令运行全部步骤，结果在 `out/` 里：

| 文件 | 内容 |
|---|---|
| `rgb_noisy_polar.png`、`rgb_noisy_fan.png` | 仿真声呐图像，分别是距离-方位图和扇形图 |
| `rgb_clean_polar.png`、`rgb_clean_fan.png` | 同一视角，保留全部点，不加噪声 |
| `rgb_params.yaml` | 所用的参数、随机种子和库版本 |
| `rgb_cloud.ply`、`rgb_render.png`、`rgb_shaded.ply` | 第 1、2 步的中间结果 |

Blender 4.0 会把一段元数据写两遍，因此可能出现 `libpng warning: eXIf: duplicate`，不影响结果。

如果没有安装 Blender，第二条命令会停下并给出提示。加上 `--shading image`，就直接用彩色图的亮度：

```bash
piais run demo/rgb.png demo/depth.png --depth-scale 1000 --intrinsics demo/K.txt -o out --shading image
```

这样可以检查安装和几何关系，但亮度会受物体颜色和拍摄光照影响。

## 分步运行

| 步骤 | 命令 | 输入 | 输出 |
|---|---|---|---|
| 1 | `piais cloud` | 彩色图、深度图、相机矩阵 | 带图像颜色的点云（`.ply`） |
| 2 | `piais render` | 点云、相机矩阵、图像尺寸 | 灰度渲染图（`.png`），尺寸与输入图像相同 |
| 再做一次 1 | `piais cloud` | 渲染图、深度图、相机矩阵 | 带渲染亮度的点云 |
| 3 | `piais sonar` | 一个或多个点云 | 有噪声和无噪声的声呐图像、参数 |

```bash
piais cloud demo/rgb.png demo/depth.png --depth-scale 1000 --intrinsics demo/K.txt -o out/cloud.ply
piais render out/cloud.ply --size 968 726 --intrinsics demo/K.txt -o out/render.png
piais cloud out/render.png demo/depth.png --depth-scale 1000 --intrinsics demo/K.txt -o out/shaded.ply
piais sonar out/shaded.ply -o out
```

第 3 步接受任何顶点带有 `x, y, z, red, green, blue` 的 PLY 文件，坐标轴见[几何约定](#几何约定)。`piais <命令> --help` 列出全部选项。

在 Python 里，第 3 步是一个函数：

```python
from piais import SonarConfig, simulate
from piais.cloud import read_ply

points, colors = read_ply("out/shaded.ply")
image = simulate(points, colors, SonarConfig(range_max=8), seed=1)
image.polar, image.fan  # uint8 图像
image.ranges, image.bearings  # image.polar 每行的距离（米）、每列的方位（度）
```

### 材质反射率（可选）

`piais run` 可以按材质调整亮度。需要一张标签图（每个像素一个整数）和一个 YAML 文件，写明每个标签的密度，单位 kg/m³：

```bash
echo "{1: 1900, 2: 7800, 3: 7800, 4: 2400}" > densities.yaml
piais run demo/rgb.png demo/depth.png --depth-scale 1000 --intrinsics demo/K.txt -o out_materials \
    --labels demo/labels.png --densities densities.yaml
```

每个像素乘以 0.8 + R，其中 R = ((ρ − 1025) / (ρ + 1025))²，ρ 是密度，1025 kg/m³ 是海水密度。标签不在文件里的像素取 R = 0。R 是假定两种介质声速相同时的垂直入射反射系数，只是粗略近似。

### 图像序列

`piais sonar a.ply b.ply c.ply -o out --vary` 让噪声参数逐帧缓慢变化，图像质量随之在序列中变化。文件的先后就是帧的先后。

## 使用自己的 RGB-D 数据

需要准备：

- 尺寸相同、逐像素对齐、已去除镜头畸变的彩色图和深度图。
- 深度是沿光轴的距离（z），不是沿视线的距离。`--depth-scale` 是一米对应的存储值：毫米填 1000，米填 1（默认）。支持 PNG、TIFF 和 `.npy`。深度为 0、负数或非有限值的像素会被跳过。
- 一个文本文件，内容是 3 × 3 相机矩阵 `fx 0 cx / 0 fy cy / 0 0 1`，单位是该尺寸图像的像素。图像缩放过的话，矩阵也要跟着缩放。

然后设置声呐的视野。默认值 ±20.5°、0 到 10 m 与演示场景的相机一致。视野外的点不画；视野外的点超过 10 % 时，`piais` 会给出提示。声呐看不到相机没看到的地方：如果 `half_fov_deg` 大于相机的水平半视角 `atan(width / (2 fx))`，图像两侧就只有噪声。Blender 不渲染 20 m 以外的点，它们会变成暗背景。

示例 `my_sonar.yaml`，只写要改的参数：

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

`piais run` 一次处理一张图。要处理整个文件夹，可以用循环。下面的例子里，`images/` 和 `depth/` 中是文件名一一对应的 PNG，深度单位是毫米：

```bash
seed=0
for image in images/*.png; do
    name=$(basename "$image" .png)
    piais run "$image" "depth/$name.png" --depth-scale 1000 --intrinsics K.txt --seed "$seed" -o out
    seed=$((seed + 1))
done
```

循环给每张图不同的 `--seed`。如果种子相同、点数也相同，每张图的背景噪声会一模一样。

## 参数

参数名写错会报错。`SonarConfig(...)` 使用相同的名字。全部默认值和说明见 [`piais/config.py`](piais/config.py)。

| 参数 | 默认值 | 含义 |
|---|---|---|
| `half_fov_deg` | 20.47 | 图像覆盖的方位从 −`half_fov_deg` 到 +`half_fov_deg` |
| `range_min`、`range_max` | 0、10 | 图像覆盖的距离范围，米 |
| `signal_rate` | 0.5 | 保留的点所占比例；越远的点越容易被保留 |
| `noise_rate` | 0.5 | 噪声总量；0 表示不添加任何噪声点 |
| `background` | 1.5 | 均匀分布的噪声点数，是 `noise_rate` × 输入点数的多少倍 |
| `spread` | 0.015 | 位置抖动；每个轴的标准差是 距离 × `spread` × (1 − `signal_rate`) |
| `streaks.*` | | 穿过图像中点最密处的条纹，沿方位和沿距离各一条 |
| `glare.*` | | 点最密处沿方位拖开的亮斑 |
| `echo.*` | 关 | 点最密处的重复回波，出现在两侧和更远处；`enabled` 大于 0.5 时打开 |
| `range_cells`、`bearing_cells` | 100、100 | 用来寻找点最密处的网格 |
| `point_size`、`point_alpha` | 1、0.1 | 画一个点的大小（matplotlib 标记面积）和不透明度 |
| `polar_height`、`polar_aspect` | 1500、0.179 | 距离-方位图的行数，以及宽与高之比 |
| `fan_width` | 1000 | 扇形图的列数 |
| `spread_one_sided`、`spread_in_clean`、`fan_apex_gap` | false、false、0 | 旧代码的行为，见下文 |

`streaks`、`glare`、`echo` 都有 `cells`（使用多少个点最密的网格）、`rate`（每个网格添加多少点）以及 `range_std`、`bearing_std`（大小，以网格为单位）。`echo` 另有 `step`、`max_steps` 和 `range_shift`。条纹、亮斑和重复回波的点数随 `noise_rate` 的平方增长，均匀噪声则线性增长。

重叠的点会叠加变亮，所以亮度也取决于一个像素上落了多少点。如果你的图像像素数比演示场景（968 × 726）多很多或少很多，请调整 `point_alpha` 或 `polar_height`。

### 旧研究代码的结果

`--config legacy` 使用本软件包所替代的 2026 年 1 月研究代码的设置。其中三项会使图像失真，默认关闭：

- `spread_one_sided: true` 只把点往右、往下、往远处移动，整幅图像因此偏移。
- `spread_in_clean: true` 让无噪声图像也带上这个偏移。
- `fan_apex_gap: 0.1` 使扇形图里的回波都画得偏远。在 10 m 的扇形图上，5 m 处的目标会出现在 5.5 m。

### 随机种子

输入、参数、种子和库版本都相同时，得到的声呐图像相同。换一个 NumPy 或 matplotlib 版本，像素可能改变；`*_params.yaml` 记录了这两个版本。

## 几何约定

- 声呐与相机位置相同、朝向相同，没有设置两者偏移的参数。
- 点云使用相机坐标系，单位米：x 向右，y 向下，z 向前。
- 距离是 `sqrt(x² + z²)`，方位是 `atan2(x, z)`，向右为正。前视声呐分辨不出俯仰方向，所以丢掉高度 y。这样算出的距离不含 y，比真实声呐测到的斜距 `sqrt(x² + y² + z²)` 短。
- 距离-方位图的最上一行是 `range_max`，最左一列是 −`half_fov_deg`。各行距离间隔相等，各列方位间隔相等。
- 扇形图中声呐在底边中点，正前方朝上，两个方向的比例相同：每米的像素数是图像高度除以 `range_max`。

测试把点目标放在已知位置，检查它们在两种图像中的误差不超过一个像素。

## 局限

- 亮度不是声学量。它来自用灯照亮灰色点的光学渲染，没有考虑频率、随掠射角变化的散射规律、声源级和吸收。
- 没有模拟多径、混响、波束图、旁瓣和多普勒。条纹、亮斑和重复回波是放在点最密处的随机图案，只是看起来像真实图像中的伪影，并不是由场景推算出来的。
- 噪声由随机点组成，没有按某一台声呐的散斑统计特性拟合。
- 只有相机看得见的表面才存在。图中的声影出现在相机没看到的地方，所以其实是相机的遮挡。深度图的误差和空洞也会带进来。
- 这里没有把图像与真实声呐对同一场景的图像比较过。使用前请与自己的传感器对照。

## 相关工作

- [SFLS-Q](https://www.kaggle.com/datasets/taihongyang59/quantitative-simulated-forward-looking-sonar/data) 是同一作者的前视声呐仿真图像数据集，由本仿真器的早期版本生成。数据集没有记录每张图对应的代码版本和设置，所以不要指望用本仓库（包括 `--config legacy`）逐张重现 SFLS-Q。数据集有自己的许可证。
- [Rethink_Acoustic_Image_Enhancement](https://github.com/yangtaihong59/Rethink_Acoustic_Image_Enhancement) 包含声呐和超声图像的去噪方法与图像质量评分方法。PIAIS 可以为这类工作生成有噪声和无噪声的成对图像。

## 测试

```bash
pip install ".[test]"
pytest
```

找不到 Blender 时会跳过 Blender 测试。

## 引用

如果使用了 PIAIS，请引用这篇论文：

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

论文所用的数据集 SFLS-Q 由 PIAIS 的早期版本生成。[`CITATION.cff`](CITATION.cff) 里有同一条引用和软件本身的信息。

## 许可证

除 [`piais/blender_scene.py`](piais/blender_scene.py) 外，均采用 [Apache License 2.0](LICENSE)。该脚本在 Blender 内部运行并使用 Blender 的 Python 接口，因此采用 [GNU GPL 第 3 版或更高版本](LICENSES/GPL-3.0-or-later.txt)。PIAIS 把它作为单独的程序启动。
