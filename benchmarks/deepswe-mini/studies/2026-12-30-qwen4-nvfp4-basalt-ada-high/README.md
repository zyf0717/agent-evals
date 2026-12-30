# Qwen4-35B-A3B NVFP4 at high effort on Basalt-Ada (30 December 2026)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/KurrynDev13/Basalt-Ada/tree/d432326f471c7096f05cc8f2974f124593088c3c)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-30-high-c2-r1 | 10/16 | 0 | 0 | 62.50% |
| 2026-12-30-high-c2-r2 | 7/16 | 0 | 0 | 43.75% |

### Across runs

- **high** · 17/32 scored trials, 53.12% (95% task-cluster interval 34.38% to 75.00%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Two workers shared one Basalt-Ada slot on GTi13 (build `d432326f47`) with a 262,144-token context and 20,480 resident INT8 KV tokens. The run records SHA-256 `09bc931b1a7b8e2544fcc2b9d8c567f72e778fd4b4cbad0d7c21f7a74e3d07c0` for the NVFP4 pack.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. All agents finished within three hours of the six-hour budget. The verifier budget was 30 minutes. Run dates use the first dispatch in UTC.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- We checked 32 saved verifier rewards against Harbor and reconciled test counts with the CTRF reports.

### 2026-12-30-high-c2-r1

2026-12-30 · Basalt-Ada 0.11.0-ada.1 · DFlash2 (8 tokens) and suffix lookup (3 tokens) · high · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/7d81943f031c83125509066c84bd190279aff04b)

- The trial CSV counts 892,480 output tokens. Adding 2,928 tokens from one context summary brings the total to 895,408, matching the engine counter.

### 2026-12-30-high-c2-r2

2026-12-30 · Basalt-Ada 0.11.0-ada.1 · DFlash2 (8 tokens) and suffix lookup (3 tokens) · high · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/7d81943f031c83125509066c84bd190279aff04b)

- On Prometheus transactional reload, the agent tried to stop test processes with a filter that also matched its own command line. It exited with status 137 before committing. The verifier graded the empty committed patch zero, with 0/15 new tests and 82/82 regression tests passing. We retained that grade after review and left the raw scorecard unchanged.
- The trial CSV counts 998,979 output tokens. The engine recorded 1,002,134, including 3,083 tokens from one context summary and a 72-token response just before the Prometheus agent exited. The saved trajectory ends before that response. We matched the other 1,358 responses to the engine log by prompt, cache and output counts.
