"""Command line entrypoint. Run with the lab virtualenv from repository root."""

import argparse
import datetime as dt
import json
import os
import re
import shutil
import signal
import sys
import time
from pathlib import Path

from . import lab, suite

STATE = lab.LOCAL / "state.json"
METRICS = lab.LOCAL / "metrics.json"


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def remaining_seconds(state, limits):
    if not state.get("active"):
        return limits["seconds"]
    elapsed = (dt.datetime.now(dt.timezone.utc) -
               dt.datetime.fromisoformat(state["started_at"])).total_seconds()
    return int(limits["seconds"] - elapsed)


def set_phase(state, phase, **extra):
    worker = os.getpid() if phase in {"static", "build", "flash", "test", "soak"} else None
    state.update(phase=phase, updated_at=now(), worker_pid=worker, **extra)
    lab.write_json(STATE, state)


def build(folder, timeout):
    started = time.monotonic()
    lab.run_logged([str(lab.ROOT / "tools/hil/build.sh")], folder / "compile.log", timeout)
    if not lab.FIRMWARE.exists():
        raise lab.LabError("ESPHome reported success without a factory image")
    result = {"profile": os.environ.get("PW_HIL_PROFILE", "hil-s3.yaml"),
              "sha256": lab.sha(lab.FIRMWARE), "bytes": lab.FIRMWARE.stat().st_size,
              "seconds": round(time.monotonic() - started, 2), "log": str(folder / "compile.log")}
    lab.write_json(lab.LOCAL / "build" / "receipt.json", result)
    return result


def event(state, args, config):
    if args.event == "start":
        if state.get("active"):
            raise lab.LabError("A goal is already active. Resume its workspace or close it first")
        budget = config["limits"]["infrastructure_tokens" if args.infrastructure else "goal_tokens"]
        previous_usage = lab.LOCAL / "tokens.json"
        if previous_usage.exists():
            history = lab.LOCAL / "token-history"
            history.mkdir(exist_ok=True, mode=0o700)
            previous_usage.replace(history / (str(time.time_ns()) + ".json"))
        state.clear()
        state.update(project=config["project"], goal=args.message, started_at=now(), active=True,
                     budget_tokens=budget, iteration=0, without_improvement=0, events=[])
    if args.next:
        state["next"] = args.next
    if not state.get("active") and args.event != "start":
        raise lab.LabError("No active lab goal")
    if args.event in {"complete", "abort"}:
        state.update(active=False, finished_at=now())
    events = state.setdefault("events", [])
    events.append({"at": now(), "type": args.event, "message": args.message, "id": len(events) + 1})
    set_phase(state, args.event, reason=args.message)
    return state


def update_metrics(report, folder):
    metrics = lab.read_json(METRICS, {})
    history = metrics.setdefault("history", [])
    sample = {key: value for key, value in report.items() if key != "tests"}
    if "tests" in report:
        sample["performance"] = {
            item["case"]: {key: item[key] for key in ("render_latency_median_us", "render_fps")
                           if key in item}
            for item in report["tests"] if "render_fps" in item or "render_latency_median_us" in item
        }
    sample["report"] = str(folder / "report.json")
    history.append(sample)
    metrics["last"] = sample
    lab.write_json(METRICS, metrics)


def token_report(args):
    with args.source.open() as stream:
        message = json.load(stream)
    if message.get("method") != "thread/tokenUsage/updated":
        raise lab.LabError("Expected a thread/tokenUsage/updated notification")
    payload = message["params"]["tokenUsage"]
    total, last = payload["total"], payload["last"]
    native = {"source": "codex app-server", "thread": message["params"]["threadId"],
              "thread_cumulative": total,
              "last_input_tokens": last["inputTokens"],
              "model_context_window": payload.get("modelContextWindow")}
    if args.goal_used is not None:
        native["goal_tokens_used"] = args.goal_used
    if args.goal_budget is not None:
        native["goal_token_budget"] = args.goal_budget
    lab.write_json(lab.LOCAL / "tokens.json", native)
    return native


def camera(config, destination):
    settings = config.get("camera", {})
    device = settings.get("device")
    if not device:
        raise lab.LabError("Set the exact AVFoundation camera name in .hil/config.json")
    folder = lab.LOCAL / "optical" / dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S.%f")
    output = (destination or folder / "panel.png").resolve()
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    filters = []
    warmup = settings.get("warmup_frames", 0)
    if type(warmup) is not int or not 0 <= warmup <= 150:
        raise lab.LabError("Camera warmup_frames must be between 0 and 150")
    if warmup:
        filters.append(f"select=gte(n\\,{warmup})")
    crop = settings.get("crop")
    if crop:
        if len(crop) != 4 or any(type(value) is not int or value < 0 for value in crop):
            raise lab.LabError("Camera crop must contain width, height, x and y as integers")
        filters.append("crop=" + ":".join(map(str, crop)))
    if settings.get("rotate_180"):
        filters.extend(("hflip", "vflip"))
    command = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostdin", "-n",
               "-f", "avfoundation", "-pixel_format", "uyvy422", "-framerate", "30",
               "-video_size", settings.get("video_size", "640x480"), "-i", f"{device}:none"]
    if filters:
        command.extend(("-vf", ",".join(filters)))
    command.extend(("-frames:v", "1", "-update", "1", str(output)))
    lab.run_logged(command, folder / "camera.log", 15)
    result = {"source": "optical", "camera": device, "path": str(output), "sha256": lab.sha(output)}
    lab.write_json(folder / "report.json", result)
    return result


