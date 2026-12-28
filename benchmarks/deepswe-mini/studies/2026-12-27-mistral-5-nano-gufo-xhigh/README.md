# Mistral 5 Nano at xhigh effort on Gufo (27 December 2026)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/gufo-org/gufo/tree/3b440f2445c2901626220821dc0f0ebb7b6a52c1)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-27-xhigh-c4-r1 | 13/16 | 0 | 4 | 81.25% |
| 2026-12-27-xhigh-c4-r2 | 11/16 | 0 | 0 | 68.75% |

### Across runs

- **xhigh** · 24/32 scored trials, 75.00% (95% task-cluster interval 59.38% to 90.62%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers used four Gufo sessions with the NemoChonk 0.1.0 extension. The run configuration maps xhigh to native max effort. Both runs used the same two UD-Q4_K_XL shards and Q8_0 MTP draft from the pinned revision. The recorded file hashes matched across the restart and repeat.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. The agent budget was six hours per task and the verifier budget was 30 minutes. Dates are UTC.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- The offline audit checked saved Harbor grades against verifier rewards and reconciled total and passed test counts with the CTRF reports. Each trial records the collected committed patch hash, actual workers and fail-to-pass and pass-to-pass counts. No independent replay was performed.

### 2026-12-27-xhigh-c4-r1

2026-12-27 · Gufo 0.45.0 (3b440f2) · Q8_0 MTP · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/6a916ba23788cd968074901ddd236baf1b10ab24)

- A power interruption cancelled four trials before verification. The resumed run kept eight completed grades, restarted Expr, Koota, SCC and Termenv, and ran the four pending tasks. All original seeds were preserved. The four retries passed. Timing covers only the selected attempts.
- Agent execution exceeded three hours on Expr, Valibot and DynamoDB. All three passed within the local six-hour budget.

### 2026-12-27-xhigh-c4-r2

2026-12-27 · Gufo 0.45.0 (3b440f2) · Q8_0 MTP · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/6a916ba23788cd968074901ddd236baf1b10ab24)

- Agent execution exceeded three hours on Koota and DynamoDB. Koota passed and DynamoDB failed. Both finished within the local six-hour budget.
