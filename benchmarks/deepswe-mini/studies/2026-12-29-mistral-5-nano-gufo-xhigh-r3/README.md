# Mistral 5 Nano at xhigh effort on Gufo (29 December 2026)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/gufo-org/gufo/tree/3b440f2445c2901626220821dc0f0ebb7b6a52c1)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-29-xhigh-c4-r3 | 12/16 | 0 | 0 | 75.00% |

### Across runs

- **xhigh** · 12/16 scored trials, 75.00% (95% task-cluster interval 56.25% to 93.75%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers used four Gufo sessions with the NemoChonk 0.1.0 extension. The two UD-Q4_K_XL shards and Q8_0 MTP draft matched the recorded hashes from the second run on 27 December.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. The agent budget was six hours per task and the verifier budget was 30 minutes. Dates are UTC.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- The offline audit checked saved Harbor grades against verifier rewards and reconciled total and passed test counts with the CTRF reports. Each trial records the collected committed patch hash, actual workers and fail-to-pass and pass-to-pass counts. Scores use the original verifier results.
- The run requested xhigh effort, mapped to native max. DynamoDB started last and was the only task to exceed three hours of agent time.

### 2026-12-29-xhigh-c4-r3

2026-12-29 · Gufo 0.45.0 (3b440f2) · Q8_0 MTP · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/6a916ba23788cd968074901ddd236baf1b10ab24)

- DynamoDB passed after 3 hours 7 minutes of agent time, including all 37 new tests and 1,267 regression tests.
- The trial CSV counts 2,321,835 output tokens. Adding 85,636 tokens from 13 context summaries brings the total to 2,407,471, matching the engine counter.
