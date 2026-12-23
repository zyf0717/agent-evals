# Benchmark protocol and reporting

This repository produces auditable reruns for independent regrading and
third-party trackers such as deepswe.dev and llm-stats. Scale runs its own SEAL
evaluations. Report these results as independent reruns on self-hosted
endpoints and disclose the local runner and any protocol changes.

## Task source and controls

The official `scaleapi/SWE-bench_Pro-os` tree at `protocol.official_repo_sha`
defines the task timeouts, test scripts, and parsers. The commit is pinned in
the [benchmark config](../configs/swe-bench-pro-v2.json).

The pinned `v2/tasks/` directory contains 642 tasks. Hugging Face supplies
the split IDs, and the checked-in HARD-51 IDs from its `hard` config match
the pinned tree's `v2/hard51_ids.txt`.

Scale's release gate (`v2/GATE.md` in the pinned checkout) ran Harbor 0.22 on
Modal. The oracle resolved all 642 tasks and the empty-patch control resolved
zero. Reproduce the expected oracle (`-a oracle`) and empty-patch (`-a nop`)
rewards on a pilot subset before trusting model scores.

Local runs use Harbor 0.27 with Docker on bare metal and default to
mini-swe-agent 2.4.6. See the [agent options](running.md#choose-an-agent).
HARD-51 tasks set a 50-minute base agent timeout. The default multiplier of
2.5 gives mini-swe-agent up to 125 minutes of agent execution with uncapped
steps and cost.
During the agent phase, Harbor limits egress to the model endpoint. The
standard verifier grades the final container state using each task's
`tests/run_script.sh` and `parser.py`. The serial recovery workflow captures
the model patch and grades it in a fresh container.

The GTi13 Docker pilot used mini-swe-agent 2.4.6 and produced verifier output
for all 311 required NodeBB tests. The oracle and empty-patch controls returned
rewards of 1.0 and 0.0. The Qwen4 `high` trial returned 0.0 with one failing
test. Those artifacts are in `runs/local-qwen4-gti13-20261206/` on GTi13.

## Settings and reproducibility

- Take a receipt before each run. It captures `/health`, `/v1/models` and
  cache counters. Strata, Basalt and Basalt-Ada expose JSON at `/metrics`,
  Halogen uses `/cache` and [Crucible](crucible.md) uses
  `/v1/crucible/kv-pool`. Halogen's documented
  default enables prompt caching. Use the receipt to establish the actual
  cache mode, which can affect both speed and exactness.
- For Gufo, the harness detects `owned_by: gufo` in `/v1/models`, reads the
  build, session count, context and sampling defaults from `/props`, and
  records the Prometheus prefix cache query and hit counters from `/metrics`.
  These totals cover tokens across the server. Use trajectory timings for
  per-trial cache reuse when other clients share the endpoint.
- Keep the generated manifest and its explicit seeds. Task and trial order is
  deterministic. Seeds identify trials for bookkeeping, while model sampling
  remains stochastic.
- The receipt's `sampling` and `sampling_fingerprint` describe the requested
  configuration. Rendering checks that fingerprint. Review the generated Harbor
  commands before launch. Mini-swe-agent receives the configured sampling
  options through LiteLLM. The Codex wrapper forwards only reasoning effort.
  Older mini-swe-agent runs explicitly set only effort and relied on defaults
  for the remaining settings.
- After a wave, inspect `trajectory_sampling` in `agent-evals metrics`.
  Each setting counts completed trials where the recorded client value
  matched, differed or was unobserved. Missing trajectories count as
  unobserved. Confirming what the inference server actually applied requires
  server evidence.
- The Qwen4 configs use the model's thinking-mode defaults of temperature
  1.0, `top_p` 0.95, and `top_k` 20. Report the configured `reasoning_effort`
  and confidence intervals with the scores.

Prior pilots, effort comparisons, and infrastructure recovery are documented
in the [run records](../records/).

## Verdicts and uncertainty

Count a binary verifier reward from a clean trial. Only a
`NonZeroAgentExitCodeError` can be adjudicated, and its reviewed reward must
match the verifier. A failed Harbor process or a verifier exception leaves
the trial unscored. Clean patch replays use the replay verifier's verdict.

Group pass rates divide total passes by scored trials. Each bootstrap draw
resamples scored tasks with replacement, including each sampled task's full
set of scored trials, then recomputes that ratio. The paired effort comparison
averages per-task differences over tasks scored at both efforts. Both use
2,000 draws with seed 0 and report the middle 95%.
