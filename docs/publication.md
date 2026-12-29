# Publish a benchmark study

The exporter reads completed run artifacts offline and writes one immutable
study under the selected benchmark’s `studies/` directory. Keep service
receipts, private source manifests and all raw artifacts under ignored paths
such as `runs/`. Public metadata describes settings and provenance. Raw
artifact hashes identify the selected evidence without disclosing its paths
or contents.

## Select the final verdicts

Create a JSON study manifest with three top-level fields.

- `metadata` follows the [public study schema](../benchmarks/schemas/study.schema.json).
  Organize each study around one model artifact and evaluation question.
  Give each run an ID, cohort and reporting group. Set `model.hardware` to the
  default inference hardware and override it with `runs[].hardware` when needed.
  Record the engine and version in `runs[].engine`. Use a separate cohort
  when settings or the verification protocol change. A cohort may pool
  multiple runs with the same settings. Document trial-specific protocol
  adjustments and any unknown historical settings in the run notes.
  Record requested settings under `sampling`. Report any differences or
  gaps in client or server evidence in the notes, following the
  [protocol](protocol.md#settings-and-reproducibility).
- `task_ids` points to a JSON array of upstream task IDs, relative to the
  manifest. Set `metadata.task_set_sha256` to the SHA-256 of the sorted
  IDs joined by LF with a trailing LF.
- `sources` maps each public run ID to a `primary` source and, where needed,
  `recoveries`. Each source has a `path` relative to `--runs` and may have
  `format`. The default reads `results.json` from a completed wave and checks
  scored rows against the raw Harbor verifier. `harbor` reads the legacy
  Harbor jobs layout. `replay` reads the clean verifier report alongside the
  original patch attempts used for timing.

Recovery sources fill only slots without a valid primary score. When two
recovery sources score the same slot, select the accepted attempt in the
private input before export. Failed and inconclusive infrastructure retries
leave the slot unscored. A clean verifier failure is a valid final verdict
and belongs in the denominator.

For an agent exit already adjudicated in a scorecard, export the recorded
verdict. For a new adjudication, place the exact
`{"task_id": "...", "trial": 1, "reward": 1}` in the scorecard source's `reviews`
array after checking that the retained verifier returned that reward. The
exporter checks the raw result and the agent exit type. If a continuation
scorecard already folded in documented retries, list each recovered key in
the primary source's `retained_recoveries` as `["task_id", 1]`.
Record the reason in the run notes. The CSV marks retries, clean replays and
reviewed agent exits on the relevant final trial rows.

## Generate and check the public files

```sh
BENCHMARK=benchmarks/swe-bench-pro-v2-hard51
uv run --locked agent-evals publish-study runs/publication/study.json --runs runs --out "$BENCHMARK"
uv run --locked agent-evals index-studies "$BENCHMARK"
uv run --locked agent-evals index-studies "$BENCHMARK" --check
```

The check regenerates summaries, checksums, study pages and the index from
public metadata and CSVs. `trials.csv` includes the expected slots. A missing
or infrastructure-error row carries only identity and outcome. Request timing
aggregates cover completed responses with recorded timings.
The three hashes, where present, identify the selected Harbor result, its
verdict source and the trajectory used for numeric timing. The published data
supports reconstruction of the reported scores and rates.

Review the diff and reconcile each cohort against its source verdicts before
opening the publication PR. Revisions use a new study ID, a `supersedes` link
and changelog notes. The index lists the current revision of each study.
Historical revisions are available through the supersedes links. Once the PR
is reviewed and merged, tag the merged snapshot on the default branch and use
that tag in release and citation links.

### DeepSWE-mini studies

Use the same commands with `BENCHMARK=benchmarks/deepswe-mini`. Set
`task_set` to `DeepSWE-mini`, use [the 16 task IDs](../tasks/deepswe-mini.json)
and copy `dataset_revision` and `protocol.official_repo_sha` from the
[pinned config](../configs/deepswe-mini.json) into `dataset_revision`
and `benchmark_sha`, respectively. Both indexes check the upstream
revision and task list.

Use scorecard sources for primary and recovery attempts. The exporter checks
the separate verifier’s saved reward, CTRF totals and artifact collection.
The trial CSV includes the committed patch hash, worker count, and fail-to-pass
and pass-to-pass counts. Workers reflect the configuration at dispatch.
Keep the original jobs for resumed runs so the exporter can match copied
results to their source. Document any change in worker count or seed.
The offline audit does not rerun the verifier. Check receipts, dependency
locks, task files and client sampling against the private run artifacts.

For the 27 December Basalt adjudication, the primary source sets
`manual_timeout` to the run-relative path of the cutoff record. The record
identifies the trial by `task_id` and `trial`, records HEAD as `commit`
and gives `last_competing_response_utc` and `manual_stop_utc`. Check these
against the competing trajectory and stop log. The exporter requires a
missing result, an unchanged base commit and at least the upstream budget
of exclusive access. It records `outcome=fail`, `recovery=manual_timeout`
and the cutoff record hash in `verdict_sha256`. This counts as a failure
without a retry, patch, verifier grade or complete telemetry.

To include recorded output and timing, verify the saved trajectory's session and
timestamps against the stopped trial. Set `manual_timeout_trajectory_sha256`
on the primary source to the SHA-256 of `agent/mini-swe-agent.trajectory.json`
beside the cutoff record. The exporter checks the hash and aggregates completed
assistant responses using the same token and timing fields as for graded trials.
The failure contributes to token averages, decode and prefill rates, and cache
statistics. The interrupted request and separate context compaction calls are
excluded. Agent duration remains blank because Harbor never finalized it.

For a reproduced hang caused by a submitted patch, record the decision in
`model-failure.json` in the primary DeepSWE-mini run directory. Include
`task_id`, `trial`, `classification: "model_failure"`, `outcome: "fail"`,
the committed `patch_sha256` and a `reason` explaining the reproduction.
The exporter applies it before retries only to an ungraded
`VerifierTimeoutError` with that patch. It preserves the raw scorecard,
hashes the decision in `verdict_sha256` and sets `recovery=model_failure`.
The trial retains its telemetry and patch hash with blank test counts.
Dashboard counts of manually adjudicated timeouts include these failures.

See [DeepSWE-mini scoring](deepswe-mini.md#published-comparisons) for
coverage and weighting. The trial and pooled counts include unbalanced
repeats. A study group containing an incomplete run has a blank task score.
The dashboard selects complete runs individually.

## Regenerate the Qwen4 throughput table

`make hard51-throughput` updates the root README from the pinned study's
audited trials and [runner times](../benchmarks/swe-bench-pro-v2-hard51/runner_times.csv).
Each interval runs from first dispatch to last completion, including gaps.
The table sums the high and xhigh intervals before dividing the counts by
wall hours. CI checks the generated table.

To refresh the CSV from the private study manifest and `attempts.jsonl`
journals, run the following from the checkout. Each selected launch must
cover all 51 tasks once with no reused attempts.

```sh
python3 -m scripts.hard51_charts.throughput --manifest runs/publication/strata-revision-20261212.json
```

## Regenerate the charts

Run `make charts` from the repository root with Python 3.12 or later.
The three [article chart scripts](../scripts/hard51_charts/) read the two pinned
public studies. They write five standalone HTML files and the blog's
`hard51.csv` to the [charts directory](../benchmarks/swe-bench-pro-v2-hard51/charts/).
Run `make chart-site` with npm installed to stage the HTML and the
locked Plotly.js bundle in `build/hard51-chart-site/` for browser previews.
After validation passes on `main`,
GitHub Pages publishes the staged files at the [chart site](https://yifei.sg/agent-evals/qwen4-pooled-effort.html).
The blog embeds these published files by URL.

| Chart generator | Article outputs |
| --- | --- |
| `effort.py` | Qwen4 pooled high versus xhigh |
| `repositories.py` | Halogen repository outcomes, Qwen4 repository outcomes with an effort selector, and the per-task CSV |
| `leaderboard.py` | Halogen leaderboard and Qwen4 leaderboard including Halogen |

Pooled rates divide passes by scored trials. The effort card also counts
distinct tasks scored at both efforts, with any passing trial counting as a
pass for that task and effort. Repository charts follow the pinned task list
in manifest order. The CSV retains the original `qwen4` column for the
6 December xhigh run alongside the pooled columns.

The article and cumulative leaderboards default to **±1 SD**. Whiskers
extend one sample standard deviation of the individual run scores on
either side of the aggregate score, limited to 0–100%. Each run contributes
equally to the SD. **Min–max** shows the lowest and highest run scores.
Both modes require at least two local runs and describe run variability.
Neither is a confidence interval.

The articles use the [7 December 2026 Scale snapshot](../scripts/hard51_charts/scale-hard-2026-12-07.csv)
for comparison models.
The publication workflow regenerates the files and checks them against the committed snapshots.

### Cumulative results

[The cumulative generator](../scripts/hard51_charts/cumulative.py)
reads both study indexes. Refresh each changed index first. Run `make charts`
to rebuild the root README table, [dashboard](https://yifei.sg/agent-evals/cumulative.html)
and both benchmarks’ task and run CSVs. `make chart-site` stages the site
under `build/hard51-chart-site/`. The original `hard51-charts` and
`hard51-chart-site` targets remain available.

The dashboard joins configurations by model, effort and approximate
precision. It computes scores independently from current mini-swe-agent
studies for each benchmark. HARD-51 pools scored trials. DeepSWE-mini
averages task rates across the complete runs. The leaderboard selector
opens the matching section in Task outcomes and collapses the other.
You can still toggle either section to compare both benchmarks.
The whisker selection applies to both benchmarks. Run variability can
include differences across checkpoints, engines and settings in a group.
The task matrix shares column headings across both sections.
Q4 includes mixed-precision checkpoints such as
[Halogen v2](https://huggingface.co/peonist-ai/halogen-qwen3.8-flash-next#precision)
at 4.16 bits per weight on average. Add new precision labels to `QUANT_GROUPS`
in the generator. Unmapped checkpoints keep their original labels.

The cumulative tables show the newest models first, top to bottom in the
summary and left to right in the task matrix. Add each model's first
public release date and source to `MODEL_RELEASES` in the generator.
Undated models follow in alphabetical order. Later checkpoints and runs
keep the model's position. The leaderboard bars rank by pass rate.

The cumulative report uses sky blue for xhigh and royal blue for high.
The sun or moon switches between Light and Dark. The standalone
page follows the system appearance until the reader chooses a theme.

Expand Q4 in the summary to see individual checkpoints. Expand a leaderboard
row for results by exact quantization, engine build, hardware and concurrency.
Both CSVs retain exact quantizations. Select **Show all models** to include
Scale scores on HARD-51. DeepSWE-mini has separate filters for published
mini-swe-agent and all-agent comparisons. Its [CSV exports](../benchmarks/deepswe-mini/charts/)
are staged in `deepswe-mini/` alongside the existing HARD-51 files at the site root.
A new Basalt study using the same Qwen4 NVFP4 pack and protocol
joins the existing Basalt-Ada results automatically. Keep each study's
original ID and evidence.
The [run CSV](../benchmarks/swe-bench-pro-v2-hard51/charts/cumulative-runs.csv)
identifies each run by study and run ID.

For runs with the same model, exact quantization and effort, the generator checks the
artifact URL, context size, benchmark revision, task set, agent, runner,
requested sampling (including any token cap) and verifier.
Reuse the pinned artifact URL and verifier description for matching runs.
Replay harness revisions may differ. The historical Flash-Next xhigh and
Qwen4 UD-IQ4_XS high pools include both direct and replay grades.
Review server-side budgets separately because they may appear only in notes.

The task CSV uses `quantization` in place of `engine`. Token means include
all scored attempts, including failures. If any scored attempt lacks an output count,
its task and the overall card omit the token average. The article charts and
`hard51.csv` remain pinned to their studies.

### Embed a cumulative section

Copy a link from **Embed** in the report footer and use it as the iframe
`src`. The three fragments are `#embed-summary`, `#embed-leaderboard` and
`#embed-repositories`. The original `#leaderboard` and `#repositories` links
still jump to headings in the full report. Use
`cumulative.html?benchmark=deepswe-mini#embed-leaderboard` to select
DeepSWE-mini initially. The standalone task embed opens both benchmarks.

```html
<iframe class="hard51-chart" title="HARD-51 leaderboard"
        src="https://yifei.sg/agent-evals/cumulative.html#embed-leaderboard"
        style="width: 100%; border: 0" height="540" loading="lazy"></iframe>
```

The blog's `hard51-frames.js` resizes these frames and syncs their theme.
Other hosts can use the same [frame.js](../scripts/hard51_charts/frame.js)
messages. Each frame reports `{hard51Height}` in pixels as rows expand or
collapse and accepts `{hard51Theme: "light"}` or `{hard51Theme: "dark"}`
from its parent.

### Freeze a report for an article

Use a release URL to keep the original text, styles, interactions and CSVs
when the live report changes. The first snapshot is
[hard51-2026-12-26-report](https://yifei.sg/agent-evals/snapshots/hard51-2026-12-26-report/cumulative.html).
Append any of the three embed fragments to that URL. For example, in the blog

```liquid
{% include hard51-chart.html file="snapshots/hard51-2026-12-26-report/cumulative.html#embed-repositories" title="HARD-51 repository outcomes" %}
```

Push a new `hard51-*` or `deepswe-mini-*` tag on the merged publication commit. Tag creation
requests a Pages rebuild from `main`. Each build copies the tagged
`cumulative.html`, its benchmark CSVs and `frame.js` into `snapshots/<tag>/` without
regenerating them. Both colour schemes remain available. External links
still lead to their original destinations.

Keep published tags immutable. Moving or deleting one changes or removes
its snapshot on the next build. For local previews, use a full checkout
with tags. Only tags merged into the checkout from `7aca8bb` onwards qualify.

### Qwen4 concurrency timelines

The [LLM utilization](https://yifei.sg/agent-evals/qwen4-llm-timeline.html)
and [worker timelines](https://yifei.sg/agent-evals/qwen4-worker-timeline.html)
require the local C1–C4 run logs. Generate both with the
[timeline scripts](running.md#plot-worker-timelines) using the same four
`--run` groups. Commit the two HTML files in the charts directory.
`make hard51-chart-site` copies them unchanged.

### C4 output throughput

The [C4 output timeline](https://yifei.sg/agent-evals/c4-output-timeline.html)
compares Strata and Halogen in windows of 0.5% of each run’s elapsed time.
Each row uses its own peak rate. [Regenerate the chart](running.md#compare-total-output-tokens-per-second)
from the local run logs and copy only the HTML to
`charts/c4-output-timeline.html`.
