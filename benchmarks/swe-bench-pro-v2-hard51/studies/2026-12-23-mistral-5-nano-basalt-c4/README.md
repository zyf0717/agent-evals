# Mistral 5 Nano at high effort on Basalt with four workers

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://github.com/jesdga95/basalt/releases/tag/v0.11.0)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-23-high-offline-c4-r1 | 43/51 | 0 | 51 | 84.31% |

### Across runs

- **high** · 43/51 scored trials, 84.31% (95% task-cluster interval 72.55% to 94.12%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers shared one inference slot on Basalt 0.11.0 (build `14a54d7236`). The endpoint reported MXFP4 and the filename of the [published pack](https://huggingface.co/jesdga/Mistral-5-Nano-Basalt/blob/3a5683425369909fd2b9cb48fb8793567c6e156b/Mistral-5-Nano-Preview-MXFP4.basalt). The local pack checksum was unavailable.
- Basalt used a 262,144-token context, INT8 KV and a four-slot 32 GiB conversation cache. The cache held one conversation at the initial receipt.
- The [three Crucible runs](../2026-12-21-mistral-5-nano-crucible-c4/) used mixed precision, a larger context and different inference settings. The cumulative Q4 result pools scored trials across both deployments.
- Docker ran mini-swe-agent from an offline bundle with dependency lock SHA-256 `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`. Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- Every selected trajectory matched the requested client sampling settings. Server-side application of each setting was not independently verified.
- Each saved patch ran through the pinned verifier in a fresh container. All replay verdicts matched the original scores. The required-test audit checks report completeness separately. Incomplete reports occurred only on verifier failures, which count as failures.
- The Recovered column includes every scored replay. Trial timing and result hashes come from the selected agent attempts. Verdict hashes identify the replay results. Dates use UTC.
- [Original and replay outcomes, audit status and evidence hashes](../../replays/2026-12-23-mistral-5-nano-basalt-c4.csv) · SHA-256 `2afbe7e9937099abfa56850bf58d941844ff889d371d20ccd6c59951161b4fed`.

### 2026-12-23-high-offline-c4-r1

2026-12-23 · Basalt 0.11.0 · MTP (spec 4) and lookup (3) · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/35f04a7a864b2cc7173066d2ee3f0ba7f97e0e8b)

- Harbor rejected the initial Flipt `c172805` launch during network policy validation. A separate retry with the original seed produced the selected patch and a failing verdict.
- The four-worker replay scored 39 patches. Two workers retried the 12 unscored patches with [the recovery harness](https://github.com/zyf0717/agent-evals/tree/1b7f4b9bcdbfbda677ec726c02c0129bc30a8944). Four of the eight failures had incomplete required-test reports.
