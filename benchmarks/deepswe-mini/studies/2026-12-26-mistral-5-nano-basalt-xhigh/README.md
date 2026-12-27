# Mistral 5 Nano at xhigh effort on Basalt (26 December 2026)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/jesdga95/basalt/releases/tag/v0.11.0)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-26-xhigh-c4-r1 | 11/16 | 0 | 1 | 68.75% |

### Across runs

- **xhigh** · 11/16 scored trials, 68.75% (95% task-cluster interval 43.75% to 93.75%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers shared one Basalt inference slot (build `14a54d7236`) with a 262,144-token context. The endpoint reported MXFP4 and the published pack filename. Its local checksum was unavailable. The DynamoDB recovery used one worker.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. The agent budget was six hours per task and the verifier budget was 30 minutes. Dates are UTC.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- The offline audit checked saved Harbor grades against verifier rewards and reconciled total and passed test counts with the CTRF reports. Each trial records the collected committed patch hash, actual workers and fail-to-pass and pass-to-pass counts. No independent replay was performed.

### 2026-12-26-xhigh-c4-r1

2026-12-26 · Basalt 0.11.0 · MTP (spec 4) and lookup (3) · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/79465ced109f25e1594175b0678861f54e9024b0)

- The four-worker attempt on `dynamodb-toolbox-lazy-recursive-schemas` reached the six-hour agent timeout. The collector excluded the exceptional zero. A fresh single-worker attempt with a different seed on 27 December passed. It fills that slot once. The score includes 10 passes among 15 original grades and this one recovery.
