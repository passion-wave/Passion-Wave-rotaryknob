"""Orbit runtime and display assertions driven through the USB adapter."""

import hashlib
import json
import shutil
import statistics
import time
from pathlib import Path

from PIL import Image, ImageChops

from .lab import LabError, LOCAL, compare, read_json, write_json

WEATHER, LIGHT, MEDIA, TIME, MORE = range(5)
STANDBY, MENU, PROFILES, AVATARS = 6, 7, 8, 9
REFERENCES = LOCAL / "references"
GOLDEN = Path(__file__).with_name("reference-rgb565.json")
PAGE_GOLDEN = Path(__file__).with_name("reference-pages-rgb565.json")
FEATURE_GOLDEN = Path(__file__).with_name("reference-buddy-media-rgb565.json")
CASES = ("encoder", "touch", "swipe", "long-press", "standby", "animation", "pages", "render",
         "buddy-avatars", "media-picker")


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


def show_first_forecast_slice(bench):
    for _ in range((-bench.state()["day"]) % 3):
        bench.touch((180, 186))
    require(bench.state()["day"] == 0, "Weather reference requires the first forecast slice")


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


def pages(bench, folder, record, profile=4):
    """Exercise the visible routes and controls on the real LVGL instance."""
    output = folder / "pages"
    screens = {}

    def capture(name):
        time.sleep(0.65)
        screens[name] = {**bench.capture(output / f"{name}.png"), "state": bench.state()}

    def open_from(parent, point, page, modal=False):
        at(bench, parent, profile)
        time.sleep(0.45)
        if parent == WEATHER:
            show_first_forecast_slice(bench)
        bench.touch(point)
        return wait_state(bench, lambda state: state["page"] == page and state["modal"] == modal,
                          f"Route from Orbit {parent} to {page} did not open")

    def back():
        bench.touch((180, 95), (180, 242))
        wait_state(bench, lambda state: state["page"] >= 20 and not state["modal"],
                   "Swipe down did not return to Orbit")
        # The release can still dispatch a legacy LVGL gesture after the
        # early swipe handler has switched away from the original page.
        time.sleep(0.5)

    radar = open_from(MORE, (110, 125), 8)
    capture("radar")
    steps = 1 if radar["radar_zoom"] < 2 else -1
    bench.request("E", steps)
    wait_state(bench, lambda s: s["radar_zoom"] == radar["radar_zoom"] + steps, "Radar zoom failed")
    bench.request("E", -steps)
    wait_state(bench, lambda s: s["radar_zoom"] == radar["radar_zoom"], "Radar zoom did not restore")
    back()

    photo = open_from(MORE, (250, 125), 9)
    capture("photos")
    bench.touch((310, 180))
    wait_state(bench, lambda s: s["photo_index"] == (photo["photo_index"] + 1) % 3,
               "Photo next failed")
    bench.touch((49, 180))
    wait_state(bench, lambda s: s["photo_index"] == photo["photo_index"], "Photo previous failed")
    back()

    open_from(MORE, (110, 207), 10)
    capture("floorplan")
    back()
    open_from(MORE, (250, 207), 5)
    capture("system")
    bench.touch((82, 100))
    wait_state(bench, lambda s: s["page"] == 20, "System home did not return to Weather")

    alarm = open_from(TIME, (245, 278), 12)
    capture("alarm")
    bench.touch((180, 294))
    wait_state(bench, lambda s: s["alarm_enabled"] != alarm["alarm_enabled"], "Alarm toggle failed")
    bench.touch((180, 294))
    wait_state(bench, lambda s: s["alarm_enabled"] == alarm["alarm_enabled"], "Alarm did not restore")
    back()

    for fixture, name, page, parent in ((0, "timer-editor", 11, TIME),
                                        (1, "media-cover", 6, MEDIA),
                                        (2, "photo-standby", 7, WEATHER)):
        at(bench, parent, profile)
        bench.request("A", fixture)
        wait_state(bench, lambda s: s["page"] == page, f"{name} did not open")
        capture(name)
        back()

    modals = [
        ("weather-details", WEATHER, (255, 292), (234, 320)),
        ("media-details", MEDIA, (255, 282), (180, 279)),
    ]
    if profile < 8:
        modals.extend((
            ("light-scenes", LIGHT, (274, 258), (250, 57)),
            ("media-library", MEDIA, (105, 282), (271, 57)),
        ))
    for name, parent, point, close in modals:
        open_from(parent, point, 20 + parent, modal=True)
        capture(name)
        bench.touch(close)
        wait_state(bench, lambda s: s["page"] == 20 + parent and not s["modal"],
                   f"{name} did not close on the original page")

    at(bench, LIGHT, profile)
    time.sleep(0.45)
    bench.touch((213, 296))
    wait_state(bench, lambda s: s["kelvin"], "Light did not enter Kelvin mode")
    capture("light-kelvin")
    bench.touch((147, 296))
    wait_state(bench, lambda s: not s["kelvin"], "Light did not return to brightness")

    timer = at(bench, TIME, profile)
    require(not timer["timer_running"], "Timer fixture must start idle")
    time.sleep(0.45)
    bench.touch((180, 236))
    wait_state(bench, lambda s: s["timer_running"], "Timer did not start")
    bench.touch((113, 278))
    wait_state(bench, lambda s: not s["timer_running"], "Timer reset did not stop countdown")

    if profile < 8:
        playing = at(bench, MEDIA, profile)["playing"]
        time.sleep(0.45)
        bench.touch((180, 212))
        wait_state(bench, lambda s: s["playing"] != playing, "Media play/pause did not change")
        bench.touch((180, 212))
        wait_state(bench, lambda s: s["playing"] == playing, "Media play/pause did not restore")

    at(bench, MORE, 8)
    time.sleep(0.45)
    bench.touch((180, 284))
    wait_state(bench, lambda s: s["orbit"] == TIME, "Buddy shortcut should open Timer")

    write_json(output / "screens.json", screens)
    if not record and profile == 4 and PAGE_GOLDEN.is_file():
        expected = read_json(PAGE_GOLDEN)
        actual = {name: frame["sha256_rgb565"] for name, frame in screens.items()}
        changed = sorted(name for name in actual.keys() | expected.keys()
                         if actual.get(name) != expected.get(name))
        if changed:
            write_json(output / "differences.json", {
                name: {"expected": expected.get(name), "actual": actual.get(name)}
                for name in changed
            })
            raise LabError(f"Auxiliary screenshots differ: {', '.join(changed)}")
    warm = encoder(bench, folder, record)
    latency = warm["render_latency_median_us"]
    require(latency <= 120000, f"Median encoder render latency after utility navigation: {latency} µs")
    return {"screens": len(screens), "warm_encoder_median_us": latency}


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
        at(bench, page, profile)
        if page == WEATHER:
            show_first_forecast_slice(bench)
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


