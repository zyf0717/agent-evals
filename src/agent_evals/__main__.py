"""Run the agent-evals tools by name."""

import argparse
from importlib import import_module
import sys


COMMANDS = {
    "aggregate-hard51": "summarize HARD-51 attempts",
    "build-manifest": "build a run manifest",
    "capture-engine": "record host and engine telemetry on the inference host",
    "capture-strata": "save native Strata telemetry while running a wave",
    "collect": "collect Harbor trial results",
    "fetch-tasks": "fetch or validate task IDs",
    "index-studies": "regenerate or check the public benchmark index",
    "metrics": "report concurrency and wall throughput for one wave",
    "notify-telegram": "preview or send trial completion alerts",
    "publish-study": "export a sanitized benchmark study",
    "receipt": "capture endpoint settings",
    "render-commands": "render reviewable Harbor commands",
    "replay": "stage, run and compare saved patches without inference",
    "retry-infra": "stage or run pre-agent infrastructure retries",
    "run-wave": "execute reviewed trial commands",
    "smoke": "check the model endpoint",
    "verify-recovery": "replay and verify recovered patches",
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in COMMANDS.items():
        subcommands.add_parser(name, help=help_text, add_help=False)
    args = list(sys.argv[1:] if argv is None else argv)
    command = parser.parse_args(args[:1]).command
    module = import_module(f".{command.replace('-', '_')}", __package__)
    return module.main(args[1:])


if __name__ == "__main__":
    raise SystemExit(main())
