# CI Strategy

Use two-lane fuzz strategy to balance speed and depth.

## Where Go Actually Stores Corpus (read before writing any cache step)

Getting this wrong is the most common fuzz-CI bug: caching the wrong directory
produces a pipeline that looks like it accumulates corpus but never does.

`<pkg>` below is the directory of the package under test, **not** the repo root. Fuzzing
`./pkg/parser/` writes to `pkg/parser/testdata/fuzz/`. Every path and glob in this file is
written accordingly — this is the detail that most often breaks crash artifact upload.

| What | Location | In git? | Cache in CI? |
|------|----------|---------|--------------|
| **Seed corpus** you author by hand | `<pkg>/testdata/fuzz/FuzzXxx/` | **Yes** — you wrote it | n/a (already in repo) |
| **Failing input** found by the fuzzer | `<pkg>/testdata/fuzz/FuzzXxx/` — written automatically **on failure only** | **Yes** — commit it, it becomes a regression test | n/a (in repo once committed) |
| **"Interesting" input** found by the fuzzer (grew coverage, did not fail) | `$GOCACHE/fuzz/<module>/<pkg>/FuzzXxx/` | **No** | **Yes — this is the directory to cache** |

Verify on any machine:

```bash
go env GOCACHE          # e.g. /home/runner/.cache/go-build
go test -run='^$' -fuzz='^FuzzXxx$' -fuzztime=10s .
find "$(go env GOCACHE)/fuzz" -type f    # interesting inputs land here
find . -path '*/testdata/fuzz/*' -type f  # exists only if a failure was found
```

Consequences:

- To carry an **enriched corpus** across runs, cache `$(go env GOCACHE)/fuzz`.
  Caching `testdata/fuzz` carries only what is already committed — it adds nothing.
- To preserve a **crash**, upload `**/testdata/fuzz/**` as an artifact. The CI workspace is
  destroyed after the run, so an uncommitted crasher is otherwise lost.

## One Target Per `-fuzz` Invocation

`-fuzz` must match **exactly one** target. A regex matching several fails immediately:

```
testing: will not fuzz, -fuzz matches more than one fuzz test: [FuzzA FuzzB]
```

So `-fuzz='^Fuzz'` is only valid when the package has a single fuzz target. Use an
anchored per-target regex (`-fuzz='^FuzzParseConfig$'`) and one step per target.
This does **not** apply to `-run='^Fuzz'`, which replays every target's corpus in one go.

A regex matching **no** target passes: go prints `testing: warning: no fuzz tests to fuzz` and
exits 0, so renaming a target would leave a green step that fuzzes nothing. Every fuzz step
below therefore keeps its output in `fuzz.log` and checks it:

```bash
awk '$4 == "execs:" && $5 > $11 - $9 {ran = 1} END {exit !ran}' fuzz.log
```

The check reads go's status line and applies the rule of SKILL.md §Execution Integrity Gate. In
`fuzz: elapsed: 9s, execs: 48231 (5359/sec), new interesting: 12 (total: 18)`, `$5` is 48231, and
`$11 - $9` is 18 - 12, the inputs the run started with. It also fails for the other ways to pass
without fuzzing (`advanced-tuning.md` §Passed Without Fuzzing).

## Pinned Actions

Every `uses:` below is pinned to a commit SHA, with the release in a trailing comment: a tag
can be moved to other code, a SHA cannot. The pins were the newest releases on 2026-12-10,
and every `with:` input used here exists in that release's `action.yml`. To find newer
ones:

```bash
git ls-remote --tags https://github.com/actions/setup-go.git | grep -E 'refs/tags/v[0-9]+\.[0-9]+\.[0-9]+$' | sort -t/ -k3 -V | tail -1
```

For an annotated tag, pin the commit that `refs/tags/<tag>^{}` names, not the tag object.

## PR Lane (fast, stable)

**Goal**: catch regressions, never slow down PRs.

The PR lane replays the committed corpus. It deliberately does **not** restore the fuzz
cache — replay must be deterministic and depend only on what is in git.

