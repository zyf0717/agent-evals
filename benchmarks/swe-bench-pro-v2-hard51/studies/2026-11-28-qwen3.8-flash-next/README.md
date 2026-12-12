# Halogen Qwen3.8-Flash-Next on HARD-51

Independent reruns on the SWE-bench Pro v2 HARD-51 subset.
[Pinned upstream task list](https://github.com/scaleapi/SWE-bench_Pro-os/blob/66f92766bba642462d4bbe5479e83f91f9211862/v2/hard51_ids.txt) · [Protocol](../../../../docs/protocol.md) · [Article](https://yifei.sg/jekyll/update/2026/11/28/qwen3.8-flash-next-hard51.html)

[Trial CSV](trials.csv) · [Metadata](metadata.json) · [Summary](summary.json) · [Checksums](checksums.sha256)

## Results

| Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | ---: | ---: | ---: | ---: |
| 2026-11-27 | 44/51 | 0 | 20 | 86.27% |
| 2026-12-06 | 42/51 | 0 | 3 | 82.35% |
| 2026-12-09 | 44/51 | 0 | 0 | 86.27% |

### Across runs

- **xhigh** · 130/153 scored trials, 84.97% (95% task-cluster interval 75.82% to 92.16%).

## Methodology

Pass rate divides passes by scored trials. The 95% intervals resample tasks with replacement and keep all repeated scores for each sampled task together. The paired comparison uses differences in per-task pass rates on shared tasks.

Recovery contributes one final verdict for each recovered trial, including clean verifier failures. Trial rows identify retries, clean replays and reviewed agent exits.

Decode and prefill rates divide total tokens by summed request processing time. End-to-end rates use the full trial wall interval for a single fully timed run without recoveries. Aggregate server decode requires aligned server events. This snapshot publishes those rates only where its trial data provides the denominator. Raw server events and trajectories are private.

- The same 51 tasks were run under three Halogen builds. The pooled result is descriptive across those settings.
- See the [November recovery record](../../../../records/hard51-20261127.md) for the original runner changes.

### 2026-11-27

2026-11-27 · Halogen 0.20.7 · HT4 MTP and n-gram lookup · xhigh · concurrency 3

- Harbor used Podman for the original wave. Ansible image setup overlays and selected Docker retries restored scoring.
- Selected recovery patches were regraded in fresh containers. Teleport retries used reduced Go build parallelism and a longer verifier timeout. Element used 8 GiB.
- The original wave did not record a single harness commit. The protocol links to the pinned upstream task tree and the historical run record.

### 2026-12-06

2026-12-06 · Halogen 0.21.0 · HT4 MTP and n-gram lookup · xhigh · concurrency 3 · [harness revision](https://github.com/zyf0717/agent-evals/tree/dac2677140bc86c03f70afb17993621738522350)

- Two OpenLibrary verdicts came from Docker retries run through a relay. The Element agent exited with an error and its clean replay supplied the final verdict.
- The two OpenLibrary sources cover distinct recovered tasks.

### 2026-12-09

2026-12-09 · Halogen 0.22.4 · HT4 MTP and n-gram lookup · xhigh · concurrency 3 · [harness revision](https://github.com/zyf0717/agent-evals/tree/80f5fadbf8c279a65ee422c7adf1e322807620df)

- The continuation retained one valid serial verdict and launched 50 tasks with three workers.
- The linked commit is the runner base. The run used a local runner revision.
