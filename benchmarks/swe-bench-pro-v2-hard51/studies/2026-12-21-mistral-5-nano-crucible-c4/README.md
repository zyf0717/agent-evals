# Mistral 5 Nano on Crucible with four workers

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://github.com/zyf0717/agent-evals/blob/3faf4ad8026dd28f263c00bed573a0aa8b9819d2/docs/crucible.md)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-19-high-crucible-0.49.0-c4 | 38/51 | 0 | 51 | 74.51% |
| 2026-12-20-high-crucible-0.51.2-c4 | 44/51 | 0 | 51 | 86.27% |
| 2026-12-21-high-crucible-0.51.4-c4 | 40/51 | 0 | 51 | 78.43% |

### Across runs

- **high** · 122/153 scored trials, 79.74% (95% task-cluster interval 71.24% to 87.58%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Each Crucible version ran the same 51 tasks once at high effort. The pooled rate describes all three runs. Changes in token budgets, caching and speculation prevent attributing score differences to engine versions alone.
- Four offline workers shared eight server streams on an AMD Ryzen AI Max+ 395 with 128 GB of unified memory. The [Mistral 5 Nano Preview checkpoint](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview/tree/9cd610c3f4de49ebdaed5ca745acee74757713d6) used Crucible’s default mixed quantization. The model context field gives the largest configured window. Each run lists its own limits.
- Dates use the original UTC start, including for resumed runs. Each task contributes one final attempt per run. Timings exclude interrupted attempts and independent replay.
- Docker ran mini-swe-agent from an offline bundle. Its dependency lock SHA-256 was `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`.
- Element `66d0b318` used an 8 GiB memory limit in all three runs. The standard limit was 4 GiB.
- All five requested sampling settings matched the recorded client configuration on all 153 trials. Server-side application of each setting was not independently verified.
- The independent verifier graded each saved patch in a fresh container. Its reward determines the score. The required-test audit is a separate diagnostic.
- Patch hashes identify the actual replay inputs. The Recovered column includes every scored replay. Trial timing and result hashes come from the original agent run. Verdict hashes identify the individual replay results.
- All 153 replay rewards matched the original verdicts. The 15 inconclusive required-test reports were all on failed replays. Those failures count in the denominator.
- [Original and replay outcomes, audit status and evidence hashes](../../replays/2026-12-21-mistral-5-nano-crucible-c4.csv) · SHA-256 `c7c591eb29da9445d6d25589baad81beba8e6f4b5e2d4aa0a6e7553b8735bff1`.

### 2026-12-19-high-crucible-0.49.0-c4

2026-12-19 · Crucible 0.49.0 · Built-in MTP · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/b1b1f61b4136669a34d696ea0c414daf814fd63b)

- The server allowed 262,144 context tokens and 16,384 output tokens. Persistent state was disabled. This run used the stock plugin with no external draft overlay.
- The harness revision links to the base commit. The run also used the [Crucible receipt support](https://github.com/zyf0717/agent-evals/blob/4fef115a1d51ddf1df073314befe09a0a35b3f25/src/agent_evals/receipts.py) added later.
- The original run passed 38/51. The independent replay agreed on 51 tasks. The separate required-test audit was inconclusive on 7 scored replays.

### 2026-12-20-high-crucible-0.51.2-c4

2026-12-20 · Crucible 0.51.2 · W4 MTP draft overlay and suffix lookup 7 · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/b1b1f61b4136669a34d696ea0c414daf814fd63b)

- The [0.51.2 deployment](https://github.com/zyf0717/agent-evals/blob/4fef115a1d51ddf1df073314befe09a0a35b3f25/docs/crucible.md) allowed 524,288 context tokens and 32,768 output tokens, with reply-state reuse, a 4 GiB conversation cache and 64 GiB of persistent state.
- After Docker image cleanup interrupted the run, the continuation retained 11 completed trials and ran the remaining 40. The harness revision links to the base commit with the same receipt changes as the first run.
- The original run passed 44/51. The independent replay agreed on 51 tasks. The separate required-test audit was inconclusive on 3 scored replays.

### 2026-12-21-high-crucible-0.51.4-c4

2026-12-21 · Crucible 0.51.4 · W4 MTP draft overlay and suffix lookup 7 · high · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/4fef115a1d51ddf1df073314befe09a0a35b3f25)

- The [0.51.4 deployment](https://github.com/zyf0717/agent-evals/blob/3faf4ad8026dd28f263c00bed573a0aa8b9819d2/docs/crucible.md) kept the 524,288-token context, 32,768-token output limit and reply-state reuse. It enabled automatic answer room, session replay, slot resume and tool-tail extension. Idle KV shrink and the optional EXL3 trunk were disabled.
- After a host reboot, the continuation retained 42 completed trials, restarted four interrupted tasks and ran four pending tasks. It also reran Teleport `2b15263e` after a container exit left no patch. The replacement patch passed independent replay.
- The original run passed 40/51. The independent replay agreed on 51 tasks. The separate required-test audit was inconclusive on 5 scored replays.
