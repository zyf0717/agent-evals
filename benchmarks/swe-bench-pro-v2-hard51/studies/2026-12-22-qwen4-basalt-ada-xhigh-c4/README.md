# Qwen4-35B-A3B at xhigh effort on Basalt-Ada with four workers

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://github.com/KurrynDev13/Basalt-Ada/releases/tag/v0.10.0-ada.1)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-22-xhigh-offline-c4-r1 | 39/51 | 0 | 51 | 76.47% |

### Across runs

- **xhigh** · 39/51 scored trials, 76.47% (95% task-cluster interval 64.71% to 88.24%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers shared one inference slot on an RTX 4070 Ti (12 GB) with an Intel Core i9-13900HK and 64 GB DDR5. The run covered all 51 tasks once at xhigh effort. The run date uses UTC.
- The [NVFP4 pack](https://huggingface.co/jesdga/Qwen4-35B-A3B-Basalt/blob/e986e975935d96b01f491dd9f9bf4ca9dce112d5/Qwen4-35B-A3B-NVFP4.basalt) had SHA-256 `09bc931b1a7b8e2544fcc2b9d8c567f72e778fd4b4cbad0d7c21f7a74e3d07c0`. [Basalt-Ada build 417b5c4bd3](https://github.com/KurrynDev13/Basalt-Ada/tree/417b5c4bd3179564c54ebcb6ebc41cd97da26893) used a 262,144-token context, 20,480 resident INT8 KV tokens, nine CPU workers and a four-slot conversation cache cleared before the run.
- Timing and token counts cover 4,517 completions in the saved agent trajectories. The server log also recorded ten errors and one additional completion of 157 output tokens, which are excluded.
- Docker ran mini-swe-agent from an offline bundle. Its dependency lock SHA-256 was `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`.
- Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- All eight requested sampling settings matched the recorded client configuration on every trial. Server-side application of each setting was not independently verified.
- The independent verifier graded each saved patch in a fresh container. Its reward determines the score. The required-test audit is a separate diagnostic.
- Patch hashes identify the actual replay inputs. The Recovered column includes every scored replay. Trial timing and result hashes come from the original agent run. Verdict hashes identify the individual replay results.
- [Original and replay outcomes, audit status and evidence hashes](../../replays/2026-12-22-qwen4-basalt-ada-xhigh-c4.csv) · SHA-256 `64e57db55a3bf788cf9c60cded31629872282fabbb0f139f3a94be733fe7a391`.

### 2026-12-22-xhigh-offline-c4-r1

2026-12-22 · Basalt-Ada v0.10.0-ada.1 · DFlash2 (8 tokens) and suffix lookup (3 tokens) · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/2783ffdc4aa60cd9672e20e775c3691cdfa38f07)

- Runner time from first dispatch to last completion was 24,707.2 seconds, excluding independent verification.
- The original run passed 39 of 49 scored trials. All 49 verdicts matched their independent replays. Five failed replays had incomplete required-test reports and count as failures.
- Two agent exits left the original trials unscored. Element `66d0b318` exited with code 143 after running `pkill -f jest`. OpenLibrary `b67138b3` exceeded the context limit by seven tokens. Their replays passed 61 of 63 and 59 of 64 required tests, respectively.
- Harbor redacted a word in four comments in the OpenLibrary `630221ab` patch, including one context line. The first replay could not apply the patch. Restoring the word from the pinned image reproduced all seven Git blob IDs. A fresh replay passed all nine required tests.
