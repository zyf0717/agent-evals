# Qwen4-35B-A3B at xhigh effort on Basalt-Ada (28 December 2026, run 2)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/KurrynDev13/Basalt-Ada/tree/d432326f471c7096f05cc8f2974f124593088c3c)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-28-xhigh-c2-r2 | 10/16 | 0 | 0 | 62.50% |

### Across runs

- **xhigh** · 10/16 scored trials, 62.50% (95% task-cluster interval 37.50% to 87.50%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Two workers shared one Basalt-Ada inference slot (build `d432326f47`) with a 262,144-token context and 20,480 resident INT8 KV tokens. The endpoint reported NVFP4. The model link identifies the published pack. The run records do not establish a local file checksum.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. The agent budget was six hours per task and the verifier budget was 30 minutes. Dates are UTC.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- The offline audit checked saved Harbor grades against verifier rewards and reconciled total and passed test counts with the CTRF reports. Each trial records the collected committed patch hash, actual workers and fail-to-pass and pass-to-pass counts. No independent replay was performed.

### 2026-12-28-xhigh-c2-r2

2026-12-28 · Basalt-Ada 0.11.0-ada.1 · DFlash2 (8 tokens) and suffix lookup (3 tokens) · xhigh · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/f1d20cd41d78ca533964a50536ba775d49be13b5)

- This is a separate run with fresh seeds. The first Basalt-Ada run on 28 December scored 12/16.
- The trial CSV counts 2,001,222 output tokens. Adding 18,427 tokens from 6 context summaries brings the total to 2,019,649, matching the engine counter.
