"""Orbit runtime and display assertions driven through the USB adapter."""

import json
import shutil
import statistics
import time
from pathlib import Path

from PIL import Image

from .lab import LabError, LOCAL, compare, read_json, write_json

WEATHER, LIGHT, MEDIA, TIME, MORE = range(5)
STANDBY, MENU, PROFILES = 6, 7, 8
REFERENCES = LOCAL / "references"
GOLDEN = Path(__file__).with_name("reference-rgb565.json")
CASES = ("encoder", "touch", "swipe", "long-press", "standby", "animation", "render")


def require(ok, why):
    if not ok:
        raise LabError(why)


def at(bench, page, profile=4):
    bench.request("F", profile * 10 + page)
    benchmark = bench.state()
    require(benchmark["orbit"] == page and benchmark["profile"] == profile, benchmark)
    return benchmark


def wait_state(bench, check, message, seconds=2):
    stop = time.monotonic() + seconds
    while time.monotonic() < stop:
        actual = bench.state()
        if check(actual):
            return actual
        time.sleep(0.025)
    raise LabError(f"{message}. Last state {actual}")


def encoder(bench, _folder, _record):
    start = at(bench, LIGHT)
    time.sleep(0.4)
    latencies = []
    for steps in (2, -2, 1, -1):
        previous = bench.state()
        bench.request("E", steps)
        after = wait_state(bench, lambda s: s["inputs"] > previous["inputs"] and (
            (s["brightness"] - previous["brightness"]) * steps > 0 and s["render_us"] > 0
        ), "Missing encoder update or painted response")
        latencies.append(after["render_us"])
    require(start["pcnt_ready"], "Hardware PCNT initialization failed")
    return {"render_latency_us": latencies,
            "render_latency_median_us": statistics.median(latencies)}


def touch(bench, _folder, _record):
    at(bench, WEATHER)
    time.sleep(0.4)
    before = bench.state()
    bench.touch((180, 186))
    return wait_state(bench, lambda s: s["day"] == (before["day"] + 1) % 3,
                      "Weather tap did not change the day")


def swipe(bench, _folder, _record):
    at(bench, WEATHER)
    time.sleep(0.4)
    bench.touch((272, 184), (88, 184))
    after = wait_state(bench, lambda s: s["orbit"] == MORE, "Swipe did not navigate to More")
    bench.touch((88, 184), (272, 184))
    return wait_state(bench, lambda s: s["orbit"] == WEATHER,
                      f"Reverse swipe did not return from page {after['orbit']}")


def long_press(bench, _folder, _record):
    at(bench, LIGHT)
    time.sleep(0.4)
    bench.touch((180, 181), hold=0.72)
    return wait_state(bench, lambda s: s["orbit"] == MENU, "Hold did not open the Orbit menu")


def standby(bench, folder, _record):
    at(bench, WEATHER)
    at(bench, MENU)
    time.sleep(0.42)
    bench.touch((180, 181), hold=0.72)
    wait_state(bench, lambda s: s["orbit"] == STANDBY, "Menu hold did not show standby")
    time.sleep(0.55)
    output = folder / "standby.png"
    frame = bench.capture(output)
    with Image.open(output) as image:
        channel_spans = [high - low for low, high in image.convert("RGB").getextrema()]
    require(max(channel_spans) >= 32, "Standby surface contains no visible clock or decoration")
    bench.touch((180, 180))
    wait_state(bench, lambda s: s["orbit"] == WEATHER, "Tap did not return from standby")
    return frame


def animation(bench, folder, _record):
    at(bench, WEATHER, 5)
    time.sleep(0.5)
    start = bench.state()
    bench.request("F", 5 * 10 + LIGHT)
    time.sleep(0.32)
    end = bench.state()
    frames = end["frames"] - start["frames"]
    require(frames >= 2, "Page transition rendered fewer than two refreshes")
    bench.capture(folder / "transition-end.png")
    return {"rendered_refreshes": frames, "elapsed_ms": end["ms"] - start["ms"],
            "render_fps": frames * 1000 / (end["ms"] - start["ms"])}


