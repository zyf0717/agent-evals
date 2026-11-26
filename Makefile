PY ?= python3
MODEL_CONFIG := configs/halogen-flash-next.json
BENCH_CONFIG := configs/swe-bench-pro-v2.json

.PHONY: test pytest receipt smoke fetch manifest render collect

test:
	$(PY) -m unittest discover -s tests -q

# pytest via uv (ephemeral env; unittest path above needs nothing)
pytest:
	uv run --with pytest -- python -m pytest

receipt:
	$(PY) scripts/receipt.py --config $(MODEL_CONFIG)

smoke:
	$(PY) scripts/smoke.py --config $(MODEL_CONFIG)

smoke-dry:
	$(PY) scripts/smoke.py --config $(MODEL_CONFIG) --dry-run

fetch:
	$(PY) scripts/fetch_tasks.py --out-dir tasks

manifest:
	$(PY) scripts/build_manifest.py --model-config $(MODEL_CONFIG) \
		--bench-config $(BENCH_CONFIG) --tasks $(T_TASKS) --out runs/manifest.jsonl

render:
	$(PY) scripts/render_commands.py --model-config $(MODEL_CONFIG) \
		--bench-config $(BENCH_CONFIG) --manifest $(M_MANIFEST) --out runs/run_commands.sh

collect:
	$(PY) scripts/collect.py --manifest $(M_MANIFEST) --jobs-root runs --out runs/results.json
