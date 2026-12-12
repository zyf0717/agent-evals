# Qwen4-35B-A3B on Strata on HARD-51

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://yifei.sg/jekyll/update/2026/12/11/qwen4-35b-a3b-hard51.html)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

Supersedes [2026-12-11-qwen4-35b-a3b-strata](../2026-12-11-qwen4-35b-a3b-strata/).

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-06-high | 41/51 | 0 | 7 | 80.39% |
| 2026-12-06-xhigh | 42/51 | 0 | 37 | 82.35% |
| 2026-12-08-high-mtp | 32/51 | 0 | 1 | 62.75% |
| 2026-12-09-high-dflash2 | 33/51 | 0 | 0 | 64.71% |
| 2026-12-09-high-suffix | 33/51 | 0 | 0 | 64.71% |
| 2026-12-09-xhigh-suffix | 45/51 | 0 | 0 | 88.24% |
| 2026-12-10-xhigh-dflash2 | 42/51 | 0 | 0 | 82.35% |
| 2026-12-11-xhigh-dflash2-c2 | 42/51 | 0 | 0 | 82.35% |
| 2026-12-12-high-dflash2-c2 | 36/51 | 0 | 0 | 70.59% |

### Across runs

- **high** · 175/255 scored trials, 68.63% (95% task-cluster interval 57.65% to 78.82%).
- **xhigh** · 171/204 scored trials, 83.82% (95% task-cluster interval 75.49% to 90.69%).

The mean paired difference across 51 shared tasks was +15.20 percentage points for xhigh versus high. Engine builds and decoding settings vary across these runs.

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- This revision adds two DFlash2 waves with two Harbor workers sharing one Strata inference slot. The seven prior cohorts retain their original verdicts and evidence hashes.
- The effort groups pool scores across engine configurations and worker counts.
- The article describes the original seven runs. The artifact link identifies the base model.

### 2026-12-06-high

2026-12-06 · Strata early December build · suffix lookup · high · concurrency 1

- Seven unscored Flipt and ProtonMail tasks received verdicts on relay retries.
- One pass was accepted after an agent exit based on the verifier reward.
- The continued run did not attest a single harness commit or exact engine build.

### 2026-12-06-xhigh

2026-12-06 · Strata early December build · suffix lookup · xhigh · concurrency 1 · [harness revision](https://github.com/zyf0717/agent-evals/tree/b287437a14b7a5b9d48a3ab6f9ec458a430725f3)

- The original 14 scores were retained. The remaining 37 tasks were retried with a longer relay timeout using harness revision 7cbfce5ea52a696e6ea2076d379aec2411894b5a.
- The original provenance does not attest an exact engine build.

### 2026-12-08-high-mtp

2026-12-08 · Strata 0.1.76 · suffix lookup and native MTP · high · concurrency 1 · [harness revision](https://github.com/zyf0717/agent-evals/tree/5c7ce861b79c4dadb47a885ee47d2605a54498d1)

- The completed continuation includes 42 previously scored trials and one recorded infrastructure retry.

### 2026-12-09-high-dflash2

2026-12-09 · Strata 0.1.77 · suffix lookup and DFlash2 · high · concurrency 1 · [harness revision](https://github.com/zyf0717/agent-evals/tree/80f5fadbf8c279a65ee422c7adf1e322807620df)

- Teleport eda668c exited with an agent error. The retained verifier result recorded a pass. The article counted it and the publication records the explicit review.
- Runner wall time from first dispatch through last completion was 31,987.5 seconds.

### 2026-12-09-high-suffix

2026-12-09 · Strata 0.1.75.1 · suffix lookup · high · concurrency 1 · [harness revision](https://github.com/zyf0717/agent-evals/tree/80f5fadbf8c279a65ee422c7adf1e322807620df)

- Runner wall time from first dispatch through last completion was 31,939.0 seconds.

### 2026-12-09-xhigh-suffix

2026-12-09 · Strata 0.1.75.1 · suffix lookup · xhigh · concurrency 1 · [harness revision](https://github.com/zyf0717/agent-evals/tree/80f5fadbf8c279a65ee422c7adf1e322807620df)

- One Element trial retained its recorded failing verifier verdict after an agent exit review.
- Runner wall time from first dispatch through last completion was 56,296.8 seconds.

### 2026-12-10-xhigh-dflash2

2026-12-10 · Strata 0.1.77 · suffix lookup and DFlash2 · xhigh · concurrency 1 · [harness revision](https://github.com/zyf0717/agent-evals/tree/46c0b9194ac0666d6f43cc9973b25fac98f84c48)

- The recorded model revision is 3260a77d6f04ad2a5b227b1915b6a1d148140fad.
- Runner wall time from first dispatch through last completion was 52,277.0 seconds.

### 2026-12-11-xhigh-dflash2-c2

2026-12-11 · Strata 0.1.77 · suffix lookup and DFlash2 · xhigh · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/46c0b9194ac0666d6f43cc9973b25fac98f84c48)

- Two Harbor workers shared one Strata inference slot. Model revision 3260a77d6f04ad2a5b227b1915b6a1d148140fad.
- Runner wall time from first dispatch through last completion was 33,581.8 seconds.

### 2026-12-12-high-dflash2-c2

2026-12-12 · Strata 0.1.77 · suffix lookup and DFlash2 · high · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/46c0b9194ac0666d6f43cc9973b25fac98f84c48)

- Two Harbor workers shared one Strata inference slot. Model revision 3260a77d6f04ad2a5b227b1915b6a1d148140fad.
- Runner wall time from first dispatch through last completion was 20,463.9 seconds.