def check_feature_frames(case, frames, folder, record):
    expected = read_json(FEATURE_GOLDEN, {}).get(case)
    if record or expected is None:
        return
    changed = {name for name in frames.keys() | expected.keys()
               if frames.get(name) != expected.get(name)}
    if case == "buddy-avatars":
        # LVGL's scaled alpha blend can round a few pixels differently when
        # display-refresh tiles split the portraits at different positions.
        for name in changed & {"picker-night", "picker-day"} & frames.keys():
            path = FEATURE_GOLDEN.with_name(f"reference-buddy-{name}.png")
            with Image.open(path) as reference, Image.open(folder / f"{name}.png") as actual:
                delta = ImageChops.difference(reference, actual)
                peak = max(high for _, high in delta.getextrema())
                pixels = sum(pixel != (0, 0, 0) for pixel in delta.get_flattened_data())
                if peak <= 9 and pixels <= 32:
                    changed.remove(name)
    if changed:
        write_json(folder / "differences.json", {name: {
            "expected": expected.get(name), "actual": frames.get(name),
        } for name in sorted(changed)})
        raise LabError(f"{case} screenshots differ: {', '.join(sorted(changed))}")


def buddy_avatars(bench, folder, record):
    points = ((123, 133), (237, 133), (123, 226), (237, 226))
    start = at(bench, WEATHER, 8)
    original = start["avatar"]
    frames = {}

    def open_avatars():
        bench.touch((114, 152))
        wait_state(bench, lambda s: s["orbit"] == AVATARS and s["page"] == 27,
                   "Buddy avatar grid did not open")
        time.sleep(0.35)

    def choose(index):
        bench.touch(points[index])
        wait_state(bench, lambda s: s["avatar"] == index and s["orbit"] == WEATHER,
                   f"Avatar {index} did not return to Weather")
        time.sleep(0.65)

    try:
        time.sleep(0.4)
        open_avatars()
        frames["picker-night"] = bench.capture(folder / "picker-night.png")["sha256_rgb565"]
        bench.touch((180, 304))
        wait_state(bench, lambda s: s["orbit"] == WEATHER and s["avatar"] == original,
                   "Back changed the chosen avatar")
        for index in range(len(points)):
            open_avatars()
            choose(index)
            path = folder / f"avatar-{index}.png"
            bench.capture(path)
            # Keep the complete screenshot for review and compare the avatar
            # card independently of antialiasing on the live weather icon.
            with Image.open(path) as image:
                portrait = image.crop((63, 94, 167, 240))
                frames[f"avatar-{index}"] = hashlib.sha256(portrait.tobytes()).hexdigest()
        require(len(set(frames.values())) == 5, "Avatar choices did not produce different frames")
        require(at(bench, WEATHER, 9)["avatar"] == 3, "Day and night lost the common avatar")
        time.sleep(0.4)
        open_avatars()
        frames["picker-day"] = bench.capture(folder / "picker-day.png")["sha256_rgb565"]
        choose(original)
        at(bench, WEATHER, 4)
        bench.touch((114, 152))
        require(bench.state()["orbit"] != AVATARS, "Adult profile exposed Buddy avatars")
    finally:
        at(bench, WEATHER, 8)
        if bench.state()["avatar"] != original:
            time.sleep(0.4)
            open_avatars()
            choose(original)
        at(bench, WEATHER)
    check_feature_frames("buddy-avatars", frames, folder, record)
    return {"screens": frames}


