# Qwen3.8-Flash-Next at xhigh effort on Crucible (31 December 2026)

Independent reruns on the 16-task DeepSWE-mini subset.
[Task tree](https://github.com/datacurve-ai/deep-swe/tree/0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea/tasks) · [Selection](https://huggingface.co/datasets/LocalLLaMA/deepswe-mini/tree/6d8b53d0f6fb988e77a8aaebfd91e3f388232845) · [Protocol](../../../../docs/deepswe-mini.md) · [Engine](https://github.com/jaedync/crucible-strix-halo/tree/986eb9d1169e7678dc3c3526ae8622f01deb7b13)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-31-xhigh-c4-r1 | 9/16 | 0 | 0 | 56.25% |
| 2026-12-31-xhigh-c4-r2 | 8/16 | 0 | 0 | 50.00% |
| 2026-12-31-xhigh-c4-r3 | 12/16 | 0 | 0 | 75.00% |

### Across runs

- **xhigh** · 29/48 scored trials, 60.42% (95% task-cluster interval 41.67% to 79.17%).

## Methodology

Pass rate averages the 16 per-task pass rates. Every contributing run must score all 16 tasks after recovery. Only the separate verifier’s binary reward grades the committed patch. Trials marked `model_failure` count as failures without a verifier grade because the submitted patch reproducibly caused the verifier to hang. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- GTi13 ran four workers against four Crucible slots on EVO-X2. The model used the 4.05bpw_h6_ng6 pack. The local download records identify the linked revision. We did not rehash the weight shards.
- Docker used the offline mini-swe-agent bundle with LiteLLM 1.115.1 and dependency lock SHA-256 `a1d098ef4e7a6b5618c5f65bc89b9b0189d4d075d024f885d3ba67a5af3bfa56`. Task files matched the pinned tree. The agent budget was six hours per task. The verifier budget was 30 minutes. Run dates use the first dispatch in UTC.
- Every selected trajectory matched the requested client sampling settings. Server-side application was not independently verified.
- We checked 47 saved verifier grades against Harbor and the CTRF reports, including one reviewed agent exit. One Koota timeout counts as a model failure without a verifier grade.

### 2026-12-31-xhigh-c4-r1

2026-12-31 · Crucible 0.63.0 · Built-in MTP (draft limit 7) and prompt lookup (7 tokens) · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/cb7f6bdf156b5b0c875d25f7aaf279c89a35442b)

- Koota counts as a model failure. The patch creates a trait per aspect. An isolated replay hung in the `Changed` test at mask 2^30. A diagnostic guard confirmed that the signed shift reached zero and stopped advancing. We excluded diagnostic grades and test counts.
- The Textual agent issued a broad `pkill -f` command and exited with status 143 before committing. The separate verifier graded the empty committed patch zero. We retained that grade after checking all 80 test outcomes. The last command appears in the agent log but not in its saved trajectory.
- DynamoDB passed after 199 minutes of agent time.
- The trial CSV counts 1,931,089 output tokens. The 5 context summaries add 20,723 tokens, leaving 5,491 of the engine counter’s 1,957,303 output tokens outside the saved responses. The server log has three additional turns totaling 5,511 tokens. Its total exceeds the counter by 20 tokens.

### 2026-12-31-xhigh-c4-r2

2026-12-31 · Crucible 0.63.0 · Built-in MTP (draft limit 7) and prompt lookup (7 tokens) · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/cb7f6bdf156b5b0c875d25f7aaf279c89a35442b)

- Koota failed after 192 minutes of agent time.
- The trial CSV counts 2,184,630 output tokens. The 6 context summaries add 28,655 tokens, leaving 38 of the engine counter’s 2,213,323 output tokens outside the saved responses. The server log has one additional 43-token turn. Its total exceeds the counter by five tokens.

### 2026-12-31-xhigh-c4-r3

2026-12-31 · Crucible 0.63.0 · Built-in MTP (draft limit 7) and prompt lookup (7 tokens) · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/cb7f6bdf156b5b0c875d25f7aaf279c89a35442b)

- DynamoDB passed after 189 minutes of agent time.
- The trial CSV counts 2,169,265 output tokens. The 6 context summaries add 22,673 tokens, matching the engine total of 2,191,938.