```yaml
name: fuzz-pr

on:
  pull_request:

jobs:
  fuzz-regression:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: actions/setup-go@d8cbb8045d7f43706b9177cceb36c1f91a6644d5 # v7.1.0
        with:
          go-version: 'stable'

      # replay committed corpus in testdata/fuzz (no new fuzzing)
      - name: Corpus replay
        run: go test -run='^Fuzz' ./...

      # optional: short fuzz for low-cost targets only, one step per target.
      # `continue-on-error` keeps a time-boxed SEARCH from gating the merge queue — but on
      # its own it also discards a real crash, which is why the upload and report steps exist.
      # `pipefail` is off by default in a `run:` step; without it, `tee` would hide the crash.
      - name: Quick fuzz (low-cost target)
        id: quickfuzz
        run: |
          set -o pipefail
          go test -run='^$' -fuzz='^FuzzParseConfig$' -fuzztime=10s ./pkg/parser/ | tee fuzz.log
        continue-on-error: true

      # a run that fuzzed nothing is a mistake in this workflow, not a search result, so this
      # step does fail the PR
      - name: Check that the quick fuzz ran
        if: steps.quickfuzz.outcome == 'success'
        run: |
          awk '$4 == "execs:" && $5 > $11 - $9 {ran = 1} END {exit !ran}' fuzz.log ||
            { echo "::error::FuzzParseConfig was not fuzzed: check its name and package"; exit 1; }

      # a crasher is written to the target package's testdata/fuzz and dies with the
      # workspace unless it is uploaded. `**/` is required — see the scheduled lane.
      - name: Upload crash corpus
        if: steps.quickfuzz.outcome == 'failure'
        uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
        with:
          name: pr-fuzz-crash-${{ github.run_id }}
          path: '**/testdata/fuzz/**'
          if-no-files-found: error

      # make the swallowed failure visible instead of a silent green check
      - name: Report quick-fuzz finding
        if: steps.quickfuzz.outcome == 'failure'
        run: |
          echo "::warning title=Quick fuzz found a crash::Commit the input from artifact pr-fuzz-crash-${{ github.run_id }} under testdata/fuzz/, then fix."
          {
            echo "### Quick fuzz found a crash"
            echo "A 10s fuzz run failed. The failing input is in the uploaded artifact."
            echo "It is **not** blocking this PR, and it must **not** be dropped:"
            echo "commit it under \`<pkg>/testdata/fuzz/FuzzXxx/\` so corpus replay pins it."
          } >> "$GITHUB_STEP_SUMMARY"
```

Rules:
- Corpus replay is **mandatory** — fail the PR on deterministic replay failures.
- If the fuzz files carry a build tag, give the replay the same `-tags`: without it, the replay
  passes and replays nothing.
- Short fuzz is **optional** — only `Low` cost targets, max 10-15s.
- Never run long fuzz in the PR lane (blocks the merge queue).
- `continue-on-error: true` on the quick-fuzz step is a **merge-queue** decision, not an
  "ignore the result" decision. Pair it with the upload + warning steps above, or the
  crasher dies with the runner and the check goes green on a real bug.
- Drop `continue-on-error` when the team wants new findings to block. The tradeoff: an
  unrelated PR can go red because the fuzzer happened to find a pre-existing bug.

## Scheduled Lane (deep)

**Goal**: discover new bugs with extended budgets, and carry the corpus forward.

```yaml
name: fuzz-nightly

on:
  schedule:
    - cron: '0 3 * * *'   # 3 AM UTC daily.
                          # MUST be top-level `on:` — `schedule` is NOT a job key.
  workflow_dispatch:      # allow manual runs

jobs:
  fuzz-nightly:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: actions/setup-go@d8cbb8045d7f43706b9177cceb36c1f91a6644d5 # v7.1.0
        with:
          go-version: 'stable'

      # resolve the real fuzz-cache path for this runner
      - name: Resolve fuzz cache dir
        id: fuzzcache
        run: echo "dir=$(go env GOCACHE)/fuzz" >> "$GITHUB_OUTPUT"

      # restore corpus discovered by previous nightly runs.
      # run-scoped key + prefix restore-keys: each run starts from the newest
      # corpus and saves a strictly newer one.
      - uses: actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0
        with:
          path: ${{ steps.fuzzcache.outputs.dir }}
          key: fuzz-corpus-${{ github.run_id }}
          restore-keys: |
            fuzz-corpus-

      - name: Deep fuzz
        run: |
          set -o pipefail
          fuzz() {   # fuzz <target> <package>
            go test -run='^$' -fuzz="^$1\$" -fuzztime=5m "$2" | tee fuzz.log
            awk '$4 == "execs:" && $5 > $11 - $9 {ran = 1} END {exit !ran}' fuzz.log ||
              { echo "::error::$1 was not fuzzed: check its name and package"; exit 1; }
          }
          fuzz FuzzParseConfig    ./pkg/parser/
          fuzz FuzzRoundTripEvent ./pkg/codec/

      # a crash writes to the TARGET PACKAGE's testdata/fuzz, e.g.
      # pkg/parser/testdata/fuzz/FuzzParseConfig/ — not the repo root. The leading `**/`
      # is required; `testdata/fuzz/**` is anchored at the workspace root and silently
      # captures nothing for any target outside it.
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
        if: failure()
        with:
          name: fuzz-crashes-${{ github.run_id }}
          path: '**/testdata/fuzz/**'
          # nothing to upload: the run failed without a crasher (read the step above), or the
          # glob is wrong
          if-no-files-found: error
```

Rules:
- Budget: 5-10 min per package, 30 min total max.
- **Do not** key the corpus cache on `hashFiles('**/*_test.go')` — every test edit would
  discard the accumulated corpus, which is exactly what the cache exists to preserve.
