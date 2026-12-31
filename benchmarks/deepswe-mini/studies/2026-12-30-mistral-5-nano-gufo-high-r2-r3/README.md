# Mistral 5 Nano at high effort on Gufo (30 December 2026, runs 2–3)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/gufo-org/gufo/tree/3b440f2445c2901626220821dc0f0ebb7b6a52c1)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-30-high-c4-r2 | 12/16 | 0 | 0 | 75.00% |
| 2026-12-30-high-c4-r3 | 10/16 | 0 | 0 | 62.50% |

### Across runs

- **high** · 22/32 scored trials, 68.75% (95% task-cluster interval 50.00% to 87.50%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers used four Gufo sessions on EVO-X2 with the NemoChonk 0.1.0 extension and native high effort. The recorded hashes for both UD-Q4_K_XL shards and the Q8_0 MTP draft match the 29 December xhigh run.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. The agent budget was six hours per task. Two trials exceeded three hours, both in run 2. The verifier budget was 30 minutes. Run dates use the first dispatch in UTC.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- We checked 32 saved verifier rewards against Harbor and reconciled test counts with the CTRF reports.

### 2026-12-30-high-c4-r2

2026-12-30 · Gufo 0.45.0 (3b440f2) · Q8_0 MTP · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/7d81943f031c83125509066c84bd190279aff04b)

- DynamoDB passed after 3 hours 10 minutes of agent time and Koota passed after 3 hours 24 minutes.
- The trial CSV counts 1,673,659 output tokens. Adding 55,891 tokens from 8 context summaries brings the total to 1,729,550, matching the engine counter.

### 2026-12-30-high-c4-r3

2026-12-30 · Gufo 0.45.0 (3b440f2) · Q8_0 MTP · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/7d81943f031c83125509066c84bd190279aff04b)

- The trial CSV counts 1,292,329 output tokens. Adding 18,886 tokens from 4 context summaries brings the total to 1,311,215, matching the engine counter.
