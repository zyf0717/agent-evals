# Qwen3.8-Flash-Next at xhigh effort on Basalt (30–31 December 2026)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/jesdga95/basalt/releases/tag/v0.11.0)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-30-xhigh-c2-r1 | 9/16 | 0 | 0 | 56.25% |
| 2026-12-31-xhigh-c2-r2 | 11/16 | 0 | 0 | 68.75% |
| 2026-12-31-xhigh-c2-r3 | 12/16 | 0 | 0 | 75.00% |

### Across runs

- **xhigh** · 32/48 scored trials, 66.67% (95% task-cluster interval 45.83% to 85.42%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. Trials marked `model_failure` count as failures without a verifier grade because the submitted patch reproducibly caused the verifier to hang. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Two workers on GTi13 shared one Basalt slot on HRPC HPC 3 (build `14a54d7236`, 23 CPU expert workers). The endpoint reported NVFP4. The link identifies the pack family. The saved endpoint data does not establish the dense projection format or file checksum.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. The agent budget was six hours per task. The verifier budget was 30 minutes. Run dates use the first dispatch in UTC.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- We checked 46 saved verifier grades against Harbor and the CTRF reports. Two Koota timeouts count as model failures without verifier grades.

### 2026-12-30-xhigh-c2-r1

2026-12-30 · Basalt 0.11.0 · MTP (limit 8) and suffix lookup (3 tokens) · xhigh · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/42e89e6c1879ba003b12bc9fda4cc25836d52f0f)

- Koota counts as a model failure. The patch creates a trait per aspect. An isolated replay hung in the `Added` test at mask 2^30. A diagnostic guard confirmed that the signed shift reached zero and stopped advancing. We excluded diagnostic grades and test counts.
- The trial CSV counts 1,765,435 output tokens. The 5 context summaries add 34,224 tokens, matching the engine total of 1,799,659.

### 2026-12-31-xhigh-c2-r2

2026-12-31 · Basalt 0.11.0 · MTP (limit 8) and suffix lookup (3 tokens) · xhigh · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/42e89e6c1879ba003b12bc9fda4cc25836d52f0f)

- Koota counts as a model failure. The patch creates a trait per aspect. An isolated replay hung in the `Added` test at mask 2^30. A diagnostic guard confirmed that the signed shift reached zero and stopped advancing. We excluded diagnostic grades and test counts.
- The trial CSV counts 1,779,619 output tokens. The 3 context summaries add 16,968 tokens, matching the engine total of 1,796,587.

### 2026-12-31-xhigh-c2-r3

2026-12-31 · Basalt 0.11.0 · MTP (limit 8) and suffix lookup (3 tokens) · xhigh · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/42e89e6c1879ba003b12bc9fda4cc25836d52f0f)

- DynamoDB passed after 188 minutes of agent time.
- The trial CSV counts 1,890,669 output tokens. The 5 context summaries add 23,915 tokens, leaving 2,688 of the engine counter’s 1,917,272 output tokens outside the saved responses. The endpoint counted three more requests than the saved responses and summaries.
