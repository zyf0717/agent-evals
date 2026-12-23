# Qwen3.8-Flash-Next on Halogen 0.23.11 with four workers

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://yifei.sg/jekyll/update/2026/11/28/qwen3.8-flash-next-hard51.html)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-22-xhigh-offline-c4 | 43/51 | 0 | 51 | 84.31% |

### Across runs

- **xhigh** · 43/51 scored trials, 84.31% (95% task-cluster interval 74.51% to 94.12%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Docker ran mini-swe-agent from an offline bundle. Its dependency lock SHA-256 was `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`.
- Four workers used four inference slots on one Evo X2. The [17 December run](../2026-12-17-qwen3.8-flash-next-halogen-c4/) used Halogen 0.23.5. The default output budget was 16,384 tokens on 17 December and 32,768 tokens on 22 December. Both servers reported a 65,536-token cap. The client requested no override.
- Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- All eight requested sampling settings matched the recorded client configuration on every trial. Server-side application of each setting was not independently verified.
- The independent verifier graded each saved patch in a fresh container. Its reward determines the score. The required-test audit is a separate diagnostic.
- Patch hashes identify the actual replay inputs. The Recovered column includes every scored replay. Trial timing and result hashes come from the original agent run. Verdict hashes identify the individual replay results.
- [Original and replay outcomes, audit status and evidence hashes](../../replays/2026-12-22-qwen3.8-flash-next-halogen-c4.csv) · SHA-256 `212fd4003087b1a9445d0316b78a56acf40b7daf98c376e367691a73b27b2314`.

### 2026-12-22-xhigh-offline-c4

2026-12-22 · Halogen 0.23.11 · HT4 MTP drafter · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/daa2280a9fe03d0c57a7cc8f6f23f5142a05946c)

- Runner time from first dispatch to last completion was 40,593.4 seconds, excluding independent verification.
- The agent passed 43 of 51 tasks. All 51 final replay verdicts matched the original grades. Four failures had incomplete required-test reports and count as failures.
- Harbor redacted a word in two saved patches. Restoring it in the pinned task images reproduced both Git diffs byte for byte, including the original blob IDs. The patch hashes in the replay CSV refer to the restored patches for these two tasks.
- OpenLibrary `630221ab` initially went unscored because a redacted context line prevented patch application. The restored patch passed seven of nine required tests. WebClients `715dbd4e` passed all four required tests before and after restoring two test fixtures.
