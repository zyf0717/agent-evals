PY ?= python3
MODEL_CONFIG := $(firstword $(wildcard configs/local/qwen4-35b-a3b.json) configs/qwen4-35b-a3b.json)
BENCH_CONFIG := $(firstword $(wildcard configs/local/swe-bench-pro-v2.json) configs/swe-bench-pro-v2.json)
# RUN: run id keying every artifact of one run under runs/<RUN>/. Required for
# manifest/render/collect; optional for receipt (writes to receipts/ if unset).
RUN ?=
# Optional: override bench-config trials (e.g. TRIALS=1 for a single-pass wave)
TRIALS ?=
# Optional: choose mini-swe-agent or codex for render.
AGENT ?=

ifeq ($(TRIALS),)
TRIALS_FLAG :=
else
TRIALS_FLAG := --trials $(TRIALS)
endif

.PHONY: test pytest receipt smoke smoke-dry fetch manifest render collect

test:
	$(PY) -m unittest discover -s tests -q

# pytest via the locked dev extra (unittest path above needs nothing)
pytest:
	uv run --locked --extra dev python -m pytest

receipt:
ifeq ($(RUN),)
	$(PY) scripts/receipt.py --config $(MODEL_CONFIG)
else
	$(PY) scripts/receipt.py --config $(MODEL_CONFIG) --out runs/$(RUN)/receipt.json
endif

smoke:
	$(PY) scripts/smoke.py --config $(MODEL_CONFIG)

smoke-dry:
	$(PY) scripts/smoke.py --config $(MODEL_CONFIG) --dry-run

fetch:
	$(PY) scripts/fetch_tasks.py --out-dir tasks

# Pass free text through the environment so Make and the shell leave it literal.
manifest: override export TELEGRAM_LABEL := $(value TELEGRAM_LABEL)
manifest:
	@test -n "$(RUN)" || { echo "usage: make manifest RUN=<run-id> T_TASKS=tasks/hard51.json [TRIALS=1]"; exit 2; }
	$(PY) scripts/build_manifest.py --model-config $(MODEL_CONFIG) \
		--bench-config $(BENCH_CONFIG) $(if $(T_TASKS),--tasks $(T_TASKS)) --run-id $(RUN) $(TRIALS_FLAG) \
		$(if $(TELEGRAM_LABEL),--telegram-label="$$TELEGRAM_LABEL")

render:
	@test -n "$(RUN)" || { echo "usage: make render RUN=<run-id>  (uses runs/$(RUN)/manifest.jsonl + receipt.json)"; exit 2; }
	$(PY) scripts/render_commands.py --model-config $(MODEL_CONFIG) \
		--bench-config $(BENCH_CONFIG) \
		$(if $(AGENT),--agent "$(AGENT)") \
		--manifest runs/$(RUN)/manifest.jsonl \
		--receipt runs/$(RUN)/receipt.json \
		--out runs/$(RUN)/run_commands.sh

collect:
	@test -n "$(RUN)" || { echo "usage: make collect RUN=<run-id>"; exit 2; }
	$(PY) scripts/collect.py --manifest runs/$(RUN)/manifest.jsonl \
		--out runs/$(RUN)/results.json

.PHONY: hard51-throughput
hard51-throughput:
	$(PY) -m scripts.hard51_charts.throughput

.PHONY: charts hard51-charts
charts hard51-charts:
	$(PY) scripts/hard51_charts/effort.py
	$(PY) scripts/hard51_charts/repositories.py
	$(PY) scripts/hard51_charts/leaderboard.py
	$(PY) scripts/hard51_charts/cumulative.py

.PHONY: chart-site hard51-chart-site
chart-site hard51-chart-site:
	npm ci --ignore-scripts --no-audit --no-fund --prefix scripts/hard51_charts
	mkdir -p build/hard51-chart-site/deepswe-mini
	cp benchmarks/swe-bench-pro-v2-hard51/charts/* scripts/hard51_charts/frame.js build/hard51-chart-site/
	cp build/hard51-chart-site/cumulative.html build/hard51-chart-site/index.html
	cp benchmarks/deepswe-mini/charts/*.csv build/hard51-chart-site/deepswe-mini/
	$(PY) scripts/hard51_charts/snapshots.py
	cp scripts/hard51_charts/node_modules/plotly.js-cartesian-dist-min/plotly-cartesian.min.js build/hard51-chart-site/
	cp scripts/hard51_charts/node_modules/plotly.js-cartesian-dist-min/LICENSE build/hard51-chart-site/plotly-LICENSE.txt
