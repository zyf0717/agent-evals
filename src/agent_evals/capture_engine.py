#!/usr/bin/env python3
"""Record native engine and Linux host telemetry until SIGTERM on the inference host."""

import argparse
from http.client import HTTPException
import json
import signal
import subprocess
import threading
import time
import urllib.request
from pathlib import Path


def read_gpu(device):
    fields = {
        "gpu_busy_pct": "gpu_busy_percent",
        "gtt_bytes": "mem_info_gtt_used",
        "vram_bytes": "mem_info_vram_used",
        "power_uw": "hwmon/hwmon*/power1_average",
        "temp_mc": "hwmon/hwmon*/temp1_input",
        "clock_hz": "hwmon/hwmon*/freq1_input",
    }
    values = {}
    for key, pattern in fields.items():
        path = next(device.glob(pattern), None)
        if path:
            try:
                values[key] = int(path.read_text())
            except (ValueError, OSError):
                continue
    return values


def fetch(endpoint, path):
    with urllib.request.urlopen(endpoint + path, timeout=2) as response:
        return response.read().decode()


JOURNALS = {
    "crucible": (r"^(crucible_[a-z_]+ |watchdog:|The engine stopped|HIP error |"
                 r".*: Main process exited|.*: Scheduled restart job)"),
    "halogen": r"^serve_api: .* tok in ",
    "gufo": r"\[http\] request=\S+ event=\S+ method=POST path=/v1/chat/completions|\[cache\] schema=",
}
SNAPSHOTS = {
    "crucible": {"identity": "/v1/identity", "pool": "/v1/crucible/kv-pool"},
    "gufo": {"props": "/props"},
    "halogen": {"cache": "/cache"},
    "basalt": {},
}


def snapshot(args, stage):
    paths = {"health": "/health", "models": "/v1/models", "metrics": "/metrics", **SNAPSHOTS[args.engine]}
    for name, path in paths.items():
        suffix = "prom" if name == "metrics" and args.engine != "basalt" else "json"
        try:
            value = fetch(args.endpoint, path)
        except (OSError, HTTPException) as exc:
            value = json.dumps({"error": str(exc)})
            suffix = "error.json"
        (args.directory / f"{name}-{stage}.{suffix}").write_text(value + "\n")


def sample(args):
    values = {"at": time.time(), **read_gpu(args.device)}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in ("MemAvailable", "SwapFree", "SwapTotal"):
            values[key + "_kib"] = int(value.split()[0])
    pressure = Path("/proc/pressure/memory")
    if pressure.is_file():
        values["memory_psi"] = pressure.read_text().strip()
    try:
        metrics = fetch(args.endpoint, "/metrics")
        if args.engine == "basalt":
            # The rolling requests list can overlap multiple samples. Keep IDs and server start time.
            data = json.loads(metrics)
            if not isinstance(data, dict) or "started" not in data or not isinstance(data.get("requests"), list):
                raise ValueError("missing Basalt instance or request history")
            keys = ("started", "live", "totals", "requests", "hardware", "conversation")
            values["metrics"] = {k: data[k] for k in keys if k in data}
        else:
            counters = {}
            for line in metrics.splitlines():
                if line and not line.startswith("#"):
                    key, number = line.rsplit(None, 1)
                    counters[key] = float(number)
            if not counters:
                raise ValueError("no Prometheus samples")
            values["values"] = counters
    except (OSError, HTTPException, ValueError) as exc:
        values["metrics_error"] = str(exc)
    return values


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new private output directory")
    parser.add_argument("--engine", choices=SNAPSHOTS, required=True)
    parser.add_argument("--unit", help="inference host user service, required for native journal events")
    parser.add_argument("--endpoint", default="http://127.0.0.1:1234")
    parser.add_argument("--device", type=Path, default=Path("/sys/class/drm/card1/device"))
    parser.add_argument("--since", default="now", help="journalctl start time")
    args = parser.parse_args(argv)
    args.endpoint = args.endpoint.rstrip("/")
    if args.engine in JOURNALS and not args.unit:
        parser.error("--unit is required for " + args.engine)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    directory = args.directory
    directory.mkdir(mode=0o700, parents=True)
    interval = 0.5 if args.engine == "halogen" else 2
    with (directory / f"{args.engine}-samples.jsonl").open("x") as samples:
        journal = None
        if args.engine in JOURNALS:
            command = [
                "journalctl", "--user", "-u", args.unit, "--since", args.since, "--follow",
                "--no-pager", "-o", "json", "--output-fields=MESSAGE,_SYSTEMD_INVOCATION_ID",
                "--grep=" + JOURNALS[args.engine],
            ]
            with (directory / f"{args.engine}.jsonl").open("x") as events:
                journal = subprocess.Popen(command, stdout=events)
        try:
            snapshot(args, "before")
            while True:
                # Take a final sample after stop for Basalt's last requests and
                # to bracket the end of the Halogen counter timeline.
                finished = stop.is_set()
                start = time.monotonic()
                if journal and journal.poll() is not None:
                    raise RuntimeError(f"journalctl exited with {journal.returncode}")
                print(json.dumps(sample(args)), file=samples, flush=True)
                if finished:
                    break
                stop.wait(max(0, interval - (time.monotonic() - start)))
            snapshot(args, "after")
        finally:
            if journal:
                journal.terminate()
                journal.wait()


if __name__ == "__main__":
    main()
