import cv2
import pytest

from piais import load_config
from piais.cli import main
from piais.render import find_blender


@pytest.fixture(scope="module")
def scene(tmp_path_factory):
    folder = tmp_path_factory.mktemp("scene")
    main(["demo", "-o", str(folder)])
    return folder


def rgbd(scene):
    files = [str(scene / "rgb.png"), str(scene / "depth.png"), "--depth-scale", "1000"]
    return [*files, "--intrinsics", str(scene / "K.txt")]


def test_run_without_blender(scene, tmp_path):
    out = tmp_path / "out"
    main(["run", *rgbd(scene), "-o", str(out), "--shading", "image", "--seed", "3"])
    names = ["noisy_polar.png", "noisy_fan.png", "clean_polar.png", "clean_fan.png"]
    for name in [*names, "params.yaml", "shaded.ply"]:
        assert (out / f"rgb_{name}").exists()
    assert cv2.imread(str(out / "rgb_noisy_fan.png")).max() > 0
    load_config(out / "rgb_params.yaml")  # the saved parameters can be used again


def test_steps_and_vary(scene, tmp_path):
    clouds = [str(tmp_path / f"{i}.ply") for i in range(2)]
    for cloud in clouds:
        main(["cloud", *rgbd(scene), "-o", cloud])
    main(["sonar", *clouds, "-o", str(tmp_path), "--vary"])
    a, b = (load_config(tmp_path / f"{i}_params.yaml") for i in range(2))
    assert a != b


def test_missing_blender_is_explained(scene, tmp_path, monkeypatch):
    monkeypatch.setenv("BLENDER", "/nowhere/blender")
    with pytest.raises(SystemExit, match="--shading image"):
        main(["run", *rgbd(scene), "-o", str(tmp_path / "x")])
    assert not (tmp_path / "x").exists()


def test_blender_render(scene, tmp_path):
    try:
        find_blender()
    except RuntimeError:
        pytest.skip("Blender is not installed")
    main(["run", *rgbd(scene), "-o", str(tmp_path)])
    render = cv2.imread(str(tmp_path / "rgb_render.png"), cv2.IMREAD_GRAYSCALE)
    assert render.shape == (726, 968)
    assert render[-50:].mean() > 2 * render[:50, :300].mean()  # lit seabed, dark open water
