# Check Kinds — What Each Accepts as Proof

`scripts/run_check.py` judges every run from its own output; the caller only says which
kind of check it is. `verdict.py` re-judges the saved output with the same function, so a
record cannot claim more than its output shows.

| Kind | Pass when | Fails when |
|---|---|---|
| `go-test` | exit 0, at least one `--- PASS:` line, no `--- FAIL:`, no `(cached)` | non-zero exit; a `--- FAIL:`; no `=== RUN` line (no `-v`, or nothing selected); only `--- SKIP:` lines; a `(cached)` result |
| `kill` | the command carried `-overlay=…`, compiled, exited non-zero with a `--- FAIL:` line | no `-overlay` (the file under test must not be edited); `[build failed]` (the mutant does not compile); exit 0 (not caught — or the overlay key was ignored) |
| `cmd` | exit 0 | non-zero exit (127 command not found, 124 timeout) |
| `advisory` | — (`--advisory NOTE`; the findings never decide the verdict) | an empty note is refused; for `go-review` and `security-review`, a note with no dispatch record of the review on this tree is refused (and `review-not-dispatched` in the verdict) |
| `waiver` | — (`--waive REASON`; expected checks only) | reason under 15 characters, or a required check: refused, no record |

Any kind fails if the command **changed Go sources while it ran** (`go generate`,
`gofmt -w`, a test writing a `.go` file): what it tested is not the tree it left behind.

## Why each rule exists

- **`-v` is mandatory for `go-test`.** Without it, a package whose every test called
  `t.Skip` prints the same `ok` line as a package whose tests passed. With `-v`, the
  difference is `--- SKIP:` versus `--- PASS:`. Measured: `go test -v` on an all-skip
  package prints `--- SKIP: TestSkip`, then `PASS` and `ok`.
- **`(cached)` is a failure.** A cached result is a statement about an earlier tree. Use
  `-count=1`.
- **Fuzzing is `go-test` too.** `go test -v -run='^$' -fuzz='^FuzzX$' -fuzztime=30s`
  prints `=== RUN   FuzzX` and `--- PASS: FuzzX (…)` (measured on Go 1.26.1), so the same
  evidence rule applies — and a fuzz run that crashes prints `--- FAIL: FuzzX`.
- **A review must run before its summary counts.** In the 2026-12-04 benchmark pilot all four
  pipeline sessions recorded `go-review` as "self-review only" and dispatched no reviewer
  agent; the rules allowed it. Now go-verify-lead's own hook (`record_dispatch.py`, declared
  in the SKILL.md frontmatter) writes every Agent and Skill call to `dispatches.jsonl` with
  the tree's fingerprint, and a `go-review` note needs `go-quality-reviewer` and
  `go-logic-reviewer` — the two agents go-review-lead dispatches at every depth — on the tree
  the note was written on; a `security-review` note needs a `security-review` skill call.
  `go-review` is required, so it cannot be waived instead. The findings stay advisory. **Limit:**
  the record proves the agents were dispatched, not that their reports were read — under
  `claude -p` agents run in the background and the hook fires at launch. The hook records
  only after go-verify-lead was invoked, so a review run before that must be run again.
- **A `kill` record inverts the polarity**: the experiment succeeds when the test fails.
  A mutant that does not compile proves nothing ran; a mutant that passes was not caught.
  `go test -overlay` skips a key that is not go's own path for the file without a word, so
  a mis-built overlay shows up here as "not caught" — never as a false kill.
- **`cmd` says its evidence is weak** (`"strength": "exit-code-only"`). Use it for targets
  that do their own evidence checks (`make check-fast`, `make test-api-integration`) or for
  tools whose exit status is the result (`go vet`, `golangci-lint`, `govulncheck`).

## Staleness

Every record carries the **fingerprint** of the Go sources at the time it ran: the
difference from the base in `*.go`, `go.mod`, `go.sum`, `go.work`, plus untracked files of
those kinds. `verdict.py` computes the fingerprint of the current tree; a record with a
different one is `stale`. Test runs do not write those files, so running a check never
makes another check stale; fuzz crashers, coverage profiles and caches are not part of it.
