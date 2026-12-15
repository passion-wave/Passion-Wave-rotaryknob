"""Regression coverage for the display PWM configuration."""

from pathlib import Path

import yaml


def test_display_backlight_uses_linear_pwm():
    config = Path(__file__).resolve().parents[1] / "esphome/rotaryknob-s3-ui-core.yaml"
    settings = yaml.load(config.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    backlight = next(
        light for light in settings["light"] if light["id"] == "display_backlight"
    )

    # beta.11 (PW-UI-010): the light writes through the night cap to the PWM.
    assert backlight["output"] == "backlight_night_capped"
    assert float(backlight["gamma_correct"]) == 1.0


def test_night_cap_writes_the_pwm():
    controls = Path(__file__).resolve().parents[1] / "esphome/orbit/controls.yaml"
    settings = yaml.load(controls.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    output = next(o for o in settings["output"] if o["id"] == "backlight_night_capped")
    assert output["platform"] == "template"
    write = output["write_action"][0]["lambda"]
    assert "id(backlight_pwm).set_level(std::min(state, cap));" in write
    assert "orbit::display.night_active()" in write
