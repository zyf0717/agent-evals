# Qwen4-35B-A3B on Strata with one to four workers

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://yifei.sg/jekyll/update/2026/12/18/one-slot-concurrent-agents.html)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-16-high-offline-c2 | 35/51 | 0 | 51 | 68.63% |
| 2026-12-16-high-offline-c3 | 35/51 | 0 | 51 | 68.63% |
| 2026-12-16-high-offline-c4 | 35/51 | 0 | 51 | 68.63% |
| 2026-12-17-high-offline-c1 | 30/51 | 0 | 51 | 58.82% |
| 2026-12-17-high-offline-c2 | 37/51 | 0 | 51 | 72.55% |
| 2026-12-19-high-offline-c4 | 35/51 | 0 | 51 | 68.63% |

### Across runs

- **high** · 207/306 scored trials, 67.65% (95% task-cluster interval 57.52% to 76.80%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Workers shared one Strata inference slot. The model revision was `3260a77d6f04ad2a5b227b1915b6a1d148140fad`. The artifact link identifies the base model.
- Docker ran mini-swe-agent from an offline bundle. Its dependency lock SHA-256 was `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`.
- The article uses C1 and C2 from December 17 and C3 and C4 from December 16. The pooled score also includes the other two runs. Dates follow the UTC run identifiers.
- Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- All eight requested sampling settings matched the recorded client configuration on every trial. Server-side application of each setting was not independently verified.
- The independent verifier graded each saved patch in a fresh container. Its reward determines the score. The required-test audit is a separate diagnostic.
- Patch hashes identify the actual replay inputs. The Recovered column includes every scored replay. Trial timing and result hashes come from the original agent run. Verdict hashes identify the individual replay results.
- [Original and replay outcomes, audit status and evidence hashes](../../replays/2026-12-19-qwen4-strata-offline.csv) · SHA-256 `30c8e24fe0f25bb400e7c0fbdf5334f4e4d404e708ef8a0c721ffea6869d33cb`.

### 2026-12-16-high-offline-c2

2026-12-16 · Strata 0.1.79 · suffix lookup and DFlash2 · high · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/2783ffdc4aa60cd9672e20e775c3691cdfa38f07)

- First complete two-worker run.
- Runner time from first dispatch to last completion was 19,720.0 seconds, excluding independent verification.
- The original run passed 35/51. The independent replay agreed on 51 tasks. The separate required-test audit was inconclusive on 5 scored replays.

### 2026-12-16-high-offline-c3

2026-12-16 · Strata 0.1.79 · suffix lookup and DFlash2 · high · concurrency 3 · [harness revision](https://github.com/zyf0717/agent-evals/tree/2783ffdc4aa60cd9672e20e775c3691cdfa38f07)

- Three workers ran the same task order as the other offline runs.
- Runner time from first dispatch to last completion was 16,315.8 seconds, excluding independent verification.
- The original run passed 35/51. The independent replay agreed on 51 tasks. The separate required-test audit was inconclusive on 6 scored replays.

### 2026-12-16-high-offline-c4

2026-12-16 · Strata 0.1.79 · suffix lookup and DFlash2 · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/2783ffdc4aa60cd9672e20e775c3691cdfa38f07)

- Navidrome `874b17b8` changed from pass to fail. The replay verifier returned zero. The required-test report omitted `TestPersistence`.
- Runner time from first dispatch to last completion was 14,375.1 seconds, excluding independent verification.
- The original run passed 36/51. The independent replay agreed on 50 tasks. The separate required-test audit was inconclusive on 4 scored replays.

### 2026-12-17-high-offline-c1

2026-12-17 · Strata 0.1.79 · suffix lookup and DFlash2 · high · concurrency 1 · [harness revision](https://github.com/zyf0717/agent-evals/tree/ab478707d7fcf6e72d67d4bb10036d6ad81a01a3)

- Element `772df302` changed from fail to pass. On OpenLibrary `630221ab`, Harbor redacted a word in an unchanged comment. Restoring the context from the pinned image reproduced every Git blob ID in the captured diff. The independent retry failed one of nine required tests (`test_bestbook_add_raises_on_duplicate_topic`). A redaction in a qutebrowser comment did not affect patch application.
- Runner time from first dispatch to last completion was 28,231.5 seconds, excluding independent verification.
- The original run passed 29/51. The independent replay agreed on 50 tasks. The separate required-test audit was inconclusive on 6 scored replays.

### 2026-12-17-high-offline-c2

2026-12-17 · Strata 0.1.79 · suffix lookup and DFlash2 · high · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/ab478707d7fcf6e72d67d4bb10036d6ad81a01a3)

- The original scorecard included a reviewed agent exit on Element `66d0b318`. Both verifiers recorded a failure.
- Runner time from first dispatch to last completion was 21,037.9 seconds, excluding independent verification.
- The original run passed 37/51. The independent replay agreed on 51 tasks. The separate required-test audit was inconclusive on 4 scored replays.

### 2026-12-19-high-offline-c4

2026-12-19 · Strata 0.1.79 · suffix lookup and DFlash2 · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/2783ffdc4aa60cd9672e20e775c3691cdfa38f07)

- Second complete four-worker run.
- Runner time from first dispatch to last completion was 14,212.8 seconds, excluding independent verification.
- The original run passed 35/51. The independent replay agreed on 51 tasks. The separate required-test audit was inconclusive on 4 scored replays.