def screenshot(bench, destination):
    result = bench.capture(destination)
    latest = lab.LOCAL / "cockpit/passion_wave_hil.png"
    latest.parent.mkdir(exist_ok=True, mode=0o700)
    if destination.resolve() != latest:
        temporary = latest.with_suffix(".tmp")
        shutil.copyfile(destination, temporary)
        temporary.replace(latest)
    return {**result, "path": str(destination)}


def issue_if_limited(state, limits):
    if not state.get("active"):
        return
    if remaining_seconds(state, limits) <= 0:
        raise lab.LabError("Goal runtime ceiling reached")
    if state.get("iteration", 0) >= limits["iterations"]:
        raise lab.LabError("Goal build/flash/test iteration ceiling reached")
    if state.get("without_improvement", 0) >= limits["without_improvement"]:
        raise lab.LabError("Too many iterations without measurable improvement")
    usage = lab.read_json(lab.LOCAL / "tokens.json", {}).get("goal_tokens_used")
    if usage is not None and usage * 100 >= state["budget_tokens"] * 95:
        raise lab.LabError("At 95% of goal budget. Save evidence before a new implementation cycle")


def command(config, state, args, folder):
    name = args.command
    timeout = max(1, remaining_seconds(state, config["limits"]))
    if name == "cycle":
        set_phase(state, "static", phase_deadline=time.time() + 120)
        lab.run_logged(["git", "diff", "--check"], folder / "check.log", 30)
        lab.run_logged([sys.executable, "-m", "pytest", "-q", "tools/hil/test_host.py"],
                       folder / "host-test.log", 60)
    if name in {"build", "cycle"}:
        if name == "build":
            issue_if_limited(state, config["limits"])
        set_phase(state, "build", phase_deadline=time.time() + timeout)
        artifact = build(folder, timeout)
        if name == "build":
            return artifact
    if name in {"flash", "cycle"}:
        set_phase(state, "flash", phase_deadline=time.time() + 480)
        artifact = lab.flash(config, folder)
        state.update(firmware=artifact["sha256"][:12])
        if name == "flash":
            return artifact
    if name == "backup":
        return lab.backup(config)
    if name == "restore":
        return lab.restore(config, folder)
    if name == "probe":
        return lab.probe(config, folder)
    if name == "reset":
        with lab.Bench(lab.target(config), folder / "before-reset.log") as bench:
            before = bench.state()
        lab.rom(config, folder / "reset.log", "run")
        rebooted = lab.wait_firmware(config, folder / "boot.log")
        if rebooted["boot"] == before["boot"]:
            raise lab.LabError("Reset command did not change firmware boot ID")
        return rebooted
    with lab.Bench(lab.target(config), folder / "serial.log") as bench:
        if name == "state":
            return bench.state()
        if name == "logs":
            deadline = time.monotonic() + args.seconds
            pattern = re.compile(args.filter)
            with (folder / "logs.txt").open("wb") as stream:
                while time.monotonic() < deadline:
                    line = bench.serial.readline()
                    stream.write(line)
                    if pattern.search(line.decode(errors="replace").strip()):
                        print(line.decode(errors="replace").strip(), file=sys.stderr)
            return {"log": str(folder / "logs.txt")}
        if name == "screenshot":
            return screenshot(bench, args.output or folder / "screen.png")
        if name == "encoder":
            bench.request("E", args.steps)
        if name == "tap":
            bench.touch((args.x, args.y), hold=args.hold)
        if name == "swipe":
            bench.touch((args.x, args.y), (args.end_x, args.end_y))
        if name == "fixture":
            bench.request("F", args.profile * 10 + args.page)
        if name == "soak":
            if args.seconds + 2 > remaining_seconds(state, config["limits"]):
                raise lab.LabError("Soak exceeds remaining goal runtime")
            set_phase(state, "soak", phase_deadline=time.time() + args.seconds + 20)
            report = suite.soak(bench, folder, args.seconds)
        elif name in {"suite", "cycle"}:
            cases = args.case or suite.CASES
            set_phase(state, "test", phase_deadline=time.time() + 600)
            report = suite.run(bench, folder, cases, getattr(args, "record", False))
            try:
                screenshot(bench, folder / "current.png")
            except (lab.LabError, OSError) as exc:
                report["tests"].append({"case": "latest screenshot", "passed": False, "error": str(exc)})
                report["failed"] += 1
        else:
            time.sleep(0.055)
            return bench.state()
    lab.write_json(folder / "report.json", report)
    update_metrics(report, folder)
    return {**report, "report": str(folder / "report.json")}


