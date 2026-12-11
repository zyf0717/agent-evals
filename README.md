# agent-evals

Run SWE-bench Pro v2 against self-hosted model endpoints with Harbor, Docker, and
either mini-swe-agent or Codex. The default workflow targets HARD-51 with Qwen4
35B A3B on Strata.

## Results

[Halogen Qwen3.8-Flash-Next: 84.97% on HARD-51](https://yifei.sg/jekyll/update/2026/11/28/qwen3.8-flash-next-hard51.html)

Per-run scorecards (`results.json`), receipts, and logs live in the gitignored
`runs/<run-id>/` directory. Tracked run notes are in [records/](records/).

## Quick start

Install the Python 3.12+ package and locked development dependencies with
`uv sync --locked --extra dev`. Run `make test` for the stdlib-only offline suite.
Before running HARD-51, complete the [runner setup](docs/runner-setup.md).

Use a fresh run ID to prepare and review the commands for a direct connection.

```sh
RUN="hard51-$(date -u +%Y%m%dT%H%M%SZ)"
make receipt RUN="$RUN" &&
  make manifest RUN="$RUN" T_TASKS=tasks/hard51.json &&
  make render RUN="$RUN" &&
  cat "runs/$RUN/run_commands.sh"
```

After reviewing the generated commands, launch from the repo root.

```sh
uv run --locked agent-evals run-wave "runs/$RUN"
```

Use `python -m agent_evals --help` from an environment with the package installed.
Existing `python3 scripts/...` commands and imports still work from the checkout.

## Documentation

- [Run options and artifacts](docs/running.md)
- [Runner setup and Docker image cache](docs/runner-setup.md)
- [Benchmark protocol and reporting](docs/protocol.md)
- [Resume a wave or recover a trial](docs/recovery.md)
