# agent-evals

Independent coding-agent evaluations on self-hosted model endpoints. The
published studies cover 31 runs of the 51-task HARD subset of SWE-bench Pro v2.

[Cumulative leaderboard](https://yifei.sg/agent-evals/cumulative.html#leaderboard) · [Repository and task outcomes](https://yifei.sg/agent-evals/cumulative.html#repositories) · [Per-task CSV](benchmarks/swe-bench-pro-v2-hard51/charts/cumulative.csv)

The cumulative views compare Flash-Next on Halogen, Qwen4 on Strata and Basalt-Ada, and
Mistral 5 Nano on Crucible.
The study table also includes Qwen4 on Halogen.

| Study | Passed / scored | Pass rate |
| --- | ---: | ---: |
| [Qwen3.8-Flash-Next on Halogen, xhigh, three workers](benchmarks/swe-bench-pro-v2-hard51/studies/2026-11-28-qwen3.8-flash-next/) | 130/153 | 84.97% |
| [Qwen4-35B-A3B on Strata, high, one or two workers](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-12-qwen4-35b-a3b-strata/) | 175/255 | 68.63% |
| [Qwen4-35B-A3B on Strata, xhigh, one or two workers](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-12-qwen4-35b-a3b-strata/) | 171/204 | 83.82% |
| [Qwen4-35B-A3B on Strata, high, three or four workers with setup retries](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-16-qwen4-strata-retries/) | 74/102 | 72.55% |
| [Qwen3.8-Flash-Next on Halogen, xhigh, four workers offline](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-17-qwen3.8-flash-next-halogen-c4/) | 39/51 | 76.47% |
| [Qwen4-35B-A3B on Halogen, high, four workers offline](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-18-qwen4-halogen-c4/) | 31/51 | 60.78% |
| [Qwen4-35B-A3B on Strata, high, one to four workers offline](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-19-qwen4-strata-offline/) | 207/306 | 67.65% |
| [Qwen4-35B-A3B on Strata, high, one to three workers offline](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-20-qwen4-strata-offline/) | 108/153 | 70.59% |
| [Mistral 5 Nano on Crucible, high, four workers offline](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-21-mistral-5-nano-crucible-c4/) | 122/153 | 79.74% |
| [Qwen4-35B-A3B on Basalt-Ada, high, four workers offline](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-22-qwen4-basalt-ada-c4/) | 113/153 | 73.86% |

Offline runs installed the agent from a pinned bundle. The nine offline Strata
runs, four-worker Flash-Next run, three Mistral runs and three Basalt-Ada runs
use independent patch replay scores. The [replay CSVs](benchmarks/swe-bench-pro-v2-hard51/replays/)
compare original outcomes with 816 replay verdicts. The [benchmark index](benchmarks/swe-bench-pro-v2-hard51/)
links to each study's methods, trial data and checksums.

Qwen4 NVFP4 passed 39, 35 and 39 tasks on Basalt-Ada v0.10.0-ada.1.
One original trial timed out. Its saved patch passed on replay, and all
152 scored original verdicts matched their replays.

Mistral passed 38, 44 and 40 tasks on Crucible 0.49.0, 0.51.2 and 0.51.4,
respectively. Token budgets, caching and speculation varied across runs.
The [deployment guide](docs/crucible.md) covers the last configuration.

### Qwen4 wall-clock throughput

Each configuration uses one continuous 51-trial run per effort. Rates divide
the total trials or audited passes by the sum of the two runner wall times.
All runs used one Strata inference slot. The suffix-only pair ran on December 9.
The [runner intervals](benchmarks/swe-bench-pro-v2-hard51/runner_times.csv)
and [audited trials](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-12-qwen4-35b-a3b-strata/trials.csv)
provide the underlying data.

<!-- throughput:start -->
| Configuration | Wall hours | Trials/hour | Passes/hour |
| --- | ---: | ---: | ---: |
| Suffix lookup, one worker | 24.51 | 4.16 | 3.18 |
| Suffix lookup and DFlash2, one worker | 23.41 | 4.36 | 3.20 |
| Suffix lookup and DFlash2, two workers | 15.01 | 6.79 | 5.20 |
<!-- throughput:end -->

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

If [Telegram alerts](docs/running.md#telegram-trial-alerts) are configured,
the runner starts them automatically. Pass `--no-telegram` to skip them for one run.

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