def media_picker(bench, folder, record):
    screens = {}

    def capture(name):
        time.sleep(0.3)
        screens[name] = bench.capture(folder / f"{name}.png")["sha256_rgb565"]

    def tab(index):
        bench.touch((89 + 60 * index, 107))
        wait_state(bench, lambda s: s["modal"] and s["picker_tab"] == index, f"Tab {index} did not open")

    try:
        start = at(bench, MEDIA)
        bench.request("M", 0)
        time.sleep(0.45)
        before = bench.state()
        bench.touch((106, 282))
        wait_state(bench, lambda s: s["modal"] and s["picker_tab"] == 0, "Picker did not open at current playlist")
        capture("tracks")
        transition_frames = bench.state()["frames"] - before["frames"]
        require(transition_frames >= 3, "Opening did not produce three rendered refreshes")
        for index, name in ((1, "playlists"), (2, "radio"), (3, "podcasts")):
            tab(index)
            capture(name)
        tab(2)
        for _ in range(10):
            bench.touch((180, 280), (180, 147))
            time.sleep(0.75)
            if bench.state()["picker_window"] > 0:
                break
        advanced = bench.state()["picker_window"]
        require(advanced > 0, "Touch did not reach cached radio entries past row 16")
        for _ in range(10):
            bench.touch((180, 147), (180, 280))
            time.sleep(0.75)
            if bench.state()["picker_window"] < advanced:
                break
        require(bench.state()["picker_window"] < advanced, "Touch could not scroll back across the window")
        tab(1)
        bench.request("E", 17)
        wait_state(bench, lambda s: s["picker_window"] > 0, "Encoder could not browse past row 16")
        tab(3)
        time.sleep(0.25)
        bench.touch((142, 154))
        wait_state(bench, lambda s: s["picker_pending"] == 0, "Selecting a podcast did not enter the pending state")
        capture("pending")
        bench.touch((180, 212))
        bench.request("E", 2)
        pending = bench.state()
        require(pending["picker_pending"] == 0 and pending["volume"] == start["volume"],
                "Input escaped the pending selection")
        bench.request("M", 3)
        wait_state(bench, lambda s: s["modal"] and s["picker_pending"] == -1, "Timeout did not restore the browsing state")
        capture("timeout")
        bench.touch((142, 154))
        wait_state(bench, lambda s: s["picker_pending"] == 0, "Retry did not start")
        bench.request("M", 1)
        wait_state(bench, lambda s: not s["modal"] and s["orbit"] == MEDIA,
                   "Bridge acceptance did not return to Media", seconds=4)
        bench.request("M", 2)
        bench.touch((106, 282))
        wait_state(bench, lambda s: s["modal"] and s["picker_tab"] == 1, "Empty library did not default to playlists")
        capture("empty")
        bench.touch((31, 180))
        wait_state(bench, lambda s: not s["modal"] and s["orbit"] == MEDIA, "Outside tap did not dismiss the picker")
        for profile in (8, 9):
            at(bench, MEDIA, profile)
            bench.touch((106, 282))
            wait_state(bench, lambda s: s["modal"] and s["picker_tab"] == 1,
                       "Buddy did not open the shared media picker")
            bench.touch((31, 180))
            wait_state(bench, lambda s: not s["modal"] and s["orbit"] == MEDIA,
                       "Buddy did not return to the media page")
    finally:
        at(bench, WEATHER)
        bench.request("M", 4)
    check_feature_frames("media-picker", screens, folder, record)
    return {"screens": screens, "opening_refreshes": transition_frames}


def run(bench, folder, selected, record):
    checks = {"encoder": encoder, "touch": touch, "swipe": swipe, "long-press": long_press,
              "standby": standby, "animation": animation, "pages": pages, "render": render,
              "buddy-avatars": buddy_avatars, "media-picker": media_picker}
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
