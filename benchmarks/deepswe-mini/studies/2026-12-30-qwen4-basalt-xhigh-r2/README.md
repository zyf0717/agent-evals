# Qwen4-35B-A3B at xhigh effort on Basalt (30 December 2026, run 2)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/jesdga95/basalt/releases/tag/v0.11.0)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-30-xhigh-c2-r2 | 12/16 | 0 | 0 | 75.00% |

### Across runs

- **xhigh** · 12/16 scored trials, 75.00% (95% task-cluster interval 50.00% to 93.75%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Two workers shared one Basalt slot (build `14a54d7236`) on HRPC HPC 3 with an 11-worker CPU expert pool. The endpoint reported Q4_K and the server configuration named the Unsloth Dynamic 3.5 UD-Q4_K_XL pack. The link identifies the corresponding artifact. We could not verify the file checksum on this host.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. All agents finished within three hours of the six-hour budget. The verifier budget was 30 minutes. Run dates use the first dispatch in UTC.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- We checked 16 saved verifier rewards against Harbor and reconciled test counts with the CTRF reports.

### 2026-12-30-xhigh-c2-r2

2026-12-30 · Basalt 0.11.0 · DFlash2 (8 tokens) and suffix lookup (3 tokens) · xhigh · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/68d8830c12301e032f767cd14fa78f6180d8aa23)

- The trial CSV counts 1,857,182 output tokens. Adding 11,386 tokens from 4 context summaries brings the total to 1,868,568, matching the engine counter.
