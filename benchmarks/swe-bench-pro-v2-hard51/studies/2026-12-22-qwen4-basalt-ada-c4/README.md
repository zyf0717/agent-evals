# Qwen4-35B-A3B on Basalt-Ada with four workers

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://github.com/KurrynDev13/Basalt-Ada/releases/tag/v0.10.0-ada.1)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-20-high-offline-c4-r1 | 39/51 | 0 | 51 | 76.47% |
| 2026-12-21-high-offline-c4-r2 | 35/51 | 0 | 51 | 68.63% |
| 2026-12-21-high-offline-c4-r3 | 39/51 | 0 | 51 | 76.47% |

### Across runs

- **high** · 113/153 scored trials, 73.86% (95% task-cluster interval 64.05% to 83.01%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers shared one inference slot on an RTX 4070 Ti (12 GB) with an Intel Core i9-13900HK and 64 GB DDR5. Each run covered the same 51 tasks once at high effort. Run dates use UTC.
- The [NVFP4 pack](https://huggingface.co/jesdga/Qwen4-35B-A3B-Basalt/blob/e986e975935d96b01f491dd9f9bf4ca9dce112d5/Qwen4-35B-A3B-NVFP4.basalt) had SHA-256 `09bc931b1a7b8e2544fcc2b9d8c567f72e778fd4b4cbad0d7c21f7a74e3d07c0`. [Basalt-Ada build 417b5c4bd3](https://github.com/KurrynDev13/Basalt-Ada/tree/417b5c4bd3179564c54ebcb6ebc41cd97da26893) used a 262,144-token context, 20,480 resident INT8 KV tokens, nine CPU workers and a four-slot conversation cache cleared before each run.
- Request timing and token counts cover the 9,341 completions in the saved agent trajectories. The server recorded six more completions that could not be attributed to those trajectories. These are excluded.
- Docker ran mini-swe-agent from an offline bundle. Its dependency lock SHA-256 was `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`.
- Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- All eight requested sampling settings matched the recorded client configuration on every trial. Server-side application of each setting was not independently verified.
- The independent verifier graded each saved patch in a fresh container. Its reward determines the score. The required-test audit is a separate diagnostic.
- Patch hashes identify the actual replay inputs. The Recovered column includes every scored replay. Trial timing and result hashes come from the original agent run. Verdict hashes identify the individual replay results.
- All 152 scored original verdicts matched their replays. The 12 inconclusive required-test audits occurred on failed replays, which remain in the denominator.
- [Original and replay outcomes, audit status and evidence hashes](../../replays/2026-12-22-qwen4-basalt-ada-c4.csv) · SHA-256 `b0a0707faba0b71efedd5a00c2b652fc8b32338d409b5acb0dae44d983142413`.

### 2026-12-20-high-offline-c4-r1

2026-12-20 · Basalt-Ada v0.10.0-ada.1 · DFlash2 (8 tokens) and suffix lookup (3 tokens) · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/2783ffdc4aa60cd9672e20e775c3691cdfa38f07)

- Runner time from first dispatch to last completion was 13,985.4 seconds, excluding independent verification.
- The original run passed 38 of 50 scored trials. Element `ecfd1736` reached the 7,500-second agent timeout without an original score. Its saved patch passed all 26 required tests on independent replay. The other 50 verdicts matched.
- The server log includes one additional completion (67 output tokens) outside the saved agent trajectories.

### 2026-12-21-high-offline-c4-r2

2026-12-21 · Basalt-Ada v0.10.0-ada.1 · DFlash2 (8 tokens) and suffix lookup (3 tokens) · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/2783ffdc4aa60cd9672e20e775c3691cdfa38f07)

- Runner time from first dispatch to last completion was 12,964.1 seconds, excluding independent verification.
- The original run passed 35/51. All 51 replay verdicts matched.
- The server log includes five additional completions (2,358 output tokens) outside the saved agent trajectories.

### 2026-12-21-high-offline-c4-r3

2026-12-21 · Basalt-Ada v0.10.0-ada.1 · DFlash2 (8 tokens) and suffix lookup (3 tokens) · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/2783ffdc4aa60cd9672e20e775c3691cdfa38f07)

- Runner time from first dispatch to last completion was 13,894.3 seconds, excluding independent verification.
- The original run passed 39/51. All 51 replay verdicts matched.
- A low-priority R package build ran on the host for about four minutes during this run and may have affected timing.
