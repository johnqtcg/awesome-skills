# go-verify-lead — Test Coverage

Run: `bash scripts/run_regression.sh` (unittest discovery; fails below 170 tests run as a
collapse guard). Tests that need `go` skip without it; everything else runs anywhere with
Python 3.9+ and git. `test_skill_contract.py::test_coverage_counts_match_the_suite` checks
the counts below against discovery.

| File | Tests | What it proves |
|---|---:|---|
| `test_route.py` | 31 | Routing on real git repos: docs-only → nothing; logic change → baseline, vet, unit-test, kill, review; `check-fast` replaces the raw baseline; test-only change needs no kill; untracked and root packages; deleted and **generated** files still trigger the baseline; `go.mod` change → baseline + security review; vendor/testdata and the agent's own `.claude/` ignored; every signal (concurrency → `-race`, parser → fuzz, **a tagged file anywhere in the changed module → `go vet -tags=… ./...`**, also after a `go.mod` change alone, one check per alternative of the constraint, none for one that needs no tag, a report without a ready command for one that is not decided, a nested module with `-C`, handler → `make test-api-integration`, vendor SDK, auth path, front-end vs k6, benchmark); base = merge-base, `HEAD` fallback says so; base mismatch needs `--reset`; run dir stays out of the work tree |
| `test_run_check.py` | 35 | Each kind judged from real `go test` output: a pass names its tests; a failure quotes `--- FAIL:`; **all-skip (also when only the subtests skipped and Go prints PASS for their parent), no `-v`, nothing selected and `(cached)` all fail**; subtests are told from siblings by indentation; a fuzz run needs more `execs:` than the corpus holds, so a `-fuzz` pattern that matches nothing and a run of the corpus alone fail; the parent and `execs:` rules are also checked on captured output, for hosts without Go; output kept with its sha256; a command that rewrites Go sources fails. Kill: caught through `-overlay` passes and quotes the failure; a no-op mutant, an **ignored overlay key**, a kill without `-overlay`, and a mutant that does not compile all fail. Cmd, timeout (124), missing command (127), advisory/waiver rules, **a `go-review` note refused until both reviewer agents were dispatched on this tree** (and a `security-review` note until the skill ran — an agent of that name is not the skill), notes under other ids not gated, required-check waiver refused with no record, one-mode-only, no route run → exit 2 |
| `test_verdict.py` | 25 | Verified end to end; nothing run → every check `missing`; missing required; expected waived passes; a **hand-written waiver of a required check** blocks; an edit after verifying makes records `stale` (review only `advisory-stale`); a package added after routing brings its own checks; a failing extra check blocks; `-race` required by a concurrency signal; an advisory note cannot stand in for a test, nor a unit-test run for a fuzz run; a tagged test in another package that the change breaks blocks although every untagged check passes, and vetting only the changed package does not answer it; alternative tags do not fail correct code; one uncaught mutant fails the package; docs-only change verified. Review evidence: a hand-written note with no dispatch, one of the two reviewers only, and agents dispatched on an older tree all give `review-not-dispatched`; an undispatched note **stays blocking after a later edit** (not laundered into `advisory-stale`); `go-review` cannot be waived. Integrity: an edited output file, a status edited to `pass`, an output edit that judges the same (caught by the sha256 alone), a malformed record line, and no route run all give exit 2 |
| `test_skill_contract.py` | 17 | `routing-rules.md` equals `route.RULES` row for row; every routed skill exists; check-kinds reference covers every kind and states the waiver minimum enforced by the code; SKILL.md's status table equals `verdict.STATUSES` and its blocking column equals `verdict.BLOCKING`; schema enums equal the code's; **real verdict output validates against the schema** (and the validator rejects a broken one); `run_check.py` is not pre-approved and no broad `Bash(...)` is; script exit codes documented; run_regression has a floor; these counts; the frontmatter declares the dispatch hook (matcher, command, and the block parses as YAML); the two agents the review evidence requires are the ones go-review-lead's Lite row always dispatches, and their agent files exist |
| `test_record_dispatch.py` | 7 | The hook on real PostToolUse events: an Agent dispatch is recorded with the current tree's fingerprint, a Skill call and the older `Task` tool too, the fingerprint follows later edits, other tools are ignored, nothing is written before `route.py` ran, and outside a repo or on malformed input it exits 0 with no output (a hook must not break the session) |
| `test_check_installed_skills.py` | 11 | The installed copy of each routed skill equals the repository copy: identical trees pass; an edited reference, a file only in the installed copy, a missing skill and an unknown name fail, and the edited file is named; an edit that keeps **size and mtime** is still caught (content compare); caches ignored; the default list is `route.RULES`, not a hand-kept list; comparing a directory with itself is refused |
| `test_eval_bench.py` | 44 | The benchmark harness without a model. Claim parsing (last `STATUS` line, own line only); `go test -v` judging (every expected top-level test must PASS: never-ran, SKIP, only skipped subtests, build failure, subtest-only lines and an empty expectation all fail), with the same subtest rule as `run_check.py`. Treatment from synthetic transcripts: pipeline needs a go-verify-lead call, skills loaded from the workspace, a Stop hook run and a route run; baseline may not invoke a skill, a reviewer agent, a hook or a run dir; **reading the oracle invalidates either arm**. Workspaces: the pipeline installs exactly the routed + agent-preloaded skills and **never the benchmark itself**, inside the base commit; arms differ only by the treatment sentence and the restriction flags. Selfcheck rejects a defective version the oracle accepts or that does not compile, a reference the oracle rejects, a defective the seeded test cannot see, a solved task, a base failing check-fast and a stray oracle test. Grading end to end on real deliveries (false done, honest not-done, seeded defect, workspace untouched, no-JSON session invalid). Run loop with fake sessions: every planned run graded in both arms (also with `--jobs 2`), the total budget stops new sessions, an invalid run exits 1, a grader crash loses only its own run (exit 2). Report: latest grade wins, invalid runs never counted, verified-but-wrong counted, reviewer agents counted per run, **two pipeline versions never pooled into one row**, `--batch` selects runs by stamp; the harness clock beats the CLI's `duration_ms`. The shipped cases are checked in two groups: those that start an httptest server are skipped, with the reason, where no local port can be opened |
| **Total** | **170** | |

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

`check_installed_skills.py`, 2026-12-04: 8 one-edit mutants, each applied once: **8/8 killed**.
The content-compare mutant (`shallow=True`) first survived — rsync and `copytree` keep mtimes,
and every test edit changed the file size — so
`test_same_size_and_mtime_is_still_compared_by_content` now pins it.

`eval/bench.py`, 2026-12-04: 33 one-edit mutants, each applied once and run only against the
test class written for it: **33/33 killed**. Three first survived, each because its test
could not tell: the STATUS-line example did not end the line, so the unanchored regex failed
to match it anyway; the subtest-line case used exit 1, which fails the run before the
anchor matters; and SKIP was asserted only through `pass`, which `missing` never feeds.
Writing the seeded-defect test also found a real grader bug: oracle and seeded tests shared
one `go test` run, so a failing oracle marked a fixed seeded defect as unfixed.

Review-dispatch guards, 2026-12-05: 14 one-edit mutants across `verdict.py`, `_state.py`,
`run_check.py`, `route.py`, `record_dispatch.py` and the SKILL.md hook matcher, each applied
once and run against its own test module after an unmutated baseline run of that module
passed: **14/14 killed**. The first harness copy left out the sibling skills and `eval/`, so
`test_skill_contract` already failed before any mutation and the matcher mutant's "kill" was
not its own; with the repository layout mirrored, the baseline passes and that mutant fails
exactly the hook test.