- Cache `$(go env GOCACHE)/fuzz`, never `testdata/fuzz`.
- Upload crash artifacts on failure with a **`**/`-prefixed glob**. Crashers land in the
  target package's own `testdata/fuzz/`, so a root-anchored `testdata/fuzz/**` uploads an
  empty artifact and the crash is lost when the workspace is destroyed. Set
  `if-no-files-found: error` so a mis-scoped glob fails loudly instead of silently.
- A crasher becomes a permanent regression test only once a human commits it to
  `<pkg>/testdata/fuzz/FuzzXxx/`.
- Filing an issue for a new crash is optional, and it belongs in the **workflow**
  (`gh issue create` in a CI step, with `GH_TOKEN` scoped by the job), not in the agent's
  tool surface. `gh issue*` is deliberately **absent** from this skill's `allowed-tools`:
  posting a crash reproducer to a tracker is an outward-facing write, and a fuzz harness
  frequently carries payloads nobody vetted for publication. If a human asks for the issue
  to be filed in-session, that goes through the normal permission prompt.

## Corpus Sharing Between Lanes

Two separate flows, with different storage and different lifetimes:

```
Coverage corpus (ephemeral, cached — NOT in git)
  nightly run → new interesting inputs → $GOCACHE/fuzz → actions/cache
       ↓
  next nightly → restores enriched corpus → explores deeper

Crash corpus (permanent, in git)
  nightly run → failing input → <pkg>/testdata/fuzz/FuzzXxx/ (workspace)
       ↓
  upload-artifact '**/testdata/fuzz/**' → a human commits it to the repo
       ↓
  every PR → corpus replay runs it → the regression cannot silently return
```

Key: deep exploration comes from caching `$GOCACHE/fuzz`; the regression guarantee comes
from committing crashers to `testdata/fuzz`. Different mechanisms — do not conflate them.

## Reporting

Always report in CI output:

| Field | PR Lane | Scheduled Lane |
|-------|---------|---------------|
| Targets run | list | list |
| Targets skipped | list + reason | list + reason |
| Duration budget | per-target | per-target |
| Proof that it fuzzed | last `execs:` line per target | last `execs:` line per target |
| Committed corpus size | count from `testdata/fuzz` | count from `testdata/fuzz` |
| Failures | crash details | crash details + artifact link |
| New cached corpus entries | N/A | count from `$GOCACHE/fuzz` (before/after) |

## Makefile Integration

```make
fuzz-ci: ## Run corpus replay (PR lane)
	$(GO) test -run='^Fuzz' ./...

# $(call fuzz,<target>,<package>) fails on a crash, and when the run fuzzed nothing.
# It needs bash (sh may have no pipefail) and leaves fuzz.log behind: git-ignore that file.
define fuzz
	set -o pipefail; $(GO) test -run='^$$' -fuzz='^$(1)$$' -fuzztime=5m $(2) | tee fuzz.log
	@awk '$$4 == "execs:" && $$5 > $$11 - $$9 {ran = 1} END {exit !ran}' fuzz.log || \
	  { echo "$(1) was not fuzzed: check its name and package"; exit 1; }
endef

fuzz-nightly: SHELL := bash
fuzz-nightly: ## Run deep fuzz (scheduled lane), one target per invocation
	$(call fuzz,FuzzParseConfig,./pkg/parser/)
	$(call fuzz,FuzzRoundTripEvent,./pkg/codec/)

fuzz-cache-path: ## Print the directory CI should cache
	@echo "$$($(GO) env GOCACHE)/fuzz"
```
