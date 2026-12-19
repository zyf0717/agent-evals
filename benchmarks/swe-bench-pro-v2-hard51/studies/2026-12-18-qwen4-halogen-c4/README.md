# Qwen4-35B-A3B on Halogen with four workers

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://yifei.sg/jekyll/update/2026/12/18/one-slot-concurrent-agents.html)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-18-high-offline-c4 | 31/51 | 0 | 0 | 60.78% |

### Across runs

- **high** · 31/51 scored trials, 60.78% (95% task-cluster interval 47.06% to 74.51%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Docker ran mini-swe-agent from an offline bundle. Its dependency lock SHA-256 was `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`.
- Four workers used four inference slots. The server profile used the v2 drafter and a default output budget of 32,768 tokens.
- Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- All eight requested sampling settings matched the recorded client configuration on every trial. Server-side application of each setting was not independently verified.

### 2026-12-18-high-offline-c4

2026-12-18 · Halogen 0.23.5 · HT4 drafter v2 · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/ab478707d7fcf6e72d67d4bb10036d6ad81a01a3)

- The pinned task verifier graded the final agent container. No independent replay was available for this run.
- Runner time from first dispatch to last completion was 13,549.1 seconds.
