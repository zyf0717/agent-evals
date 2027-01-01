# agent-evals

Independent coding-agent evaluations on self-hosted model endpoints.
The [cumulative dashboard](https://yifei.sg/agent-evals/cumulative.html)
compares models by reasoning effort and approximate weight precision.
**Q4** groups checkpoints that use 4-bit precision for most weights.
Expand **Q4** to see the formats used. Each column reports its own
benchmark score, run count and passes / scored trials.

[HARD-51 leaderboard](https://yifei.sg/agent-evals/cumulative.html#leaderboard) · [DeepSWE-mini leaderboard](https://yifei.sg/agent-evals/cumulative.html?benchmark=deepswe-mini#leaderboard) · [Task outcomes](https://yifei.sg/agent-evals/cumulative.html#repositories)

<!-- cumulative:start -->
| Model | Effort | Quantization | HARD-51 | DeepSWE-mini |
| --- | --- | --- | ---: | ---: |
| **Muse Glimmer 1.5 30B** | high | <details><summary>Q4</summary>INT4</details> | — | 62.50% (3 runs · 30/48) |
|  | xhigh | <details><summary>Q4</summary>INT4</details> | 86.93% (3 runs · 133/153) | 65.62% (4 runs · 42/64) |
| **Mistral 5 Nano** | high | <details><summary>Q4</summary>MXFP4 + MXFP8 · HARD-51 82.35% (3 runs · 126/153) · DeepSWE-mini 72.92% (3 runs · 35/48)<br>MXFP4 + Q4/Q5/Q6 · HARD-51 79.74% (3 runs · 122/153)<br>UD-Q4_K_XL · DeepSWE-mini 66.67% (3 runs · 32/48)</details> | 81.05% (6 runs · 248/306) | 69.79% (6 runs · 67/96) |
|  | xhigh | <details><summary>Q4</summary>MXFP4 + MXFP8 · HARD-51 86.93% (3 runs · 133/153) · DeepSWE-mini 68.75% (3 runs · 33/48)<br>UD-Q4_K_XL · DeepSWE-mini 75.00% (3 runs · 36/48)</details> | 86.93% (3 runs · 133/153) | 71.88% (6 runs · 69/96) |
| **Qwen4-35B-A3B** | high | <details><summary>Q4</summary>HT4 · HARD-51 60.78% (1 run · 31/51)<br>NVFP4 + INT8 · HARD-51 73.86% (3 runs · 113/153) · DeepSWE-mini 51.04% (6 runs · 49/96)<br>UD-IQ4_XS · HARD-51 69.12% (16 runs · 564/816)<br>UD-Q4_K_XL · DeepSWE-mini 60.42% (6 runs · 58/96)</details> | 69.41% (20 runs · 708/1020) | 55.73% (12 runs · 107/192) |
|  | xhigh | <details><summary>Q4</summary>NVFP4 + INT8 · HARD-51 76.47% (1 run · 39/51) · DeepSWE-mini 63.54% (6 runs · 61/96)<br>UD-IQ4_XS · HARD-51 83.82% (4 runs · 171/204)<br>UD-Q4_K_XL · DeepSWE-mini 64.58% (6 runs · 62/96)</details> | 82.35% (5 runs · 210/255) | 64.06% (12 runs · 123/192) |
| **Qwen3.8-Flash-Next** | xhigh | <details><summary>Q4</summary>EXL3 4.05 bpw · DeepSWE-mini 60.42% (3 runs · 29/48)<br>NVFP4 · DeepSWE-mini 66.67% (3 runs · 32/48)<br>4-bit + 6-bit (v2) · HARD-51 83.14% (5 runs · 212/255)</details> | 83.14% (5 runs · 212/255) | 63.54% (6 runs · 61/96) |
<!-- cumulative:end -->

HARD-51 pools scored trials. DeepSWE-mini gives each of its 16 tasks equal
weight and requires a score on every task in each contributing run.

## DeepSWE-mini

[Studies](benchmarks/deepswe-mini/) · [Task CSV](benchmarks/deepswe-mini/charts/cumulative.csv) · [Run CSV](benchmarks/deepswe-mini/charts/cumulative-runs.csv)

On Gufo, Glimmer passed 30/48 trials at high effort across
[the first run](benchmarks/deepswe-mini/studies/2026-12-28-muse-glimmer-1.5-30b-gufo-high/)
and [two repeats](benchmarks/deepswe-mini/studies/2026-12-28-muse-glimmer-1.5-30b-gufo-high-r2-r3/).
At xhigh it passed [10, 10 and 11 tasks on 26 December](benchmarks/deepswe-mini/studies/2026-12-26-muse-glimmer-1.5-30b-gufo-xhigh/)
and [11 on 27 December](benchmarks/deepswe-mini/studies/2026-12-27-muse-glimmer-1.5-30b-gufo-xhigh/).

Mistral 5 Nano MXFP4 passed 35/48 trials at high effort on Basalt.
It scored [12/16 in the first run](benchmarks/deepswe-mini/studies/2026-12-28-mistral-5-nano-basalt-high/),
including a DynamoDB pass after 4 hours 12 minutes of agent time,
and [11/16 and 12/16 in two repeats](benchmarks/deepswe-mini/studies/2026-12-28-mistral-5-nano-basalt-high-r2-r3/).
At xhigh, the [26 December Basalt run](benchmarks/deepswe-mini/studies/2026-12-26-mistral-5-nano-basalt-xhigh/)
passed 10 of 15 scored trials with four workers on Basalt. A fresh
single-worker retry passed the DynamoDB task after an agent timeout,
bringing the run to 11/16. The [27 December Basalt run](benchmarks/deepswe-mini/studies/2026-12-27-mistral-5-nano-basalt-xhigh-v3/)
scored 10/16. We counted DynamoDB as a failure after stopping it manually
following 197 minutes of exclusive access to the inference slot.
The [29 December Basalt run](benchmarks/deepswe-mini/studies/2026-12-29-mistral-5-nano-basalt-xhigh-r3/)
scored 12/16. After 180 minutes of exclusive access, we stopped DynamoDB
and retained the verifier’s zero for the empty committed patch.

On Gufo, Mistral 5 Nano UD-Q4_K_XL passed 32/48 trials at high effort.
It scored [10/16 in the first run](benchmarks/deepswe-mini/studies/2026-12-30-mistral-5-nano-gufo-high/)
and [12/16 and 10/16 in two repeats](benchmarks/deepswe-mini/studies/2026-12-30-mistral-5-nano-gufo-high-r2-r3/).
In run 2, DynamoDB and Koota both passed after more than three hours of agent time.

At xhigh, it scored [13/16 and 11/16](benchmarks/deepswe-mini/studies/2026-12-27-mistral-5-nano-gufo-xhigh/).
Five trials exceeded three hours of agent time under the local six-hour
budget. Four passed.
The [29 December Gufo run](benchmarks/deepswe-mini/studies/2026-12-29-mistral-5-nano-gufo-xhigh-r3/)
scored 12/16, including a DynamoDB pass after 3 hours 7 minutes.

Qwen4-35B-A3B NVFP4 scored 11/16, 12/16 and 8/16 at xhigh on
[Basalt](benchmarks/deepswe-mini/studies/2026-12-27-qwen4-basalt-xhigh/).
On Basalt-Ada it scored [12/16](benchmarks/deepswe-mini/studies/2026-12-28-qwen4-basalt-ada-xhigh/),
[10/16](benchmarks/deepswe-mini/studies/2026-12-28-qwen4-basalt-ada-xhigh-r2/)
and [8/16](benchmarks/deepswe-mini/studies/2026-12-28-qwen4-basalt-ada-xhigh-r3/) at xhigh.
At high effort on Basalt-Ada, it passed 49/96 trials across six runs,
including
[25/48 trials on 28 December](benchmarks/deepswe-mini/studies/2026-12-28-qwen4-basalt-ada-high/)
and 24/48 on 30 December. On 30 December it scored
[10/16 and 7/16 in runs 1 and 2](benchmarks/deepswe-mini/studies/2026-12-30-qwen4-nvfp4-basalt-ada-high/)
and [7/16 in run 3](benchmarks/deepswe-mini/studies/2026-12-30-qwen4-nvfp4-basalt-ada-high-r3/).
The second run on 30 December includes a
[reviewed Prometheus failure](docs/deepswe-mini.md#published-comparisons).

At high effort, Qwen4 UD-Q4_K_XL passed 31/48 trials on Basalt-Ada,
with [11/16 twice](benchmarks/deepswe-mini/studies/2026-12-30-qwen4-basalt-ada-high/)
and [9/16 in run 3](benchmarks/deepswe-mini/studies/2026-12-30-qwen4-basalt-ada-high-r3/).
On Gufo it scored [9/16, 6/16 and 12/16](benchmarks/deepswe-mini/studies/2026-12-30-qwen4-gufo-high/).
At xhigh, it passed 31/48 trials on both Basalt and Gufo. Basalt scored
[9/16](benchmarks/deepswe-mini/studies/2026-12-30-qwen4-basalt-xhigh/),
[12/16](benchmarks/deepswe-mini/studies/2026-12-30-qwen4-basalt-xhigh-r2/)
and [10/16](benchmarks/deepswe-mini/studies/2026-12-30-qwen4-basalt-xhigh-r3/).
Gufo scored [10/16, 10/16 and 11/16](benchmarks/deepswe-mini/studies/2026-12-29-qwen4-gufo-xhigh/).
Eight [reproducible Koota hangs](docs/deepswe-mini.md#published-comparisons)
count as model failures, three on Basalt-Ada, four on Gufo and one on Basalt.

At xhigh effort, Qwen3.8-Flash-Next passed 61/96 trials across six runs.
On Basalt, NVFP4 scored [9/16, 11/16 and 12/16](benchmarks/deepswe-mini/studies/2026-12-30-qwen3.8-flash-next-basalt-xhigh/).
On Crucible, EXL3 4.05 bpw scored [9/16, 8/16 and 12/16](benchmarks/deepswe-mini/studies/2026-12-31-qwen3.8-flash-next-crucible-xhigh/).
These scores include [three Koota failures and one reviewed Textual exit](docs/deepswe-mini.md#published-comparisons).
The runs differed in weights, hardware and concurrency.

## SWE-bench Pro v2 HARD-51

[Task CSV](benchmarks/swe-bench-pro-v2-hard51/charts/cumulative.csv) · [Run CSV](benchmarks/swe-bench-pro-v2-hard51/charts/cumulative-runs.csv)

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
- [HARD-51 protocol and reporting](docs/protocol.md)
- [DeepSWE-mini protocol and scoring](docs/deepswe-mini.md)
- [Resume a wave or recover a trial](docs/recovery.md)
- [Export and validate a study](docs/publication.md)

## License and citation

The project's original code, documentation and published result files are
available under [Apache-2.0](LICENSE). Linked benchmark materials, model
artifacts and dependencies retain their upstream terms. The repository includes
upstream task identifiers and references. Cite the study and its Git revision
using the [citation metadata](CITATION.cff).
