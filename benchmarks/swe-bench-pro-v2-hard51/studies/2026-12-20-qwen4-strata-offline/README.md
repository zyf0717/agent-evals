# Qwen4-35B-A3B on Strata with one to three workers

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://yifei.sg/jekyll/update/2026/12/18/one-slot-concurrent-agents.html)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-19-high-offline-c2 | 35/51 | 0 | 51 | 68.63% |
| 2026-12-19-high-offline-c3 | 36/51 | 0 | 51 | 70.59% |
| 2026-12-20-high-offline-c1 | 37/51 | 0 | 51 | 72.55% |

### Across runs

- **high** · 108/153 scored trials, 70.59% (95% task-cluster interval 60.13% to 79.74%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Workers shared one Strata inference slot. The model revision was `3260a77d6f04ad2a5b227b1915b6a1d148140fad`. The artifact link identifies the base model.
- Docker ran mini-swe-agent from an offline bundle. Its dependency lock SHA-256 was `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`.
- These three runs extend the [December 19 study](../2026-12-19-qwen4-strata-offline/). Dates follow the UTC run identifiers.
- Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- All eight requested sampling settings matched the recorded client configuration on every trial. Server-side application of each setting was not independently verified.
- The independent verifier graded each saved patch in a fresh container. Its reward determines the score. The required-test audit is a separate diagnostic.
- Patch hashes identify the actual replay inputs. The Recovered column includes every scored replay. Trial timing and result hashes come from the original agent run. Verdict hashes identify the individual replay results.
- [Original and replay outcomes, audit status and evidence hashes](../../replays/2026-12-20-qwen4-strata-offline.csv) · SHA-256 `41315d24ab4de103c941e1c8cf819ed7e8ab9085cb6160ad0e1ceb1911900f7e`.

### 2026-12-19-high-offline-c3

2026-12-19 · Strata 0.1.79 · suffix lookup and DFlash2 · high · concurrency 3 · [harness revision](https://github.com/zyf0717/agent-evals/tree/2783ffdc4aa60cd9672e20e775c3691cdfa38f07)

- Second complete three-worker run.
- Runner time from first dispatch to last completion was 14,788.1 seconds, excluding independent verification.
- The original run passed 36/51. The independent replay agreed on 51 tasks. The separate required-test audit was inconclusive on 4 scored replays.

### 2026-12-19-high-offline-c2

2026-12-19 · Strata 0.1.79 · suffix lookup and DFlash2 · high · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/2783ffdc4aa60cd9672e20e775c3691cdfa38f07)

- Third complete two-worker run. Flipt `c188284f` passed all six required tests on replay.
- Runner time from first dispatch to last completion was 19,450.7 seconds, excluding independent verification.
- The original run passed 35/51. The independent replay agreed on 51 tasks. The separate required-test audit was inconclusive on 4 scored replays.

### 2026-12-20-high-offline-c1

2026-12-20 · Strata 0.1.79 · suffix lookup and DFlash2 · high · concurrency 1 · [harness revision](https://github.com/zyf0717/agent-evals/tree/2783ffdc4aa60cd9672e20e775c3691cdfa38f07)

- Second complete one-worker run.
- Runner time from first dispatch to last completion was 33,036.7 seconds, excluding independent verification.
- The original run passed 37/51. The independent replay agreed on 51 tasks. The separate required-test audit was inconclusive on 4 scored replays.
