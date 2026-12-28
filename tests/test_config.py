from itertools import islice

import pytest

from piais import SonarConfig, load_config, vary


def test_unknown_parameter_is_an_error():
    with pytest.raises(ValueError, match="noise_rat"):
        load_config({"noise_rat": 0.5})
    with pytest.raises(ValueError, match="echo.rat"):
        load_config({"echo": {"rat": 0.5}})


def test_partial_config_keeps_defaults_and_types(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("range_max: 5\necho: {rate: 1e-3}\n")
    config = load_config(path)
    assert config.range_max == 5.0 and isinstance(config.range_max, float)
    assert config.echo.rate == 0.001
    assert config.echo.cells == SonarConfig().echo.cells


def test_legacy_preset_differs_from_defaults_in_three_places():
    old, new = load_config("legacy").to_dict(), SonarConfig().to_dict()
    assert {k for k in new if old[k] != new[k]} == {
        "spread_one_sided",
        "spread_in_clean",
        "fan_apex_gap",
    }


def test_vary_is_smooth_bounded_and_repeatable():
    base = SonarConfig()
    a = [c.noise_rate for c in islice(vary(base, seed=1), 500)]
    assert a == [c.noise_rate for c in islice(vary(base, seed=1), 500)]
    assert max(abs(x - y) for x, y in zip(a, a[1:])) < 0.1
    assert 0.25 <= min(a) < max(a) <= 0.75
