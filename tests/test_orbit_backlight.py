"""Regression coverage for the display PWM configuration."""

from pathlib import Path

import yaml


def test_display_backlight_uses_linear_pwm():
    config = Path(__file__).resolve().parents[1] / "esphome/rotaryknob-s3-ui-core.yaml"
    settings = yaml.load(config.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    backlight = next(
        light for light in settings["light"] if light["id"] == "display_backlight"
    )

    assert backlight["output"] == "backlight_pwm"
    assert float(backlight["gamma_correct"]) == 1.0
