# SWE-bench Pro v2 HARD-51

Independent reruns on the 51-task HARD subset of SWE-bench Pro v2.
Use cohort metadata to check comparability across engine builds, decoding settings, effort levels, concurrency and recovery protocols.

[Benchmark protocol](../../docs/protocol.md) · [Results CSV](results.csv) · [Study metadata schema](../schemas/study.schema.json)

## Studies

- [Halogen Qwen3.8-Flash-Next on HARD-51](studies/2026-11-28-qwen3.8-flash-next/)
- [Qwen4-35B-A3B on Strata on HARD-51](studies/2026-12-12-qwen4-35b-a3b-strata/)

## Cohort results

| Study | Cohort | Passed / scored | Unscored | Recovered | Pass rate |
| --- | --- | ---: | ---: | ---: | ---: |
| [2026-11-28-qwen3.8-flash-next](studies/2026-11-28-qwen3.8-flash-next/) | 2026-11-27 | 44/51 | 0 | 20 | 86.27% |
| [2026-11-28-qwen3.8-flash-next](studies/2026-11-28-qwen3.8-flash-next/) | 2026-12-06 | 42/51 | 0 | 3 | 82.35% |
| [2026-11-28-qwen3.8-flash-next](studies/2026-11-28-qwen3.8-flash-next/) | 2026-12-09 | 44/51 | 0 | 0 | 86.27% |
| [2026-12-12-qwen4-35b-a3b-strata](studies/2026-12-12-qwen4-35b-a3b-strata/) | 2026-12-06-high | 41/51 | 0 | 7 | 80.39% |
| [2026-12-12-qwen4-35b-a3b-strata](studies/2026-12-12-qwen4-35b-a3b-strata/) | 2026-12-06-xhigh | 42/51 | 0 | 37 | 82.35% |
| [2026-12-12-qwen4-35b-a3b-strata](studies/2026-12-12-qwen4-35b-a3b-strata/) | 2026-12-08-high-mtp | 32/51 | 0 | 1 | 62.75% |
| [2026-12-12-qwen4-35b-a3b-strata](studies/2026-12-12-qwen4-35b-a3b-strata/) | 2026-12-09-high-dflash2 | 33/51 | 0 | 0 | 64.71% |
| [2026-12-12-qwen4-35b-a3b-strata](studies/2026-12-12-qwen4-35b-a3b-strata/) | 2026-12-09-high-suffix | 33/51 | 0 | 0 | 64.71% |
| [2026-12-12-qwen4-35b-a3b-strata](studies/2026-12-12-qwen4-35b-a3b-strata/) | 2026-12-09-xhigh-suffix | 45/51 | 0 | 0 | 88.24% |
| [2026-12-12-qwen4-35b-a3b-strata](studies/2026-12-12-qwen4-35b-a3b-strata/) | 2026-12-10-xhigh-dflash2 | 42/51 | 0 | 0 | 82.35% |
| [2026-12-12-qwen4-35b-a3b-strata](studies/2026-12-12-qwen4-35b-a3b-strata/) | 2026-12-11-xhigh-dflash2-c2 | 42/51 | 0 | 0 | 82.35% |
| [2026-12-12-qwen4-35b-a3b-strata](studies/2026-12-12-qwen4-35b-a3b-strata/) | 2026-12-12-high-dflash2-c2 | 36/51 | 0 | 0 | 70.59% |
