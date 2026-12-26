# Mistral 5 Nano at high effort on Basalt with four workers (26 December 2026)

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://github.com/jesdga95/basalt/releases/tag/v0.11.0)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-26-high-offline-c4-r1 | 41/51 | 0 | 51 | 80.39% |

### Across runs

- **high** · 41/51 scored trials, 80.39% (95% task-cluster interval 68.63% to 90.20%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers shared one inference slot on Basalt 0.11.0 (build `14a54d7236`). The endpoint reported MXFP4 and the filename of the [published pack](https://huggingface.co/jesdga/Mistral-5-Nano-Basalt/blob/3a5683425369909fd2b9cb48fb8793567c6e156b/Mistral-5-Nano-Preview-MXFP4.basalt). The local pack checksum was unavailable.
- This run repeated the [24 December configuration](../2026-12-24-mistral-5-nano-basalt-c4/) with new seeds. Basalt used a 262,144-token context, INT8 KV and a 32 GiB conversation cache. The initial receipt reported four parked conversations across four cache slots.
- The [three Crucible runs](../2026-12-21-mistral-5-nano-crucible-c4/) used mixed precision, a larger context and different inference settings. The cumulative Q4 result pools scored trials across both deployments.
- Docker ran mini-swe-agent from an offline bundle with dependency lock SHA-256 `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`. Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- Every selected trajectory matched the requested client sampling settings. Server-side application of each setting was not independently verified.
- Each saved patch ran through the pinned verifier in a fresh container. All replay verdicts matched the original scores. The required-test audit checks report completeness separately. Incomplete reports occurred only on verifier failures, which count as failures.
- The Recovered column includes every scored replay. Trial timing and result hashes come from the selected agent attempts. Verdict hashes identify the replay results. Dates use UTC.
- [Original and replay outcomes, audit status and evidence hashes](../../replays/2026-12-26-mistral-5-nano-basalt-c4.csv) · SHA-256 `31cb77edc4836a08b7a6a95874c4208af89bd45687f16aa26ec684c8fd0bf7b2`.

### 2026-12-26-high-offline-c4-r1

2026-12-26 · Basalt 0.11.0 · MTP (spec 4) and lookup (3) · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/fd15a50396ccd5b0a78b095c4347eb9112a5f198)

- Harbor’s network policy check interrupted the replay before Teleport `7744f72` could start. The resumed replay retained 28 scored results and ran the remaining 23 saved patches with two verifier workers.
- Four of the ten failures had incomplete required-test reports. Two Flipt patches added Go module versions that could not be resolved. The Vuls and Teleport patches failed to compile.
