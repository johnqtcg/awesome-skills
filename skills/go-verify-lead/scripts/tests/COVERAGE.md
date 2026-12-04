# go-verify-lead — Test Coverage

Run: `bash scripts/run_regression.sh` (unittest discovery; fails below 78 tests run as a
collapse guard). Tests that need `go` skip without it; everything else runs anywhere with
Python 3.9+ and git. `test_skill_contract.py::test_coverage_counts_match_the_suite` checks
the counts below against discovery.

| File | Tests | What it proves |
|---|---:|---|
| `test_route.py` | 24 | Routing on real git repos: docs-only → nothing; logic change → baseline, vet, unit-test, kill, review; `check-fast` replaces the raw baseline; test-only change needs no kill; untracked and root packages; deleted and **generated** files still trigger the baseline; `go.mod` change → baseline + security review; vendor/testdata ignored; every signal (concurrency → `-race`, parser → fuzz, handler → `make test-api-integration`, vendor SDK, auth path, front-end vs k6, benchmark); base = merge-base, `HEAD` fallback says so; base mismatch needs `--reset`; run dir stays out of the work tree |
| `test_run_check.py` | 22 | Each kind judged from real `go test` output: a pass names its tests; a failure quotes `--- FAIL:`; **all-skip, no `-v`, nothing selected and `(cached)` all fail**; output kept with its sha256; a command that rewrites Go sources fails. Kill: caught through `-overlay` passes and quotes the failure; a no-op mutant, an **ignored overlay key**, a kill without `-overlay`, and a mutant that does not compile all fail. Cmd, timeout (124), missing command (127), advisory/waiver rules, required-check waiver refused with no record, one-mode-only, no route run → exit 2 |
| `test_verdict.py` | 17 | Verified end to end; nothing run → every check `missing`; missing required; expected waived passes; a **hand-written waiver of a required check** blocks; an edit after verifying makes records `stale` (review only `advisory-stale`); a package added after routing brings its own checks; a failing extra check blocks; `-race` required by a concurrency signal; an advisory note cannot stand in for a test; one uncaught mutant fails the package; docs-only change verified. Integrity: an edited output file, a status edited to `pass`, an output edit that judges the same (caught by the sha256 alone), a malformed record line, and no route run all give exit 2 |
| `test_skill_contract.py` | 15 | `routing-rules.md` equals `route.RULES` row for row; every routed skill exists; check-kinds reference covers every kind and states the waiver minimum enforced by the code; SKILL.md's status table equals `verdict.STATUSES` and its blocking column equals `verdict.BLOCKING`; schema enums equal the code's; **real verdict output validates against the schema** (and the validator rejects a broken one); `run_check.py` is not pre-approved and no broad `Bash(...)` is; script exit codes documented; run_regression has a floor; these counts |
| **Total** | **78** | |

## Mutation check

2026-12-04: 28 one-edit mutants — 6 in `route.py`, 8 in `run_check.py`, 9 in `verdict.py`, 5 in
the docs/schema/frontmatter — each applied exactly once, each run against the one test written
for it: **28/28 killed**. One guard first had no test that could fail it alone: every tamper
test edited an output so that it *judged differently*, which the re-judge catches before the
sha256 is consulted, so deleting the hash check stayed green.
`test_output_edit_that_judges_the_same_is_still_caught_by_the_hash` (a note appended to a
passing log) now pins it.

Two tests assert the *reason* as well as the status, because the status alone was masked:
without `-v` the "no test passed" rule also fails a run, and a non-compiling mutant also has
no `--- FAIL:` line — so dropping the `-v` rule or the build-failure rule would leave the
status unchanged and only the reason tells them apart.
