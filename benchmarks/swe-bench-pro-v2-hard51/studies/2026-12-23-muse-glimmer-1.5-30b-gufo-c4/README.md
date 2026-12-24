# Muse Glimmer 1.5 30B at xhigh effort on Gufo with four workers

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://github.com/gufo-org/gufo/tree/6162ae2b8e6a1368fa421eddf60ecca300c2869d)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-23-xhigh-offline-c4-r1 | 43/51 | 0 | 51 | 84.31% |
| 2026-12-23-xhigh-offline-c4-r2 | 45/51 | 0 | 51 | 88.24% |

### Across runs

- **xhigh** · 88/102 scored trials, 86.27% (95% task-cluster interval 76.47% to 94.12%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers used four Gufo sessions on one Evo X2. Both runs used the same [INT4 checkpoint](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-INT4/tree/a40eef960bfbb0afd41ced4ba1fc168f46d968bf) and [DFlash2 assistant](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-INT4-assistant/tree/1966a87abdb368b106ae19d1382667ecf6d0b928). Gufo used a 262,144-token context and a 4 GiB prefix cache. The server receipts did not report KV precision.
- The harness links identify the commits matching the saved runner source. Run 1 included the Gufo telemetry changes on top of `6e19e62`. Run 2 included the replay scheduling changes on top of `35f04a7`.
- Docker ran mini-swe-agent from an offline bundle with dependency lock SHA-256 `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`. Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- Every selected trajectory matched the requested client sampling settings. Server-side application of each setting was not independently verified.
- Each saved patch ran through the pinned verifier in a fresh container. All replay verdicts matched the original scores. The required-test audit checks report completeness separately. Incomplete reports occurred only on verifier failures, which count as failures.
- The Recovered column includes every scored replay. Trial timing and result hashes come from the selected agent attempts. Verdict hashes identify the replay results. Dates use UTC.
- [Original and replay outcomes, audit status and evidence hashes](../../replays/2026-12-23-muse-glimmer-1.5-30b-gufo-c4.csv) · SHA-256 `714f50f63ff2df6d73d9e72c95b7f4586588b82a03d7cad28c81416a0d0cfc0d`.

### 2026-12-23-xhigh-offline-c4-r1

2026-12-23 · Gufo 0.44.0 (6162ae2) · DFlash2 · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/35f04a7a864b2cc7173066d2ee3f0ba7f97e0e8b)

- After an interruption, the runner retained four completed trials, restarted four interrupted tasks and ran the 43 remaining tasks with the original seeds. Timing covers the 51 selected attempts.
- Three workers replayed the patches. A setup failure required one verifier-only retry for qutebrowser `3e21c82`. Three of the eight failures had incomplete required-test reports.

### 2026-12-23-xhigh-offline-c4-r2

2026-12-23 · Gufo 0.44.0 (6162ae2) · DFlash2 · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/4a16b08125a928c84092306ef594f53b58146aea)

- Harbor rejected six launches during network policy validation. A four-worker continuation on 24 December ran only those six tasks with the original seeds. All six passed.
- The initial four-worker replay scored 40 patches. Verifier-only retries scored five more. A separate serial replay scored the six continuation patches. Two of the six failures had incomplete required-test reports.
