# Qwen4-35B-A3B at high effort on Basalt-Ada (30 December 2026)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/KurrynDev13/Basalt-Ada/tree/d432326f471c7096f05cc8f2974f124593088c3c)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-30-high-c2-r1 | 11/16 | 0 | 0 | 68.75% |
| 2026-12-30-high-c2-r2 | 11/16 | 0 | 0 | 68.75% |

### Across runs

- **high** · 22/32 scored trials, 68.75% (95% task-cluster interval 50.00% to 84.38%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Two workers on GTi13 shared one Basalt-Ada slot (build `d432326f47`) with 20,480 resident INT8 KV tokens and a 12-worker CPU expert pool. The Unsloth Dynamic 3.5 UD-Q4_K_XL pack matched SHA-256 `e697ee1f07b8cf004a8dd3c3099bc4509eab9ff1358fed449534351a8c5a880e`.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. All agents finished within three hours of the six-hour budget. The verifier budget was 30 minutes. Run dates use the first dispatch in UTC.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- We checked 32 saved verifier rewards against Harbor and reconciled test counts with the CTRF reports.

### 2026-12-30-high-c2-r1

2026-12-30 · Basalt-Ada 0.11.0-ada.1 · DFlash2 (8 tokens) and suffix lookup (3 tokens) · high · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/a9fb599d6b6668313a6afbc40042b8551a3c9d64)

- The trial CSV counts 981,382 output tokens. Adding 7,682 tokens from 2 context summaries brings the total to 989,064, matching the engine counter.

### 2026-12-30-high-c2-r2

2026-12-30 · Basalt-Ada 0.11.0-ada.1 · DFlash2 (8 tokens) and suffix lookup (3 tokens) · high · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/a9fb599d6b6668313a6afbc40042b8551a3c9d64)

- The trial CSV and engine counter both report 940,385 output tokens.
