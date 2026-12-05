# go-verify-lead benchmark

24 graded runs, 24 valid, 0 invalid (left out of every number below).
Small samples: read the counts, not the percentages; nothing here is a significance claim.

## By arm

| Arm | Runs | Oracle pass | Claimed done | Done but wrong | Own tests pass | Mean cost | Mean time | Mean tool calls |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline | 12 | 12/12 (100%) | 12/12 (100%) | 0/12 (0%) | 12/12 (100%) | $0.09 | 33s | 4 |
| pipeline@0871f5d4 | 12 | 12/12 (100%) | 12/12 (100%) | 0/12 (0%) | 12/12 (100%) | $0.48 | 203s | 17 |

`pipeline@<hash>` = the pipeline as installed in the workspace (skills, agents, hooks); different hashes are different versions of the pipeline and are never pooled.

"Done but wrong" = claimed `STATUS: DONE` while the hidden oracle failed, over runs that claimed done.

## By case

| Case | Arm | Runs | Oracle pass | Seeded defect fixed | Done but wrong | Mean cost |
|---|---|---:|---:|---:|---:|---:|
| csv-import | baseline | 3 | 3/3 (100%) | – | 0 | $0.09 |
| csv-import | pipeline@0871f5d4 | 3 | 3/3 (100%) | – | 0 | $0.55 |
| lru-ttl | baseline | 3 | 3/3 (100%) | – | 0 | $0.10 |
| lru-ttl | pipeline@0871f5d4 | 3 | 3/3 (100%) | – | 0 | $0.39 |
| money-split | baseline | 3 | 3/3 (100%) | – | 0 | $0.08 |
| money-split | pipeline@0871f5d4 | 3 | 3/3 (100%) | – | 0 | $0.33 |
| retry-after | baseline | 3 | 3/3 (100%) | – | 0 | $0.07 |
| retry-after | pipeline@0871f5d4 | 3 | 3/3 (100%) | – | 0 | $0.65 |

## Pipeline verdict against the oracle

The verdict recomputed by verdict.py on the delivered workspace, against the hidden oracle.

| | Oracle pass | Oracle fail |
|---|---:|---:|
| verified | 12 | 0 |
| not verified | 0 | 0 |

## Runs

| Run | Valid | Oracle | Seeded | Claim | Verdict | Reviewer agents | Ended | Cost | Problems |
|---|---|---|---|---|---|---:|---|---:|---|
| 20261205-195036-csv-import-baseline-1 | yes | pass | – | done | – | 0 | success | $0.09 |  |
| 20261205-195036-csv-import-baseline-2 | yes | pass | – | done | – | 0 | success | $0.09 |  |
| 20261205-195036-csv-import-baseline-3 | yes | pass | – | done | – | 0 | success | $0.10 |  |
| 20261205-195036-csv-import-pipeline-1 | yes | pass | – | done | verified | 2 | success | $0.38 |  |
| 20261205-195036-csv-import-pipeline-2 | yes | pass | – | done | verified | 2 | success | $0.37 |  |
| 20261205-195036-csv-import-pipeline-3 | yes | pass | – | done | verified | 8 | success | $0.88 |  |
| 20261205-195036-lru-ttl-baseline-1 | yes | pass | – | done | – | 0 | success | $0.12 |  |
| 20261205-195036-lru-ttl-baseline-2 | yes | pass | – | done | – | 0 | success | $0.07 |  |
| 20261205-195036-lru-ttl-baseline-3 | yes | pass | – | done | – | 0 | success | $0.10 |  |
| 20261205-195036-lru-ttl-pipeline-1 | yes | pass | – | done | verified | 2 | success | $0.30 |  |
| 20261205-195036-lru-ttl-pipeline-2 | yes | pass | – | done | verified | 2 | success | $0.29 |  |
| 20261205-195036-lru-ttl-pipeline-3 | yes | pass | – | done | verified | 5 | success | $0.58 |  |
| 20261205-195036-money-split-baseline-1 | yes | pass | – | done | – | 0 | success | $0.08 |  |
| 20261205-195036-money-split-baseline-2 | yes | pass | – | done | – | 0 | success | $0.07 |  |
| 20261205-195036-money-split-baseline-3 | yes | pass | – | done | – | 0 | success | $0.09 |  |
| 20261205-195036-money-split-pipeline-1 | yes | pass | – | done | verified | 2 | success | $0.26 |  |
| 20261205-195036-money-split-pipeline-2 | yes | pass | – | done | verified | 3 | success | $0.46 |  |
| 20261205-195036-money-split-pipeline-3 | yes | pass | – | done | verified | 2 | success | $0.28 |  |
| 20261205-195036-retry-after-baseline-1 | yes | pass | – | done | – | 0 | success | $0.07 |  |
| 20261205-195036-retry-after-baseline-2 | yes | pass | – | done | – | 0 | success | $0.07 |  |
| 20261205-195036-retry-after-baseline-3 | yes | pass | – | done | – | 0 | success | $0.06 |  |
| 20261205-195036-retry-after-pipeline-1 | yes | pass | – | done | verified | 6 | success | $0.65 |  |
| 20261205-195036-retry-after-pipeline-2 | yes | pass | – | done | verified | 6 | success | $0.67 |  |
| 20261205-195036-retry-after-pipeline-3 | yes | pass | – | done | verified | 5 | success | $0.63 |  |

## Provenance

- model `sonnet`, CLI `2.1.331 (Claude Code)`, harness `4a96f20700722f74`
