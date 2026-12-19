# Qwen4-35B-A3B on Strata with setup retries

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://yifei.sg/jekyll/update/2026/12/18/one-slot-concurrent-agents.html)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-13-high-c3 | 37/51 | 0 | 2 | 72.55% |
| 2026-12-16-high-c4 | 37/51 | 0 | 7 | 72.55% |

### Across runs

- **high** · 74/102 scored trials, 72.55% (95% task-cluster interval 60.78% to 82.35%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Workers shared one Strata inference slot. The model revision was `3260a77d6f04ad2a5b227b1915b6a1d148140fad`. The artifact link identifies the base model.
- These runs installed the agent during setup. Only unscored trials were eligible for retry. The article reports the subsequent offline comparison.
- Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- All eight requested sampling settings matched the recorded client configuration on every trial. Server-side application of each setting was not independently verified.

### 2026-12-13-high-c3

2026-12-13 · Strata 0.1.79 · suffix lookup and DFlash2 · high · concurrency 3 · [harness revision](https://github.com/zyf0717/agent-evals/tree/05d77fd0b6441500af022886ed0eb0c5fcc7f495)

- Two qutebrowser trials timed out during setup. Both passed on retry.

### 2026-12-16-high-c4

2026-12-16 · Strata 0.1.79 · suffix lookup and DFlash2 · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/b7ad693fb742aa4885dc4c84a51605b2aa493aa1)

- Seven trials failed during agent installation. Four passed and three failed on retry. The runner redirected US West 2 Ubuntu packages to the Ubuntu archive.