def render(bench, folder, record):
    scenes = [
        (f"{profile}-{page}", profile, page, False)
        for profile in range(10)
        for page in (WEATHER, LIGHT, MEDIA, TIME, MORE, STANDBY, MENU, PROFILES)
    ]
    scenes += [("precision-night-long-title", 4, MEDIA, True)]
    manifest = {}
    discrepancies = []
    expected = read_json(GOLDEN) or read_json(REFERENCES / "frames.json", {})
    for name, profile, page, long_title in scenes:
        state = at(bench, page, profile)
        if page == WEATHER:
            # Capture the same forecast slice regardless of preceding input tests.
            for _ in range((-state["day"]) % 3):
                bench.touch((180, 186))
            require(bench.state()["day"] == 0, "Weather reference requires the first forecast slice")
        if long_title:
            bench.request("L")
        # Give the animation and queued LVGL flushes time to finish.
        time.sleep(0.9)
        image = folder / f"{name}.png"
        result = bench.capture(image)
        manifest[name] = result["sha256_rgb565"]
        if record or manifest[name] == expected.get(name):
            continue
        reference = REFERENCES / image.name
        difference = {"scene": name, "expected_sha256": expected.get(name),
                      "actual_sha256": manifest[name]}
        if reference.is_file():
            difference.update(compare(image, reference, folder / "diff" / image.name))
        discrepancies.append(difference)
    write_json(folder / "frames.json", manifest)
    if discrepancies:
        write_json(folder / "differences.json", discrepancies)
        raise LabError(f"{len(discrepancies)} image checks failed ({folder / 'differences.json'})")
    return {"frames": len(manifest), "unique_frames": len(set(manifest.values())),
            "reference_candidate": bool(record)}


def run(bench, folder, selected, record):
    checks = {"encoder": encoder, "touch": touch, "swipe": swipe, "long-press": long_press,
              "standby": standby, "animation": animation, "render": render}
    start = bench.state()
    results = []
    for case in selected:
        before = time.monotonic()
        try:
            result = checks[case](bench, folder, record)
        except (LabError, OSError) as error:
            result = {"error": str(error)}
        passed = "error" not in result
        results.append({"case": case, "passed": passed,
                        "seconds": round(time.monotonic() - before, 3), **result})
    try:
        end = bench.state()
        unexpected_restarts = int(start["boot"] != end["boot"] or start["ms"] > end["ms"])
        if unexpected_restarts:
            results.append({"case": "boot continuity", "passed": False})
    except (LabError, OSError) as error:
        end = {"heap": None, "heap_min": None, "psram": None}
        unexpected_restarts = None
        results.append({"case": "boot continuity", "passed": False, "error": str(error)})
    return {"tests": results, "passed": sum(item["passed"] for item in results),
            "failed": sum(not item["passed"] for item in results),
            "heap_bytes": end["heap"], "min_heap_bytes": end["heap_min"],
            "psram_bytes": end["psram"], "unexpected_restarts": unexpected_restarts}


def promote_references(folder):
    frames = read_json(folder / "frames.json", {})
    report = read_json(folder / "report.json", {})
    require(not report.get("failed", 1) and len(frames) == 81 and (folder / "review.json").is_file(),
            "Promoting references requires a successful capture and review.json")
    require(not REFERENCES.exists(), "Reference set already exists. Archive it before replacing it")
    REFERENCES.mkdir(mode=0o700)
    for name in frames:
        safe_name = f"{name}.png"
        require("/" not in safe_name and (folder / safe_name).is_file(), "Invalid frame in manifest")
        shutil.copyfile(folder / safe_name, REFERENCES / safe_name)
    for filename in ("frames.json", "review.json"):
        shutil.copyfile(folder / filename, REFERENCES / filename)
    return {"frames": len(frames)}


def soak(bench, folder, duration):
    start = bench.state()
    begin = time.monotonic()
    stop = begin + duration
    previous = start
    errors = 0
    resets = 0
    sample_count = 0
    consecutive_errors = 0
    with (folder / "soak.jsonl").open("w", buffering=1) as log:
        while True:
            try:
                current = bench.state()
                resets += int(current["boot"] != previous["boot"] or current["ms"] < previous["ms"])
                previous = current
                log.write(json.dumps(current) + "\n")
                sample_count += 1
                consecutive_errors = 0
            except (LabError, OSError) as exc:
                errors += 1
                consecutive_errors += 1
                log.write(json.dumps({"error": str(exc)}) + "\n")
            if resets or consecutive_errors >= 3 or time.monotonic() >= stop:
                break
            time.sleep(min(10, stop - time.monotonic()))
    passed = not errors and not resets
    return {"seconds": round(time.monotonic() - begin, 2), "samples": sample_count,
            "errors": errors, "unexpected_restarts": resets, "min_heap_bytes": previous["heap_min"],
            "psram_bytes": previous["psram"], "passed": int(passed), "failed": int(not passed)}
