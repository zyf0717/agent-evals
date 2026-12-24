# Muse Glimmer 1.5 30B at xhigh effort on Gufo with four workers (24 December 2026)

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://github.com/gufo-org/gufo/tree/6162ae2b8e6a1368fa421eddf60ecca300c2869d)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-24-xhigh-offline-c4-r1 | 45/51 | 0 | 51 | 88.24% |

### Across runs

- **xhigh** · 45/51 scored trials, 88.24% (95% task-cluster interval 78.43% to 96.08%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers used four Gufo sessions on one Evo X2 with a 262,144-token context and the Muse Glimmer 0.6.0 extension. This run repeated the [23 December configuration](../2026-12-23-muse-glimmer-1.5-30b-gufo-c4/) with new seeds.
- The endpoint reported INT4. Gufo metrics confirmed draft decoding and prefix cache hits. The DFlash2 assistant and 4 GiB cache settings come from the previous deployment record. The run receipts did not specify the assistant revision, cache size or KV precision.
- Docker ran mini-swe-agent from an offline bundle with dependency lock SHA-256 `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`. Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- Every selected trajectory matched the requested client sampling settings. Server-side application of each setting was not independently verified.
- Each saved patch ran through the pinned verifier in a fresh container. All replay verdicts matched the original scores. The required-test audit checks report completeness separately. Incomplete reports occurred only on verifier failures, which count as failures.
- The Recovered column includes every scored replay. Trial timing and result hashes come from the selected agent attempts. Verdict hashes identify the replay results. Dates use UTC.
- [Original and replay outcomes, audit status and evidence hashes](../../replays/2026-12-24-muse-glimmer-1.5-30b-gufo-c4.csv) · SHA-256 `9de91c91dc43c92d0f78f9e8f6abb8c2f27dff04628028a89fbf9fbdb59d0ef3`.

### 2026-12-24-xhigh-offline-c4-r1

2026-12-24 · Gufo 0.44.0 (6162ae2) · DFlash2 · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/4010f41b7b8f8879da63f3cece4c9aa817f2e3fd)

- Harbor rejected the first replay launch for Teleport `2b15263` during network policy validation. A verifier-only retry used the same saved patch.
- Three of the six failures had incomplete required-test reports.
