# agent-evals

Independent coding-agent evaluations on self-hosted model endpoints. The first
snapshot covers ten reruns of the 51-task HARD subset of SWE-bench Pro v2.

| Study | Passed / scored | Pass rate |
| --- | ---: | ---: |
| [Qwen3.8-Flash-Next on Halogen](benchmarks/swe-bench-pro-v2-hard51/studies/2026-11-28-qwen3.8-flash-next/) | 130/153 | 84.97% |
| [Qwen4-35B-A3B on Strata, high](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-11-qwen4-35b-a3b-strata/) | 139/204 | 68.14% |
| [Qwen4-35B-A3B on Strata, xhigh](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-11-qwen4-35b-a3b-strata/) | 129/153 | 84.31% |

Each study provides trial outcomes, methods, checksums and its companion
article. The benchmark index lists the individual cohorts alongside downloadable
CSV results. [Benchmark index](benchmarks/swe-bench-pro-v2-hard51/)

## Quick start

Install the Python 3.12+ package and locked development dependencies with
`uv sync --locked --extra dev`. Run `make test` for the stdlib-only offline suite.
The harness uses Harbor and Docker with mini-swe-agent or Codex. Complete the
[runner setup](docs/runner-setup.md) before launching a wave.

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
- [Export and validate a study](docs/publication.md)

## License and citation

The project's original code, documentation and published result files are
available under [Apache-2.0](LICENSE). Linked benchmark materials, model
artifacts and dependencies retain their upstream terms. The repository includes
upstream task identifiers and references. Cite the study and its Git revision
using the [citation metadata](CITATION.cff).
