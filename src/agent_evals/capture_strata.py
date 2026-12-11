"""Save Strata native telemetry while running a Harbor wave."""

import argparse
import gzip
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.request import urlopen


def fetch(endpoint, path):
    with urlopen(endpoint.rstrip("/") + path, timeout=4) as response:
        return json.load(response)


def save(run, name, value):
    with (run / name).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")


def capture(run, endpoint, command, engine_log=None):
    before = fetch(endpoint, "/metrics?requests=all")
    initial = fetch(endpoint, "/v1/telemetry")
    initial["captured_at"] = time.time()
    sequence = initial["activity"]["last_seq"]
    seen = {row["id"] for row in before["requests"]}
    with ((run / "native-events.jsonl").open("x", encoding="utf-8", buffering=1) as events,
          (run / "native-requests.jsonl").open("x", encoding="utf-8", buffering=1) as requests,
          gzip.open(run / "native-samples.jsonl.gz", "xt", encoding="utf-8") as samples,
          (run / "runner.log").open("x", encoding="utf-8") as log):
        save(run, "telemetry-before.json", initial)
        save(run, "metrics-before.json", before)
        engine_offset = engine_log.stat().st_size if engine_log else None
        final_telemetry = final_metrics = None
        with subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT) as wave:
            while True:
                finished = wave.poll() is not None
                try:
                    snapshot = fetch(endpoint, "/v1/telemetry")
                    sampled_at = time.time()
                    if snapshot["instance"]["id"] != initial["instance"]["id"]:
                        raise RuntimeError("Strata restarted during capture")
                    activity = snapshot["activity"]
                    for event in activity["events"]:
                        if event["seq"] > sequence:
                            sequence = event["seq"]
                            events.write(json.dumps(event) + "\n")
                    metrics = fetch(endpoint, "/metrics")
                    for row in metrics["requests"]:
                        if row["id"] not in seen:
                            requests.write(json.dumps(row) + "\n")
                            seen.add(row["id"])
                    samples.write(json.dumps({
                        "sample_at": sampled_at, "last_seq": activity["last_seq"],
                        "work": snapshot["work"], "instance": snapshot["instance"]["id"],
                    }) + "\n")
                    samples.flush()
                    if finished:
                        snapshot["captured_at"] = sampled_at
                        final_telemetry, final_metrics = snapshot, metrics
                except (OSError, ValueError, RuntimeError) as error:
                    print(f"Strata telemetry: {error}", file=sys.stderr, flush=True)
                if finished:
                    break
                time.sleep(0.5)
        if engine_log:
            with engine_log.open("rb") as source, (run / "strata-engine.log").open("xb") as output:
                source.seek(engine_offset)
                shutil.copyfileobj(source, output)
        if final_telemetry is not None:
            save(run, "telemetry-after.json", final_telemetry)
            save(run, "metrics-after.json", final_metrics)
        return wave.returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, usage="%(prog)s [options] RUN_DIR -- COMMAND [ARG ...]")
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--endpoint", required=True, help="Strata HTTP root URL without /v1")
    parser.add_argument("--engine-log", type=Path, help="optionally copy the appended engine log")
    options = list(sys.argv[1:] if argv is None else argv)
    separator = options.index("--") if "--" in options else len(options)
    args = parser.parse_args(options[:separator])
    command = options[separator + 1:]
    if not command:
        parser.error("specify a wave command after --")
    try:
        return capture(args.run_dir, args.endpoint, command, args.engine_log)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
