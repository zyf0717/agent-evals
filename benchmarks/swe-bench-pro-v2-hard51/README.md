# SWE-bench Pro v2 HARD-51

Independent reruns on the 51-task HARD subset of SWE-bench Pro v2.
Use cohort metadata to check comparability across engine builds, decoding settings, effort levels, concurrency and recovery protocols.

[Benchmark protocol](../../docs/protocol.md) · [Results CSV](results.csv) · [Study metadata schema](../schemas/study.schema.json)

## Studies by model

[Cumulative results by quantization and effort](https://yifei.sg/agent-evals/cumulative.html)

### Mistral 5 Nano

- MXFP4 + Q4/Q5/Q6 · [Mistral 5 Nano on Crucible with four workers](studies/2026-12-21-mistral-5-nano-crucible-c4/)
- MXFP4 · [Mistral 5 Nano at high effort on Basalt with four workers](studies/2026-12-23-mistral-5-nano-basalt-c4/)
- MXFP4 · [Mistral 5 Nano at high effort on Basalt with four workers (24 December 2026)](studies/2026-12-24-mistral-5-nano-basalt-c4/)
- MXFP4 · [Mistral 5 Nano at xhigh effort on Basalt with four workers (24 December 2026)](studies/2026-12-24-mistral-5-nano-basalt-xhigh-c4/)
- MXFP4 · [Mistral 5 Nano at xhigh effort on Basalt with four workers (25 December 2026)](studies/2026-12-25-mistral-5-nano-basalt-xhigh-c4/)
- MXFP4 · [Mistral 5 Nano at xhigh effort on Basalt with four workers (25 December 2026, run 2)](studies/2026-12-25-mistral-5-nano-basalt-xhigh-c4-r2/)
- MXFP4 · [Mistral 5 Nano at high effort on Basalt with four workers (26 December 2026)](studies/2026-12-26-mistral-5-nano-basalt-c4/)

### Muse Glimmer 1.5 30B

- INT4 · [Muse Glimmer 1.5 30B at xhigh effort on Gufo with four workers](studies/2026-12-23-muse-glimmer-1.5-30b-gufo-c4/)
- INT4 · [Muse Glimmer 1.5 30B at xhigh effort on Gufo with four workers (24 December 2026)](studies/2026-12-24-muse-glimmer-1.5-30b-gufo-c4/)

### Qwen3.8-Flash-Next

- Peonist Halogen v2 checkpoint · [Halogen Qwen3.8-Flash-Next on HARD-51](studies/2026-11-28-qwen3.8-flash-next/)
- Peonist Halogen v2 checkpoint · [Qwen3.8-Flash-Next on Halogen with four workers](studies/2026-12-17-qwen3.8-flash-next-halogen-c4/)
- Peonist Halogen v2 checkpoint · [Qwen3.8-Flash-Next on Halogen 0.23.11 with four workers](studies/2026-12-22-qwen3.8-flash-next-halogen-c4/)

### Qwen4-35B-A3B

- UD-IQ4_XS · [Qwen4-35B-A3B on Strata on HARD-51](studies/2026-12-12-qwen4-35b-a3b-strata/)
- UD-IQ4_XS · [Qwen4-35B-A3B on Strata with setup retries](studies/2026-12-16-qwen4-strata-retries/)
- HT4 · [Qwen4-35B-A3B on Halogen with four workers](studies/2026-12-18-qwen4-halogen-c4/)
- UD-IQ4_XS · [Qwen4-35B-A3B on Strata with one to four workers](studies/2026-12-19-qwen4-strata-offline/)
- UD-IQ4_XS · [Qwen4-35B-A3B on Strata with one to three workers](studies/2026-12-20-qwen4-strata-offline/)
- NVFP4 · [Qwen4-35B-A3B on Basalt-Ada with four workers](studies/2026-12-22-qwen4-basalt-ada-c4/)
- NVFP4 · [Qwen4-35B-A3B at xhigh effort on Basalt-Ada with four workers](studies/2026-12-22-qwen4-basalt-ada-xhigh-c4/)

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
| [2026-12-16-qwen4-strata-retries](studies/2026-12-16-qwen4-strata-retries/) | 2026-12-13-high-c3 | 37/51 | 0 | 2 | 72.55% |
| [2026-12-16-qwen4-strata-retries](studies/2026-12-16-qwen4-strata-retries/) | 2026-12-16-high-c4 | 37/51 | 0 | 7 | 72.55% |
| [2026-12-17-qwen3.8-flash-next-halogen-c4](studies/2026-12-17-qwen3.8-flash-next-halogen-c4/) | 2026-12-17-xhigh-offline-c4 | 39/51 | 0 | 51 | 76.47% |
| [2026-12-18-qwen4-halogen-c4](studies/2026-12-18-qwen4-halogen-c4/) | 2026-12-18-high-offline-c4 | 31/51 | 0 | 0 | 60.78% |
| [2026-12-19-qwen4-strata-offline](studies/2026-12-19-qwen4-strata-offline/) | 2026-12-16-high-offline-c2 | 35/51 | 0 | 51 | 68.63% |
| [2026-12-19-qwen4-strata-offline](studies/2026-12-19-qwen4-strata-offline/) | 2026-12-16-high-offline-c3 | 35/51 | 0 | 51 | 68.63% |
| [2026-12-19-qwen4-strata-offline](studies/2026-12-19-qwen4-strata-offline/) | 2026-12-16-high-offline-c4 | 35/51 | 0 | 51 | 68.63% |
| [2026-12-19-qwen4-strata-offline](studies/2026-12-19-qwen4-strata-offline/) | 2026-12-17-high-offline-c1 | 30/51 | 0 | 51 | 58.82% |
| [2026-12-19-qwen4-strata-offline](studies/2026-12-19-qwen4-strata-offline/) | 2026-12-17-high-offline-c2 | 37/51 | 0 | 51 | 72.55% |
| [2026-12-19-qwen4-strata-offline](studies/2026-12-19-qwen4-strata-offline/) | 2026-12-19-high-offline-c4 | 35/51 | 0 | 51 | 68.63% |
| [2026-12-20-qwen4-strata-offline](studies/2026-12-20-qwen4-strata-offline/) | 2026-12-19-high-offline-c2 | 35/51 | 0 | 51 | 68.63% |
| [2026-12-20-qwen4-strata-offline](studies/2026-12-20-qwen4-strata-offline/) | 2026-12-19-high-offline-c3 | 36/51 | 0 | 51 | 70.59% |
| [2026-12-20-qwen4-strata-offline](studies/2026-12-20-qwen4-strata-offline/) | 2026-12-20-high-offline-c1 | 37/51 | 0 | 51 | 72.55% |
| [2026-12-21-mistral-5-nano-crucible-c4](studies/2026-12-21-mistral-5-nano-crucible-c4/) | 2026-12-19-high-crucible-0.49.0-c4 | 38/51 | 0 | 51 | 74.51% |
| [2026-12-21-mistral-5-nano-crucible-c4](studies/2026-12-21-mistral-5-nano-crucible-c4/) | 2026-12-20-high-crucible-0.51.2-c4 | 44/51 | 0 | 51 | 86.27% |
| [2026-12-21-mistral-5-nano-crucible-c4](studies/2026-12-21-mistral-5-nano-crucible-c4/) | 2026-12-21-high-crucible-0.51.4-c4 | 40/51 | 0 | 51 | 78.43% |
| [2026-12-22-qwen3.8-flash-next-halogen-c4](studies/2026-12-22-qwen3.8-flash-next-halogen-c4/) | 2026-12-22-xhigh-offline-c4 | 43/51 | 0 | 51 | 84.31% |
| [2026-12-22-qwen4-basalt-ada-c4](studies/2026-12-22-qwen4-basalt-ada-c4/) | 2026-12-20-high-offline-c4-r1 | 39/51 | 0 | 51 | 76.47% |
| [2026-12-22-qwen4-basalt-ada-c4](studies/2026-12-22-qwen4-basalt-ada-c4/) | 2026-12-21-high-offline-c4-r2 | 35/51 | 0 | 51 | 68.63% |
| [2026-12-22-qwen4-basalt-ada-c4](studies/2026-12-22-qwen4-basalt-ada-c4/) | 2026-12-21-high-offline-c4-r3 | 39/51 | 0 | 51 | 76.47% |
| [2026-12-22-qwen4-basalt-ada-xhigh-c4](studies/2026-12-22-qwen4-basalt-ada-xhigh-c4/) | 2026-12-22-xhigh-offline-c4-r1 | 39/51 | 0 | 51 | 76.47% |
| [2026-12-23-mistral-5-nano-basalt-c4](studies/2026-12-23-mistral-5-nano-basalt-c4/) | 2026-12-23-high-offline-c4-r1 | 43/51 | 0 | 51 | 84.31% |
| [2026-12-23-muse-glimmer-1.5-30b-gufo-c4](studies/2026-12-23-muse-glimmer-1.5-30b-gufo-c4/) | 2026-12-23-xhigh-offline-c4-r1 | 43/51 | 0 | 51 | 84.31% |
| [2026-12-23-muse-glimmer-1.5-30b-gufo-c4](studies/2026-12-23-muse-glimmer-1.5-30b-gufo-c4/) | 2026-12-23-xhigh-offline-c4-r2 | 45/51 | 0 | 51 | 88.24% |
| [2026-12-24-mistral-5-nano-basalt-c4](studies/2026-12-24-mistral-5-nano-basalt-c4/) | 2026-12-24-high-offline-c4-r1 | 42/51 | 0 | 51 | 82.35% |
| [2026-12-24-mistral-5-nano-basalt-xhigh-c4](studies/2026-12-24-mistral-5-nano-basalt-xhigh-c4/) | 2026-12-24-xhigh-offline-c4-r1 | 43/51 | 0 | 51 | 84.31% |
| [2026-12-24-muse-glimmer-1.5-30b-gufo-c4](studies/2026-12-24-muse-glimmer-1.5-30b-gufo-c4/) | 2026-12-24-xhigh-offline-c4-r1 | 45/51 | 0 | 51 | 88.24% |
| [2026-12-25-mistral-5-nano-basalt-xhigh-c4](studies/2026-12-25-mistral-5-nano-basalt-xhigh-c4/) | 2026-12-25-xhigh-offline-c4-r1 | 45/51 | 0 | 51 | 88.24% |
| [2026-12-25-mistral-5-nano-basalt-xhigh-c4-r2](studies/2026-12-25-mistral-5-nano-basalt-xhigh-c4-r2/) | 2026-12-25-xhigh-offline-c4-r2 | 45/51 | 0 | 51 | 88.24% |
| [2026-12-26-mistral-5-nano-basalt-c4](studies/2026-12-26-mistral-5-nano-basalt-c4/) | 2026-12-26-high-offline-c4-r1 | 41/51 | 0 | 51 | 80.39% |
