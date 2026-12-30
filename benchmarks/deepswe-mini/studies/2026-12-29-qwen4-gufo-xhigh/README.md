# Qwen4-35B-A3B at xhigh effort on Gufo (29–30 December 2026)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/gufo-org/gufo/tree/3b440f2445c2901626220821dc0f0ebb7b6a52c1)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-29-xhigh-c4-r1 | 10/16 | 0 | 0 | 62.50% |
| 2026-12-29-xhigh-c4-r2 | 10/16 | 0 | 0 | 62.50% |
| 2026-12-29-xhigh-c4-r3 | 11/16 | 0 | 0 | 68.75% |

### Across runs

- **xhigh** · 31/48 scored trials, 64.58% (95% task-cluster interval 43.75% to 85.42%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. Trials marked `model_failure` count as failures without a verifier grade because the submitted patch reproducibly caused the verifier to hang. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers used four Gufo sessions on EVO-X2. Both Unsloth Dynamic 3.5 UD-Q4_K_XL shards matched the SHA-256 hashes in the run manifests. The receipts do not establish KV precision.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. The agent budget was six hours per task and the verifier budget was 30 minutes. All agents finished within three hours. Run dates use the first dispatch in UTC. The third run finished on 30 December.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- We checked 45 saved verifier rewards against Harbor and reconciled test counts with the CTRF reports. All three Koota patches allocated a hidden trait per aspect, triggering an infinite loop in the Added query at mask `2^30`. We reproduced each hang in an isolated copy of the pinned verifier. These timeouts count as model failures without verifier grades. The trial CSV records the patch and decision hashes and leaves test counts blank.

### 2026-12-29-xhigh-c4-r1

2026-12-29 · Gufo 0.45.0 (3b440f2) · Built-in MTP (draft limit 7) · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/68d8830c12301e032f767cd14fa78f6180d8aa23)

- Koota hung in the Added test for an entity that just gained all constituents.
- The trial CSV counts 1,841,048 output tokens. Adding 15,933 tokens from 5 context summaries brings the total to 1,856,981, matching the engine counter.

### 2026-12-29-xhigh-c4-r2

2026-12-29 · Gufo 0.45.0 (3b440f2) · Built-in MTP (draft limit 7) · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/68d8830c12301e032f767cd14fa78f6180d8aa23)

- Koota hung in the Added test for an entity that already had all constituents.
- The trial CSV counts 1,790,275 output tokens. Adding 14,689 tokens from 5 context summaries brings the total to 1,804,964, matching the engine counter.

### 2026-12-29-xhigh-c4-r3

2026-12-29 · Gufo 0.45.0 (3b440f2) · Built-in MTP (draft limit 7) · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/68d8830c12301e032f767cd14fa78f6180d8aa23)

- Koota hung in the Added test for an entity that just gained all constituents.
- The trial CSV counts 1,799,985 output tokens. Adding 14,736 tokens from 5 context summaries brings the total to 1,814,721, matching the engine counter.
