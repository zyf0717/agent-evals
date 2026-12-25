# Mistral 5 Nano at xhigh effort on Basalt with four workers (24 December 2026)

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://github.com/jesdga95/basalt/releases/tag/v0.11.0)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-24-xhigh-offline-c4-r1 | 43/51 | 0 | 51 | 84.31% |

### Across runs

- **xhigh** · 43/51 scored trials, 84.31% (95% task-cluster interval 74.51% to 94.12%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers shared one inference slot on Basalt 0.11.0 (build `14a54d7236`). The endpoint reported MXFP4 and the filename of the [published pack](https://huggingface.co/jesdga/Mistral-5-Nano-Basalt/blob/3a5683425369909fd2b9cb48fb8793567c6e156b/Mistral-5-Nano-Preview-MXFP4.basalt). The local pack checksum was unavailable.
- This run used the [24 December high-effort configuration](../2026-12-24-mistral-5-nano-basalt-c4/) with fresh trial IDs and xhigh effort. Basalt rendered `xhigh` as `max` in the chat template probe. The context was 262,144 tokens with INT8 KV and a 32 GiB conversation cache across four slots.
- Docker ran mini-swe-agent from an offline bundle with dependency lock SHA-256 `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`. Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- Every selected trajectory matched the requested client sampling settings. Server-side application of each setting was not independently verified.
- Each saved patch ran through the pinned verifier in a fresh container. The in-run scorecard initially recorded 42 passes, seven failures and two unscored agent exits. The replay CSV’s original column includes both reviewed verdicts. All 51 matched the independent replays.
- The Recovered column includes every scored replay. Trial timing and result hashes come from the selected agent attempts. Verdict hashes identify the replay results. Dates use UTC.
- [Reviewed original and replay outcomes, audit status and evidence hashes](../../replays/2026-12-24-mistral-5-nano-basalt-xhigh-c4.csv) · SHA-256 `4cb9551cdf9558cd3590b4b5b82d7e6a675433b17b4752fb45fc8fc58487c22e`.

### 2026-12-24-xhigh-offline-c4-r1

2026-12-24 · Basalt 0.11.0 · MTP (spec 4) and lookup (3) · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/4010f41b7b8f8879da63f3cece4c9aa817f2e3fd)

- Basalt rejected prompts of 262,156 tokens on OpenLibrary `b67138b` and 262,772 on Tutanota `f373ac3`. Both agents exited with code 1. Harbor finished verification in each case. Review retained the OpenLibrary failure (63/64 required tests) and Tutanota pass (10/10). Both replays agreed. One non-required calendar test failed only on the Tutanota replay.
- Three other tasks recorded responses with `finish_reason=length` at 262,136 total tokens. Ansible `40ade1f` failed, while Ansible `d72025b` and ProtonMail `e65cc5f` passed.
- Harbor retried the Teleport `2b15263` replay after network policy validation failed before patch application. The retry used the same patch.
- Three of the eight failures had incomplete required-test reports. All 43 passes cleared the required-test audit.
