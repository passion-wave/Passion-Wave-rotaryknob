"""Model-free heartbeat and notification pump for a workspace state directory."""

import argparse
import datetime as dt
import ipaddress
import json
import os
import re
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit


def load(directory, name):
    path = directory / name
    return json.loads(path.read_text()) if path.exists() else {}


def save(directory, name, data):
    temporary = directory / f".{name}.tmp"
    temporary.write_text(json.dumps(data, ensure_ascii=False))
    temporary.replace(directory / name)


def timestamp(value):
    return dt.datetime.fromisoformat(value).timestamp()


def process_missing(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


def status(directory, config, previous, now, usb):
    state = load(directory, "state.json")
    metrics = load(directory, "metrics.json")
    tokens = load(directory, "tokens.json")
    active = state.get("active", False)
    start = state.get("started_at")
    prior = previous if start == previous.get("started_at") else {}
    runtime = max(0, int(now - timestamp(start))) if start else 0
    phase = state.get("phase", "idle")
    deadline = state.get("phase_deadline")
    timed_out = active and deadline and now > deadline and phase in {"build", "flash", "test", "soak"}
    worker_missing = active and process_missing(state.get("worker_pid"))
    runtime_limited = active and runtime >= config["limits"]["seconds"]
    event_list = [(item["type"], item["message"]) for item in state.get("events", [])
                  if item["id"] > prior.get("event_id", 0)]
    if active and usb is False and prior.get("usb") is not False and phase != "flash":
        event_list.append(("usb", "USB-Verbindung zum Prüfgerät fehlt"))
    reported_usb = prior.get("usb") if phase == "flash" else usb
    if timed_out and not prior.get("timed_out"):
        event_list.append(("blocked", f"Zeitlimit für Phase {phase} überschritten"))
    if worker_missing and not prior.get("worker_missing"):
        event_list.append(("blocked", f"Prüfprozess für Phase {phase} ist ausgefallen"))
    if runtime_limited and not prior.get("runtime_limited"):
        event_list.append(("blocked", "Laufzeitbudget erreicht"))
    if active and phase in {"failed", "blocked"} and state.get("updated_at") != prior.get("updated_at"):
        event_list.append((phase, state.get("reason") or "Prüflauf fehlgeschlagen"))
    used = tokens.get("goal_tokens_used")
    budget = tokens.get("goal_token_budget", state.get("budget_tokens"))
    percent = used * 100 / budget if used is not None and budget else None
    warning = prior.get("warning", 0)
    if active and percent is not None:
        reached = [threshold for threshold in (70, 85, 95) if warning < threshold <= percent]
        if reached:
            warning = max(reached)
            event_list.append(("budget", f"Tokenbudget bei {percent:.0f} % (Schwelle {warning} %)"))
    last_status = prior.get("last_status", timestamp(start) if start else now)
    if active and now - last_status >= config["monitor"].get("status_every_seconds", 1800):
        last_status = now
        event_list.append(("status", "Zwischenstand"))
    last = metrics.get("last", {})
    payload = {
        "project": config["project"], "goal": state.get("goal", ""), "phase": phase,
        "active": active, "iteration": state.get("iteration", 0), "elapsed_seconds": runtime,
        "tokens": used, "budget": budget, "remaining_tokens": max(0, budget - used) if
        used is not None and budget is not None else None,
        "passed": last.get("passed"), "failed": last.get("failed"), "usb": usb,
        "firmware": last.get("firmware", state.get("firmware")),
        "performance": {"heap_bytes": last.get("heap_bytes", last.get("min_heap_bytes")),
                        **last.get("performance", {}).get("encoder", {}),
                        **last.get("performance", {}).get("animation", {})},
        "trend": [sample.get("performance") for sample in metrics.get("history", [])[-5:]],
        "screenshot": (directory / "cockpit/passion_wave_hil.png").is_file(), "heartbeat": int(now),
        "blocker": state.get("reason") if phase in {"blocked", "abort"} else None,
        "next": state.get("next"), "notification": None,
    }
    if event_list:
        summary = " · ".join(message for _, message in event_list)
        counts = f"{last.get('passed', '–')}/{last.get('failed', '–')} Tests OK/Fehler"
        allowance = f"{used}/{budget} Tokens" if used is not None else "Tokenstand fehlt"
        payload["notification"] = {
            "title": f"{config['project']} · Prüfstand",
            "message": f"{summary[:180]} · {payload['goal'][:50]} · {phase} #{payload['iteration']}"
                       f" · {runtime // 60} min · {counts} · {allowance}",
            "tag": "pw-hil-status" if all(kind == "status" for kind, _ in event_list) else
                   f"pw-hil-{event_list[-1][0]}",
        }
    cursor = {"started_at": start, "event_id": max([item["id"] for item in state.get("events", [])],
                                                  default=0),
              "last_status": last_status, "usb": reported_usb, "warning": warning,
              "updated_at": state.get("updated_at"), "timed_out": bool(timed_out),
              "runtime_limited": runtime_limited, "worker_missing": worker_missing}
    return payload, cursor


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def post(url, payload):
    target = urlsplit(url)
    if target.scheme not in {"http", "https"} or not target.hostname or target.username or (
        target.query or target.fragment or not re.fullmatch(r"/api/webhook/[\w-]{30,}", target.path)
    ):
        raise ValueError("Invalid local HA webhook configuration")
    addresses = socket.getaddrinfo(target.hostname, target.port or 443, type=socket.SOCK_STREAM)
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not (ip.is_loopback or (ip.version == 4 and any(ip in prefix for prefix in (
            ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("172.16.0.0/12"),
            ipaddress.ip_network("192.168.0.0/16")
        ))) or (ip.version == 6 and ip in ipaddress.ip_network("fc00::/7"))):
            raise ValueError("Webhook host must be on loopback or a private LAN")
    request = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                    headers={"Content-Type": "application/json"}, method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=8) as response:
        return response.status


def watch(directory, *, adapter, once=False):
    from .lab import lock

    with lock(directory / "monitor.lock"):
        while True:
            config = load(directory, "config.json")
            # An adapter may report None when its project has no attached hardware.
            usb = adapter(config)
            now = time.time()
            previous = load(directory, "watchdog-cursor.json")
            payload, cursor = status(directory, config, previous, now, usb)
            save(directory, "watchdog.json", payload)
            endpoint = config["monitor"].get("webhook")
            try:
                if endpoint:
                    code = post(endpoint, payload)
                    save(directory, "watchdog-transport.json", {"heartbeat": int(now), "http": code})
                save(directory, "watchdog-cursor.json", cursor)
            except (OSError, ValueError, urllib.error.URLError) as exc:
                # The endpoint and user-controlled URL never enter logs.
                save(directory, "watchdog-transport.json", {
                    "heartbeat": int(now), "error": type(exc).__name__})
                if once:
                    raise SystemExit(2) from None
            if once:
                return
            time.sleep(max(0, 60 - (time.time() - now)))


def pw_usb(config):
    from .lab import LabError, target

    try:
        target(config)
    except LabError:
        return False
    return True


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser()
    cli.add_argument("--once", action="store_true")
    cli.add_argument("--directory", type=Path, default=Path(".hil"))
    args = cli.parse_args()
    watch(args.directory, adapter=pw_usb, once=args.once)
