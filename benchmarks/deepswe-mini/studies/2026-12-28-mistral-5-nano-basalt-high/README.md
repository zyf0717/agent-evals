# Mistral 5 Nano at high effort on Basalt (28 December 2026)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/jesdga95/basalt/releases/tag/v0.11.0)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-28-high-c2-r1 | 12/16 | 0 | 0 | 75.00% |

### Across runs

- **high** · 12/16 scored trials, 75.00% (95% task-cluster interval 50.00% to 93.75%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Two workers shared one Basalt inference slot (build `14a54d7236`) with a 262,144-token context. The endpoint reported MXFP4. The model link identifies the published pack. The run records do not establish a local file checksum.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. The agent budget was six hours per task and the verifier budget was 30 minutes. Dates are UTC.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- The offline audit checked saved Harbor grades against verifier rewards and reconciled total and passed test counts with the CTRF reports. Each trial records the collected committed patch hash, actual workers and fail-to-pass and pass-to-pass counts. No independent replay was performed.

### 2026-12-28-high-c2-r1

2026-12-28 · Basalt 0.11.0 · MTP (spec 4) and lookup (3) · high · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/e940aa88471b6689c6b494e7b4bdc3300d398142)

- DynamoDB passed after 4h 11m 43s of agent execution under the six-hour local budget. The runner kept two workers configured throughout. Harbor recorded 3h 56m 02s of overlap with another agent and 15m 41s alone across 11 gaps. The longest gap lasted 2m 50s. GPU usage cannot be inferred from these windows. The other 15 trials finished agent execution within three hours.
- The trial CSV counts 1,582,554 output tokens. Adding 38,274 tokens from 7 context summaries brings the total to 1,620,828, matching the engine counter.
