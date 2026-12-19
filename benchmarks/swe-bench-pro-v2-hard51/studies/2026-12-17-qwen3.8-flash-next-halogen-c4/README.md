# Qwen3.8-Flash-Next on Halogen with four workers

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://yifei.sg/jekyll/update/2026/11/28/qwen3.8-flash-next-hard51.html)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-17-xhigh-offline-c4 | 39/51 | 0 | 51 | 76.47% |

### Across runs

- **xhigh** · 39/51 scored trials, 76.47% (95% task-cluster interval 64.71% to 86.27%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Docker ran mini-swe-agent from an offline bundle. Its dependency lock SHA-256 was `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`.
- Four workers used four inference slots. This run extends the earlier three-worker measurements in the linked article.
- Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- All eight requested sampling settings matched the recorded client configuration on every trial. Server-side application of each setting was not independently verified.
- The independent verifier graded each saved patch in a fresh container. Its reward determines the score. The required-test audit is a separate diagnostic.
- Patch hashes identify the actual replay inputs. The Recovered column includes every scored replay. Trial timing and result hashes come from the original agent run. Verdict hashes identify the individual replay results.
- [Original and replay outcomes, audit status and evidence hashes](../../replays/2026-12-17-qwen3.8-flash-next-halogen-c4.csv) · SHA-256 `bc0e7ac2034e1fa30942ed7ce2182b704b1fa5f7b4c0965a111769dbd2318998`.

### 2026-12-17-xhigh-offline-c4

2026-12-17 · Halogen 0.23.5 · HT4 MTP drafter · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/ab478707d7fcf6e72d67d4bb10036d6ad81a01a3)

- Teleport `2b15263e` changed from fail to pass on replay. The OpenLibrary `630221ab` replay retained redactions in added comments.
- Runner time from first dispatch to last completion was 40,235.6 seconds, excluding independent verification.
- The original run passed 38/51. The independent replay agreed on 50 tasks. The separate required-test audit was inconclusive on 4 scored replays.
