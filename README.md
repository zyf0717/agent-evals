# agent-evals

Independent coding-agent evaluations on self-hosted model endpoints. Each
row pools scored attempts on the 51-task HARD subset of SWE-bench Pro v2
by model, reasoning effort and approximate weight precision. Tables show
the newest model releases first. Expand **Q4** to see individual
quantizations and checkpoints. The leaderboard shows
local results by default. Select **Show all models** to include Scale scores.

[Cumulative leaderboard](https://yifei.sg/agent-evals/cumulative.html#leaderboard) · [Repository and task outcomes](https://yifei.sg/agent-evals/cumulative.html#repositories) · [Per-task CSV](benchmarks/swe-bench-pro-v2-hard51/charts/cumulative.csv) · [Per-run CSV](benchmarks/swe-bench-pro-v2-hard51/charts/cumulative-runs.csv)

<!-- cumulative:start -->
| Model | Effort | Quantization | Runs | Passed / scored | Pass rate |
| --- | --- | --- | ---: | ---: | ---: |
| **Muse Glimmer 1.5 30B** | xhigh | <details><summary>Q4</summary>INT4</details> | 3 | 133/153 | 86.93% |
| **Mistral 5 Nano** | high | <details><summary>Q4</summary>MXFP4 · 3 runs · 126/153 (82.35%)<br>MXFP4 + Q4/Q5/Q6 · 3 runs · 122/153 (79.74%)</details> | 6 | 248/306 | 81.05% |
|  | xhigh | <details><summary>Q4</summary>MXFP4</details> | 3 | 133/153 | 86.93% |
| **Qwen4-35B-A3B** | high | <details><summary>Q4</summary>HT4 · 1 run · 31/51 (60.78%)<br>NVFP4 · 3 runs · 113/153 (73.86%)<br>UD-IQ4_XS · 16 runs · 564/816 (69.12%)</details> | 20 | 708/1020 | 69.41% |
|  | xhigh | <details><summary>Q4</summary>NVFP4 · 1 run · 39/51 (76.47%)<br>UD-IQ4_XS · 4 runs · 171/204 (83.82%)</details> | 5 | 210/255 | 82.35% |
| **Qwen3.8-Flash-Next** | xhigh | <details><summary>Q4</summary>Peonist Halogen v2 checkpoint</details> | 5 | 212/255 | 83.14% |
<!-- cumulative:end -->

The [study index](benchmarks/swe-bench-pro-v2-hard51/) groups the original
studies by model and links to their methods, trials and checksums.
[Replay CSVs](benchmarks/swe-bench-pro-v2-hard51/replays/) compare original
and independent verifier outcomes.

Muse Glimmer 1.5 30B INT4 at xhigh effort passed
[43 and 45 tasks on 23 December](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-23-muse-glimmer-1.5-30b-gufo-c4/)
and [45 on 24 December](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-24-muse-glimmer-1.5-30b-gufo-c4/)
on Gufo. Mistral 5 Nano MXFP4 at high effort passed
[43 tasks on 23 December](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-23-mistral-5-nano-basalt-c4/),
[42 on 24 December](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-24-mistral-5-nano-basalt-c4/)
and [41 on 26 December](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-26-mistral-5-nano-basalt-c4/)
on Basalt. Independent replays matched all 306 verdicts across these six runs.

At xhigh effort on Basalt, Mistral passed
[43/51 on 24 December](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-24-mistral-5-nano-basalt-xhigh-c4/)
and 45/51 in both [run 1](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-25-mistral-5-nano-basalt-xhigh-c4/)
and [run 2](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-25-mistral-5-nano-basalt-xhigh-c4-r2/)
on 25 December. In run 2, the Go compiler crashed during the Vuls replay.
One retry of the same patch passed all 80 required tests. All 51 final
verdicts matched the saved in-run verifier rewards.

Flash-Next passed [39/51 on Halogen 0.23.5](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-17-qwen3.8-flash-next-halogen-c4/)
and [43/51 on Halogen 0.23.11](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-22-qwen3.8-flash-next-halogen-c4/)
with four workers at xhigh effort. The server’s default output budget also
changed from 16,384 to 32,768 tokens per request.

On Basalt-Ada v0.10.0-ada.1, Qwen4 NVFP4 passed 39, 35 and 39 tasks at
[high effort](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-22-qwen4-basalt-ada-c4/)
and 39 at [xhigh effort](benchmarks/swe-bench-pro-v2-hard51/studies/2026-12-22-qwen4-basalt-ada-xhigh-c4/).
Independent replays matched all 201 scored original verdicts and resolved
three unscored trials with one pass and two failures.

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

For the 16-task [DeepSWE-mini setup](docs/deepswe-mini.md), use its own
benchmark config and task checkout. The examples below use HARD-51.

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
the CLI and Python runners start them automatically. To skip alerts for one
run, pass `--no-telegram` on the CLI or `telegram=False` in Python.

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