def parser():
    cli = argparse.ArgumentParser(prog="python -m tools.hil")
    subs = cli.add_subparsers(dest="command", required=True)
    for name in ("discover", "state", "build", "flash", "reset", "probe", "backup", "restore"):
        subs.add_parser(name)
    subs.add_parser("screenshot").add_argument("--output", type=Path)
    subs.add_parser("camera").add_argument("--output", type=Path)
    subs.add_parser("encoder").add_argument("steps", type=int)
    fixture = subs.add_parser("fixture")
    fixture.add_argument("profile", type=int, choices=range(10))
    fixture.add_argument("page", type=int, choices=(0, 1, 2, 3, 4, 6, 7, 8))
    tap = subs.add_parser("tap")
    tap.add_argument("x", type=int)
    tap.add_argument("y", type=int)
    tap.add_argument("--hold", type=float, default=0.09)
    swipe = subs.add_parser("swipe")
    for coordinate in ("x", "y", "end_x", "end_y"):
        swipe.add_argument(coordinate, type=int)
    subs.add_parser("soak").add_argument("--seconds", type=int, default=1800)
    logs = subs.add_parser("logs")
    logs.add_argument("--seconds", type=int, default=10)
    logs.add_argument("--filter", default=r"(?i)error|warn|reset|panic")
    for name in ("suite", "cycle"):
        run = subs.add_parser(name)
        run.add_argument("--case", action="append", choices=suite.CASES)
        if name == "suite":
            run.add_argument("--record", action="store_true", help="Capture reference candidates")
    diff = subs.add_parser("diff")
    diff.add_argument("actual", type=Path)
    diff.add_argument("reference", type=Path)
    diff.add_argument("--output", type=Path)
    subs.add_parser("promote-references").add_argument("folder", type=Path)
    goal = subs.add_parser("goal")
    goal.add_argument("event", choices=("start", "milestone", "complete", "abort"))
    goal.add_argument("message")
    goal.add_argument("--infrastructure", action="store_true")
    goal.add_argument("--next")
    tokens = subs.add_parser("tokens")
    tokens.add_argument("source", type=Path)
    tokens.add_argument("--goal-used", type=int)
    tokens.add_argument("--goal-budget", type=int)
    return cli


def main(args):
    os.umask(0o077)
    name = args.command
    if name == "discover":
        return [lab.describe(port) for port in lab.usb_devices()]
    if name == "diff":
        return lab.compare(args.actual, args.reference, args.output)
    if name == "tokens":
        return token_report(args)
    if name == "promote-references":
        return suite.promote_references(args.folder)
    config = lab.read_json(lab.LOCAL / "config.json")
    if not config:
        raise lab.LabError("Copy tools/hil/config.example.json to .hil/config.json and bind the bench")
    if name == "camera":
        with lab.lock(lab.LOCAL / "camera.lock"):
            return camera(config, args.output)
    if name == "goal":
        with lab.lock(lab.LOCAL / "goal.lock"):
            return event(lab.read_json(STATE, {}), args, config)
    lab.target(config)
    with lab.hardware_lock(config), lab.lock(lab.LOCAL / "goal.lock"):
        state = lab.read_json(STATE, {"project": config["project"], "active": False})
        folder = lab.LOCAL / "runs" / (dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S.%f") +
                                      "-" + name)
        folder.mkdir(parents=True)
        if name == "cycle":
            try:
                issue_if_limited(state, config["limits"])
            except lab.LabError as exc:
                set_phase(state, "blocked", reason=str(exc))
                raise
            set_phase(state, "cycle", iteration=state.get("iteration", 0) + 1)
        try:
            result = command(config, state, args, folder)
        except (lab.LabError, OSError, KeyboardInterrupt) as exc:
            if name == "cycle":
                failures = state.get("without_improvement", 0) + 1
                set_phase(state, "blocked", reason=str(exc), without_improvement=failures)
            else:
                set_phase(state, "blocked", reason=str(exc))
            raise
        if name == "cycle":
            score = result["passed"]
            stagnant = result["failed"] and score <= state.get("best_passed", -1)
            state.update(best_passed=max(score, state.get("best_passed", -1)),
                         without_improvement=state.get("without_improvement", 0) + 1 if stagnant else 0)
        if name not in {"state", "logs", "encoder", "tap", "fixture", "swipe", "screenshot"}:
            set_phase(state, "failed" if result.get("failed") else "ready",
                      phase_deadline=None, last_result=str(folder), reason=None)
        return result


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: signal.raise_signal(signal.SIGINT))
    try:
        result = main(parser().parse_args())
        print(json.dumps(result, indent=2, ensure_ascii=False))
        sys.exit(int(bool(isinstance(result, dict) and result.get("failed"))))
    except (lab.LabError, OSError, ValueError, KeyboardInterrupt) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(2)
