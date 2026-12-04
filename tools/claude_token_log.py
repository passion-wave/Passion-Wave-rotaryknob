#!/usr/bin/env python3
"""Append one token-usage line from a Claude Code session transcript to a Markdown log."""
import json
import sys
from datetime import datetime
from pathlib import Path

transcript, log = Path(sys.argv[1]), Path(sys.argv[2])
seen = {}
for line in transcript.read_text().splitlines():
    try:
        d = json.loads(line)
    except ValueError:
        continue
    msg = d.get("message") or {}
    u = msg.get("usage")
    if isinstance(u, dict) and msg.get("id"):
        seen[msg["id"]] = u  # one entry per API response (streamed chunks repeat the id)

tot = {"in": 0, "cr": 0, "cw": 0, "out": 0}
for u in seen.values():
    tot["in"] += u.get("input_tokens", 0)
    tot["cr"] += u.get("cache_read_input_tokens", 0)
    tot["cw"] += u.get("cache_creation_input_tokens", 0)
    tot["out"] += u.get("output_tokens", 0)
last = list(seen.values())[-1] if seen else {}
ctx = sum(last.get(k, 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))

if not log.exists():
    log.write_text(
        "# 4.1-alpha session token log\n\n"
        "Generated every five minutes from the Claude Code session transcript\n"
        "(`message.usage` per API response). Account quota and remaining plan\n"
        "budget are not exposed to the session; check them with `/usage` in the\n"
        "client. *Context* is the prompt size of the latest request.\n\n"
        "| Time (local) | API calls | Input | Cache read | Cache write | Output | Context now |\n"
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |\n"
    )
with log.open("a") as f:
    f.write(
        f"| {datetime.now().astimezone():%Y-%m-%d %H:%M} | {len(seen)} | {tot['in']:,} | {tot['cr']:,} "
        f"| {tot['cw']:,} | {tot['out']:,} | {ctx:,} |\n"
    )
