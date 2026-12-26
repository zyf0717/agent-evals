# Mistral 5 Nano at xhigh effort on Basalt with four workers (25 December 2026, run 2)

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://github.com/jesdga95/basalt/releases/tag/v0.11.0)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-12-25-xhigh-offline-c4-r2 | 45/51 | 0 | 51 | 88.24% |

### Across runs

- **xhigh** · 45/51 scored trials, 88.24% (95% task-cluster interval 78.43% to 96.08%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- Four workers shared one inference slot on Basalt 0.11.0 (build `14a54d7236`). The endpoint reported MXFP4 and the filename of the [published pack](https://huggingface.co/jesdga/Mistral-5-Nano-Basalt/blob/3a5683425369909fd2b9cb48fb8793567c6e156b/Mistral-5-Nano-Preview-MXFP4.basalt). The local pack checksum was unavailable.
- This run repeated the [first 25 December run](../2026-12-25-mistral-5-nano-basalt-xhigh-c4/) with fresh trial seeds. Basalt rendered `xhigh` as `max` in the chat template probe. The context was 262,144 tokens with INT8 KV and a 32 GiB conversation cache across four slots.
- Docker ran mini-swe-agent from an offline bundle with dependency lock SHA-256 `b8fdd936cf268987b34bdd34cd0af987d7396776c5f92cfe2285b94e7e4fa962`. Element `66d0b318` used an 8 GiB memory limit instead of 4 GiB.
- Every selected trajectory matched the requested client sampling settings. Server-side application of each setting was not independently verified.
- Independent replays of all 51 saved patches in fresh containers determine the published score. The replay CSV’s original column reports the initial scorecard. All 46 scored verdicts agreed with the final replay.
- The Recovered column includes every scored replay. Trial timing and result hashes come from the selected agent attempts. Verdict hashes identify the replay results. Dates use UTC.
- [Original and replay outcomes, audit status and evidence hashes](../../replays/2026-12-25-mistral-5-nano-basalt-xhigh-c4-r2.csv) · SHA-256 `fdc9a2f6c8c67da210ff79f23909e91c0705f32de372a12ceb64ec45e385da9c`.

### 2026-12-25-xhigh-offline-c4-r2

2026-12-25 · Basalt 0.11.0 · MTP (spec 4) and lookup (3) · xhigh · concurrency 4 · [harness revision](https://github.com/zyf0717/agent-evals/tree/4010f41b7b8f8879da63f3cece4c9aa817f2e3fd)

- The second run started at 17:33 UTC on 25 December. The model wave scored 41 passes and five failures. Five agent exits at the context limit left unscored patches. Replay resolved those with four passes and one failure.
- The initial replay recorded 44/51. On Vuls `ca3f6b1`, two Go compiler panics prevented the scanner package from building. The verifier reported 67 of 80 required tests passing and 13 missing. We excluded this attempt as an infrastructure failure. Its result SHA-256 was `295595aabfd031d5da64e332acd8cd34c3eeb544f05f9355d800f1a9b79e7d1d`.
- A single retry used the same Vuls patch, task checksum and verifier settings. It passed all 166 tests, including all 80 required tests. The replay CSV records the retry result. The other 50 replay verdicts were retained. All 51 final verdicts agree with the saved in-run verifier rewards.
- All 45 passes cleared the required-test audit. Two Ansible patches failed required tests. Dependency resolution or compilation prevented complete reports for Flipt `3d5a345`, `c172805` and `c188284` and Teleport `7744f72`. These four failures count toward the score.
