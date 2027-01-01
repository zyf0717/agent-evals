# Muse Glimmer 1.5 30B at high effort on Gufo (1 January 2027, run 4)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/gufo-org/gufo/tree/3b440f2445c2901626220821dc0f0ebb7b6a52c1)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2027-01-01-high-c4-r4 | 8/16 | 0 | 0 | 50.00% |

### Across runs

- **high** · 8/16 scored trials, 50.00% (95% task-cluster interval 25.00% to 75.00%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers shared four Gufo sessions with the Muse Glimmer 0.6.1 extension and a 262,144-token context. The endpoint reported INT4. The model link identifies the published checkpoint. The receipts do not confirm the exact local weights or KV precision.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. The agent budget was six hours per task and the verifier budget was 30 minutes. Dates are UTC.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- The offline audit checked saved Harbor grades against verifier rewards and reconciled total and passed test counts with the CTRF reports. Each trial records the collected committed patch hash, actual workers and fail-to-pass and pass-to-pass counts. No independent replay was performed.

### 2027-01-01-high-c4-r4

2027-01-01 · Gufo 0.45.0 (3b440f2) · Draft decoding · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/98e78a3bcf903c1633bb385c34b0d2c6c825a8f0)

- Four workers on GTi13 sent requests to Gufo on EVO-X2. All 16 trajectories recorded high effort. Gufo started with xhigh as its server default.
- The trial CSV accounts for 828,441 output tokens. Three context summaries added 17,153 tokens, matching the increase of 845,594 tokens in the Gufo counter.
