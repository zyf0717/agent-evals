# Mistral 5 Nano at xhigh effort on Basalt (27 December 2026)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/jesdga95/basalt/releases/tag/v0.11.0)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

Supersedes [2026-12-27-mistral-5-nano-basalt-xhigh-v2](../2026-12-27-mistral-5-nano-basalt-xhigh-v2/).

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-27-xhigh-mixed-r1 | 10/16 | 0 | 0 | 62.50% |

### Across runs

- **xhigh** · 10/16 scored trials, 62.50% (95% task-cluster interval 37.50% to 87.50%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Revision 3 includes the DynamoDB failure in decode, prefill and cache statistics. All 16 trials contribute. The 957 completed assistant responses on DynamoDB account for 549,950 output tokens. The request in flight at cutoff and separate context compaction calls are excluded. The score remains 10/16.
- Workers shared one Basalt inference slot (build `14a54d7236`) with a 262,144-token context. The endpoint reported MXFP4 and the published pack filename. Its local checksum was unavailable.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. The agent budget was six hours per task and the verifier budget was 30 minutes. Dates are UTC.
- All 16 saved trajectories matched the requested client sampling settings. Server-side application was not independently verified.
- The offline audit checked 15 Harbor grades against separate verifier rewards, committed patch hashes and CTRF test counts. DynamoDB received a manual timeout decision because the live trial ended before verification.

### 2026-12-27-xhigh-mixed-r1

2026-12-27 · Basalt 0.11.0 · MTP (spec 4) and lookup (3) · xhigh · concurrency 2 · [harness revision](https://github.com/zyf0717/agent-evals/tree/79465ced109f25e1594175b0678861f54e9024b0)

- All 16 original seeds were preserved across worker changes. The first five tasks finished with one worker. Koota started with one worker and continued when three more tasks started at C4. The pool drained to two workers for the final seven starts. The trial CSV records configured workers at dispatch.
- The six-hour agent budget allows for concurrent workers sharing inference capacity. All 15 verifier-graded trials finished agent execution within the upstream 180-minute budget.
- DynamoDB started at 10:18 UTC with two workers. Yaegi received its last response at 10:27 UTC, leaving DynamoDB as the sole worker. We stopped it at 13:44 UTC after 197 minutes of exclusive access. No changes had been committed or submitted.
- The raw scorecard records 10 passes, five failures and one unscored task. This study counts the manual stop as a sixth failure (10/16). The trial CSV marks it as `manual_timeout` and hashes both the cutoff record and the saved trajectory. Verifier results, patch hash and agent duration remain blank.
- Two diagnostic replays used the pinned verifier in fresh offline containers. The empty committed diff passed 0/37 new tests. The saved uncommitted changes passed 21/37. Both passed 1,267/1,267 regression tests and earned zero. Neither replay contributes an additional trial or replaces the manual decision.
