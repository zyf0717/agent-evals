# Qwen4-35B-A3B at xhigh effort on Basalt (27–28 December 2026)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/jesdga95/basalt/releases/tag/v0.11.0)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-27-xhigh-c3-r1 | 12/16 | 0 | 0 | 75.00% |
| 2026-12-27-xhigh-c4-r1 | 11/16 | 0 | 0 | 68.75% |
| 2026-12-28-xhigh-mixed-r1 | 8/16 | 0 | 2 | 50.00% |

### Across runs

- **xhigh** · 31/48 scored trials, 64.58% (95% task-cluster interval 45.83% to 81.25%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Two to four workers shared one Basalt inference slot (build `14a54d7236`) with a 262,144-token context. The endpoint reported NVFP4. The model link identifies the published pack. The run records do not establish a local file checksum.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. The agent budget was six hours per task and the verifier budget was 30 minutes. Dates are UTC.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- The offline audit checked saved Harbor grades against verifier rewards and reconciled total and passed test counts with the CTRF reports. Each trial records the collected committed patch hash, actual workers and fail-to-pass and pass-to-pass counts. No independent replay was performed.

### 2026-12-27-xhigh-c4-r1

2026-12-27 · Basalt 0.11.0 · DFlash2 (8 tokens) and suffix lookup (3 tokens) · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/f1d20cd41d78ca533964a50536ba775d49be13b5)


### 2026-12-27-xhigh-c3-r1

2026-12-27 · Basalt 0.11.0 · DFlash2 (8 tokens) and suffix lookup (3 tokens) · xhigh · concurrency 3 · [harness revision](https://github.com/zyf0717/agent-evals/tree/f1d20cd41d78ca533964a50536ba775d49be13b5)


### 2026-12-28-xhigh-mixed-r1

2026-12-28 · Basalt 0.11.0 · DFlash2 (8 tokens) and suffix lookup (3 tokens) · xhigh · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/f1d20cd41d78ca533964a50536ba775d49be13b5)

- The first 14 tasks finished with three workers and seven passed. The resumed run kept those grades and restarted the interrupted Valibot and Yaegi trials with two workers and their original seeds. Valibot passed and Yaegi failed. Timing covers only the selected attempts.
