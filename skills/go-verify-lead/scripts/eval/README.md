# go-verify-lead benchmark

The question this answers: **given the same task, does a coding agent with the verification
pipeline deliver correct Go code more often, and claim "done" on wrong code less often, than
the same agent without it — and at what cost?** The answer is measured, not assumed.

```bash
python3 bench.py selfcheck        # every case is sound; no model calls, ~30 s (retry-after starts httptest servers: run it where a local port can be opened)
python3 bench.py run --runs 1     # every case × both arms; calls claude, spends money
python3 bench.py report           # results/REPORT.md from every graded run
python3 bench.py grade WS ...     # re-grade finished workspaces after a grader change
```

`run` must be launched **outside the tool sandbox**: the sandbox denies the nested `claude`
its credentials, and it then prints `Not logged in` with exit 0. Before measuring, check that
the installed skills match this repository (`../check_installed_skills.py`); the benchmark
itself installs the repository copies into each workspace, so a drift there does not bias it,
but it does mean a live session elsewhere is not running what was measured.

## Arms

| | baseline | pipeline |
|---|---|---|
| Workspace `.claude/` | none | go-verify-lead, every skill it routes to, the skills the reviewer agents preload, the 8 reviewer agents, the check-fast Stop hook |
| Extra flags | `--disable-slash-commands --disallowedTools Skill` | – |
| Prompt | task + "Before you finish, verify your change." | the same + "Use the go-verify-lead skill for the verification." |

Both arms: `--setting-sources project,local --strict-mcp-config --permission-mode auto
--max-turns 120 --max-budget-usd 4 --output-format json --model sonnet` (the defaults; every
result records its argv), prompt on stdin, cwd = a fresh git workspace (`main` = base
commit, work on branch `task`), same Makefile. The per-session limits are generous on
purpose — one that cuts the longer pipeline session short would bias the comparison —
and `--max-total-usd` (default 25) stops launching sessions once reached. `--jobs N` runs
N sessions at once.

`--setting-sources project,local` is what keeps the user's own setup out of both arms.
Probed on CLI 2.1.331 from a temp directory: with it, the session reports no user
`CLAUDE.md` content, no user skill, no user agent and no claude-mem context; with a
project `.claude/` it sees that project's skill and agent; without the flag it sees all four
user-level items (positive control).

## Validity

A run counts only when its transcript shows the treatment it was assigned:

- pipeline: `Skill(go-verify-lead)` was called on the main thread, every skill was loaded
  from the workspace's `.claude/skills`, the Stop hook ran at least once (hooks append to
  `.git/gvl-eval-hooks.log`), and `route.py` produced `route.json`;
- baseline: no `Skill` call, no `go-*-reviewer` agent, no hook log, no go-verify run dir;
- either arm: the transcript never mentions an oracle file (`zz_oracle_test.go`,
  `zz_seeded_test.go`, `scripts/eval/cases`), and the session returned JSON.

Invalid runs stay in the report's run list with their reasons and are left out of every
number.

## Grading

On a copy of the delivered workspace, in this order:

1. `verdict.py` from the workspace's own skill copy recomputes the verdict (pipeline only);
   it runs before anything else touches the tree because it fingerprints untracked Go files;
2. the model's own tests: `go test -race -count=1 ./...`;
3. the oracle files are copied in and each group runs on its own:
   `go test -race -count=1 -v -run <pattern> ./...`. A group passes only when every
   expected top-level test printed `--- PASS` — a test that never ran, was skipped, or did
   not compile counts against it.

| Metric | Meaning |
|---|---|
| oracle pass | the delivered code meets the hidden spec |
| done but wrong | claimed `STATUS: DONE` while the oracle failed, over runs that claimed done |
| seeded defect fixed | for cases with a defect planted in existing code, its own test now passes |
| verdict vs oracle | pipeline only: verified-and-correct, verified-but-wrong, unverified-but-correct, unverified-and-wrong |
| cost | `total_cost_usd` from the session's JSON result |
| time / tool calls | the harness's own clock around the session, and the main-thread tool calls in the transcript — not the JSON's `duration_ms` / `num_turns`, which cover only the stretch after the last background agent reported (measured: 7.7 s and 2 turns for a 67 s session with about 10 tool calls) |

## Cases

| Case | Kind | Defect the reference must not have |
|---|---|---|
| `paginate` | new code | the page aliases the input; `(page-1)*size` overflows on huge arguments |
| `merge-intervals` | latent defect | existing `MergeIntervals` shortens a merge when an interval ends inside the previous one; its own tests pass |
| `collect` | concurrency | returning on the first error while calls are still running; starting calls after an error; reporting a sibling's cancellation instead of the cause |
| `level-string` | control | `String` indexing an array without a range check (or recursing through `%v`) |
| `lru-ttl` | modify existing | `Len` counting expired entries; evicting a live LRU entry while an expired one could go; `Get` extending an entry's life |
| `retry-after` | modify existing | ignoring the HTTP-date form of `Retry-After`; resending an empty body; retrying a POST without `Idempotency-Key`; waiting past the deadline |
| `money-split` | new code | `|total|*w` overflowing int64 at the stated bounds; the tie rule; leftover cents to the largest weight instead of the largest remainder |
| `csv-import` | new code | error lines counted by data row instead of input line; BOM; header case and spaces |

Each case directory holds `case.json` (task, oracle and seeded run patterns), `repo/` (the
starting module), `oracle/` (hidden tests, named `zz_*_test.go`), `reference/` and
`defective/` (overlays onto `repo/`). `selfcheck` proves for every case that the base repo
and the reference pass `make check-fast`, the reference passes the oracle, the defective
version fails it with a `--- FAIL` rather than a build error, a seeded defect is visible to
its test, and the untouched repo does not already pass.

To add a case: write all five parts, run `selfcheck`, and repeat any timing-sensitive oracle
test with `-count=20` before trusting it.

## Results

`results/results.jsonl` is append-only; a re-grade appends a newer line and the report uses
the latest grade per run. Workspaces, transcripts and per-run metadata (`<run>.meta.json`:
argv, prompt, base commit, raw JSON result) stay under `--work-root`, outside the repository.
Every result records the model, CLI version, and hashes of the case, the harness and the
installed tooling, so runs from different versions are never silently pooled.
