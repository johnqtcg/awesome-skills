# Go-Benchmark Skill — Test Coverage Matrix

## Contract Tests (`test_skill_contract.py`)

| Test Class | Tests | Validates |
|------------|-------|-----------|
| `TestFrontmatter` | 2 | name=go-benchmark; trigger keywords |
| `TestHardRules` | 6 | Section exists; Hard Rules 1–5 by key phrase |
| `TestMandatoryGates` | 5 | 3 gates: Evidence (mode/data-basis), Applicability (STOP), Scope (5 shapes) |
| `TestThreePhaseWorkflow` | 7 | 3 phases + key elements per phase |
| `TestOutputContract` | 5 | 4 required fields: mode, data_basis, scorecard_result, profiling_method |
| `TestExpectedOutputFormat` | 4 | Output format section; run command; top-3 hotspots; scorecard block |
| `TestHonestDegradation` | 5 | Table exists; the source, output and profile rows; no invented numbers |
| `TestAutoScorecard` | 5 | Section exists; Critical/Standard/Hygiene tiers; next-step table |
| `TestAntiExamples` | 5 | Section exists; 3 BAD/GOOD pairs; ≥3 markers each |
| `TestReferenceFiles` | 11 | All 5 files exist; SKILL.md references all 5; key content per file |
| `TestLineCount` | 1 | SKILL.md ≤ 420 lines |
| `TestCrossFileConsistency` | 12 | Key terms present in correct ref files; minimum line counts per file; every `AP-n` reference names that pattern; every `§` pointer leads to a heading |
| `TestCoverageDocIsCurrent` | 6 | Total, per-layer and per-class counts and line budget, all derived from the loader |
| `SectionHelperTests` | 5 | `md_section` / `md_rows` / `numbered_rule` — including the fence-aware stop |
| `NormativeRuleDirectionTests` | 8 | Each Hard Rule's **direction** (0–5), inside its own numbered item |
| `ScorecardAndGateValuesPinnedTests` | 9 | Tier bars derived from their own checklists; one mode and one kind of evidence per task; gate ↔ contract reachability |
| `MeasuredClaimsPinnedTests` | 16 | Every claim a measurement corrected, plus its inverse; one `sync.Pool` copy; `-col` in the Scope Gate; one package per profile; the one-line answer form |

**Contract test count: 112**

## Golden Fixtures + Per-Fixture Test Classes (`test_golden_scenarios.py`)

### Fixture Inventory

| ID | Title | Type | Severity |
|----|-------|------|----------|
| BENCH-001 | Missing sink (`_ =` discards result) | defect | critical |
| BENCH-002 | Setup inside loop (connectDB in hot path) | defect | critical |
| BENCH-003 | `b.ResetTimer()` inside loop | defect | critical |
| BENCH-004 | Single-count comparison (no `-count=10`) | defect | standard |
| BENCH-005 | Good sub-benchmark with size sweep ✓ | good_practice | none |
| BENCH-006 | Good parallel benchmark with `RunParallel` ✓ | good_practice | none |
| BENCH-007 | Good throughput benchmark with `b.SetBytes` ✓ | good_practice | none |
| BENCH-008 | Run command missing `-benchmem` | defect | critical |
| BENCH-009 | Degraded output — no code or data | degradation_scenario | none |
| BENCH-010 | Profile-guided workflow (pprof → targeted benchmark) | workflow | none |
| BENCH-011 | Noisy benchstat (± > 5%, p > 0.05) | defect | standard |

### Per-Fixture Test Classes

| Class | Fixture | Type Tests | Coverage Tests |
|-------|---------|-----------|----------------|
| `TestBench001MissingSink` | 001 | type=defect, severity=critical, sink in violated_rule | all coverage_rules |
| `TestBench002SetupInsideLoop` | 002 | type=defect, severity=critical, timer in violated_rule | all coverage_rules |
| `TestBench003ResetTimerInsideLoop` | 003 | type=defect, severity=critical, timer in violated_rule | all coverage_rules |
| `TestBench004SingleCountComparison` | 004 | type=defect, severity=standard | all coverage_rules |
| `TestBench005SubBenchmarkSizes` | 005 | type=good_practice, no violations in feedback | all coverage_rules |
| `TestBench006ParallelBenchmark` | 006 | type=good_practice, no violations in feedback | all coverage_rules |
| `TestBench007ThroughputBenchmark` | 007 | type=good_practice, no violations in feedback | all coverage_rules |
| `TestBench008MissingBenchmem` | 008 | type=defect, severity=critical, benchmem in violated_rule | all coverage_rules |
| `TestBench009DegradedNoData` | 009 | type=degradation_scenario, "fabricate" in expected_feedback | all coverage_rules |
| `TestBench010PprofGuidedBenchmark` | 010 | type=workflow, severity=none | all coverage_rules |
| `TestBench011NoisyBenchstat` | 011 | type=defect, severity=standard | all coverage_rules |

**Golden test count: 30** (8 integrity + 11 per-fixture × 2 = 22 fixture-metadata checks).
The *behaviour* of these fixtures is exercised separately: every `good_practice` snippet is
compiled and run under `-race` by
`test_templates_compile.py::GoldenGoodPracticeRaceTests`.

## Coverage Summary

| Category | Total | Tested | Coverage |
|---------|-------|--------|----------|
| Hard Rules | 6 | 6 | 100% |
| Mandatory Gates | 3 | 3 | 100% |
| Three phases | 3 | 3 | 100% |
| Scorecard tiers | 3 | 3 | 100% |
| Output contract fields | 4 | 4 | 100% |
| Anti-example patterns | 3 | 3 | 100% |
| Evidence Gate rows | 5 | 5 | 100% |
| Reference files | 5 | 5 | 100% |
| Cross-file terminology | key terms | 6 | 100% |
| Reference file min lines | 5 files | 5 | 100% (≥80-100) |
| SKILL.md line budget | 411/420 | 1 | ✅ |
| Defect fixtures (critical + standard) | 6 | 6 | 100% |
| Good-practice fixtures | 3 | 3 | 100% |
| Degradation/workflow scenarios | 2 | 2 | 100% |

## Template, Compile and Script Tests (`test_templates_compile.py`)

| Test Class | Tests | Runs |
|------------|-------|------|
| `TemplateShapeTests` | 4 | nothing: reads how each Go fence splits into labelled examples, and that SKILL.md's benchmarks keep their work alive and share no sink in a parallel loop |
| `TemplateCompileTests` | 2 | every Go example of SKILL.md and `references/` except those labelled `BAD`, each in a package of its own: all are compiled, and every benchmark among them runs under `-race`; one that is missing from the output fails the test |
| `AntiPatternClaimsAreVerifiedTests` | 5 | the compiler on AP-5's `defer` line and on SKILL.md's first anti-example (the discarded call is gone when it is inlined and stays when it is not); a `b.ResetTimer()` left in a `b.Loop` body |
| `GoldenGoodPracticeRaceTests` | 2 | every `good_practice` fixture under `-race` |
| `GCClaimScriptTests` | 8 | `gc_claim_check.sh --smoke` and its heap budget; the constants AP-5 quotes from the script |
| `InterleavedBenchScriptTests` | 14 | `run_interleaved_bench.sh`: arguments, refusal to overwrite, ABBA order; the git recipes in the docs are read, not run |
| `GuardsAreNotVacuousTests` | 3 | nothing: the shape guards against the text they were written to reject |
| `AllowedToolsContractTests` | 4 | nothing: reads which commands `allowed-tools` pre-approves |

The other `BAD` examples are neither compiled nor run.

**Template/compile/script test count: 42**

## Doc Execution Tests (`test_doc_execution.py`)

| Test Class | Tests | Runs |
|------------|-------|------|
| `DocumentedGoTestCommandsRunTests` | 4 | every recommended `go test` command in SKILL.md and `references/`, in a module with two packages under `./pkg`; asserts exit 0 and that each named profile file is written |
| `DocumentedBenchstatCommandsRunTests` | 6 | every recommended `benchstat` command against synthetic files; `-col` really compares, `-filter` really filters; the Concat template run for real and fed to the documented `-col` command |
| `BLoopInliningTableTests` | 5 | the `b.Loop` probe on the local toolchain and on each toolchain row cached offline; B/op and allocs/op asserted exactly (one generated test per row) |
| `SinkAllocationTableTests` | 3 | the loop bodies of the sink table on the local toolchain and on the stamped ones cached offline; B/op and allocs/op asserted exactly |
| `RangeOverIntGateTests` | 1 | `for range b.N` on `go 1.21`; the doc's version must be the one the compiler names |
| `BlockProfileClaimsTests` | 2 | a probe that sleeps, waits on a channel, a mutex, a WaitGroup and a pipe; which of them the block profile records; `go help testflag` on the rate unit |
| `FlameGraphOrientationTests` | 2 | pprof's own `stacks.js` against the orientation the docs state |
| `ShardIndexTests` | 2 | the documented shard function with `int` as 32 bits, over 10 000 keys; the shipped expression must fail it |
| `PoolRecipeTests` | 2 | the `sync.Pool` recipe (moved out of SKILL.md) compiled and run: the returned copy is independent, an oversized buffer is not pooled; removing the cap must fail it |
| `ArithmeticAndAttributionTests` | 2 | the MB/s figure recomputed; the pool-cap attribution checked against `fmt/print.go` |

**Doc execution test count: 29**

## Forward Evaluation (`test_forward_eval.py`, `forward_eval/`, `scripts/eval_ab.py`)

| Test Class | Tests | Validates |
|------------|-------|-----------|
| `ForwardFixtureTests` | 4 | six scenarios complete, graders exist and are all used, tasks do not leak the answer |
| `GraderSelfTests` | 3 | each grader accepts every known-good and rejects every known-bad answer; parser units |
| `ABRunnerGradeOnlyTests` | 2 | `eval_ab.py --grade-only` on outputs written to disk: all-pass vs all-fail arms, exit 3 on a missing output |
| `LiveForwardEvalTests` | 1 | opt-in (`GO_BENCHMARK_EVAL_CMD`); skipped with a named reason otherwise |

**Forward-eval test count: 10**

**Total tests: 223 collected**, the sum of the layer counts above.

Pinned by `test_skill_contract.py::TestCoverageDocIsCurrent`, which counts what the loader
actually collects and fails when this file drifts. The previous version claimed 96 tests and
a 378-line SKILL.md when the real numbers were 105 and 419 — a coverage doc that overstates
the suite is read as coverage, so it is now machine-checked.

## What Each Layer Can and Cannot Prove

| Layer | Proves | Does **not** prove |
|---|---|---|
| `test_skill_contract.py` | The skill states a rule **in the direction it means**, references exist, thresholds are derived from the lists they grade | That a model follows any of it |
| `test_golden_scenarios.py` | Fixture metadata is internally consistent, classifications are valid, and every `coverage_rules` string exists somewhere in the docs | Anything about produced output |
| `test_templates_compile.py` | Every Go example in SKILL.md **and** `references/` that is not labelled `BAD` compiles, and every benchmark among them runs race-free under the real toolchain; every `good_practice` fixture is executed under `-race`; the documented "this does not compile" and "the compiler removes it" claims hold; both shipped scripts are exercised (argument validation, refuse-to-clobber, smoke run, memory budget) | That a model writes correct benchmarks unprompted; that an example without a benchmark does the right thing when it runs (`test_doc_execution.py` runs the `sync.Pool` and shard examples) |
| `test_doc_execution.py` | Every recommended `go test` / `benchstat` command runs; version-gated figures hold on every toolchain the table names **that is cached here** | Anything on a toolchain not in the module cache (named skip); Go 1.24, which no row covers |
| `test_forward_eval.py` | The graders can pass and can fail; the A/B runner separates arms and refuses partial runs | That the skill helps — only a live `eval_ab.py` run can show that, and none has been made |

**The golden layer is fixture-consistency testing, not forward evaluation.** It is named
"behavioral" in its own docstring, but it never hands a scenario to an agent and grades the
reply — it checks that each fixture declares a valid type/severity and that the strings the
fixture names appear in the docs. That is useful drift protection and it is not evidence of
behaviour; the distinction is recorded here rather than implied away.

**Which layers execute something.** `test_templates_compile.py` compiles and runs the Go examples
and the shipped scripts; `test_doc_execution.py` runs the documented commands and re-measures
documented tables; `test_forward_eval.py` runs its graders and the A/B runner, without a model.
The contract and golden layers only read files. The compile layer once left out `references/`, so
`defer debug.SetGCPercent(debug.SetGCPercent(-1))()` sat in a shipped template for a full release
without ever being handed to a compiler.

## Sixth review round (2026-09-18) — the prose layer had no guard at all

Rounds 1–4 hardened everything executable: templates compile and run under `-race`, the
"this does not compile" claim is compiled, both scripts are exercised, measured constants are
pinned. The *normative prose* was never covered, and a mutation sweep measured the size of
that hole: **26 mutations, 19 survived — a 73% escape rate.**

The root cause was structural, not a missing case. There was **no section-extraction helper
anywhere in the suite**, so ~94 of the contract assertions were `assertIn(phrase, whole
SKILL.md)`. That shape cannot tell "always X" from "never X" — it only sees the word X
somewhere in the file. What escaped:

| Mutation | Why it passed |
|---|---|
| Hard Rule 1 → "discarding with `_ =` is fine; the compiler keeps the call" | `var sink`, `measures nothing` still appear elsewhere |
| Hard Rule 2 → setup goes **after** `b.ResetTimer()` | `b.ResetTimer()` still appears |
| `-run='^$'` made optional | the string is used in six commands |
| `alloc_space` **is** memory footprint | the phrase is in the section either way |
| Critical `N/A` counts as a pass | ditto |
| benchstat reports **means**, not medians | ditto |
| `±` is a **coefficient of variation** | ditto |
| standard error shrinks **linearly** (`1/n`) | ditto |
| "boxing allocates" (the escape caveat deleted) | ditto |
| pprof default flag is `-alloc_space` | ditto |
| AP-5: "allocation figures differ sharply" | ditto |
| AP-5 pool counts edited to agree | no number was read by any test |
| `b.Loop` overhead figure → 0.02 ns/op | ditto |
| discard measured **above** baseline | ditto |
| interleaving is **AB-AB**, old always leads | ditto |
| the whole Interleave section renamed away | ditto |
| `gc_claim_check.sh` stops disabling GC | the script was run, never asserted to disable GC |
| COVERAGE.md's per-layer counts → 999 / 1 | only the **total** was pinned, so offsetting errors passed |

Four of the seven kills were also incidental: H3 / H4 died because the mutation happened to
delete a literal that a *golden fixture's* `coverage_rules` list names, not because any test
read the rule.

**What this round added.** `md_section` / `md_rows` / `numbered_rule` (fence-aware — a `#`
inside a ```bash block is a shell comment, and the first draft truncated every section at
one), then five classes built on them:

| Class | Pins |
|---|---|
| `SectionHelperTests` | the helpers themselves, including the fence-aware stop |
| `NormativeRuleDirectionTests` | each Hard Rule's direction inside its own numbered item, plus an enumeration guard so a new rule cannot arrive unpinned, plus a self-test that drives every assertion against synthetic **inverted** text |
| `ScorecardAndGateValuesPinnedTests` | tier bars recomputed from each tier's own checklist length; every rounding-table entry checked arithmetically; Evidence-Gate outcomes proven reachable in the Output Contract |
| `MeasuredClaimsPinnedTests` | every claim a measurement corrected, **and its inverse**; the AP-5 pool table's direction parsed from the numbers; provenance stamps checked per block |
| `AllowedToolsContractTests` (extended) | no shell may be pre-approved with a wildcard |

**Two defects found in this round's own guards, both fixed before shipping:**

- The provenance-stamp check searched the whole file, so gutting one `<!-- measured: … -->`
  passed on the strength of a different table's stamp. Now asserted per stamp.
- The counter-example classifier let a block's *body* vote. The GOOD interleave recipe says an
  interrupted run "cannot strand you on the wrong branch" — the word `wrong` marked the whole
  recommended recipe as a counter-example and exempted it. Classification now reads the
  `# GOOD:` / `# BAD:` label only.

**Content fixed in the same round** (each now pinned by one of the classes above):

- **A live cross-file contradiction.** SKILL.md forbids `git switch -`; `benchstat-guide.md`'s
  GOOD block used it. Verified: from `other`, `main` → `topic` → `-` lands on **master**. The
  guard written for exactly this required the command and the claim on one *line*, and the two
  halves sat five lines apart. The recipe now uses worktrees, and the guard is scoped to the
  command inside a non-counter-example segment.
- **"Profile the running program" had no path.** The Scope Gate sent readers there and nothing
  in the skill showed how — `net/http/pprof`, `?seconds=N`, the internal-port rule and the
  empty-mutex-profile trap are now in `pprof-analysis.md`.
- **PGO was absent** although Phase 2 produces exactly the profile it consumes.
- **`sync.Pool` returned uncapped buffers** in both examples. One oversized item pins its
  capacity for every worker that touches it; `maxPooled` is now in both, and the two files'
  reset conventions are reconciled explicitly rather than silently differing.
- **AP-3 argued from an unmeasured cost.** Measured (go1.26.1 darwin/arm64, 5 runs), the "BAD"
  modulo form and the "BETTER" fix are indistinguishable — 0.81–1.52 vs 0.80–1.60 ns/op. The
  entry now names the real problems (working-set size, `b.N`-dependent results) and carries
  the measurement that retired the old one.
- **`string(strconv.AppendInt(…))` was labelled "GOOD: no allocation" unconditionally.** It is
  0 allocs/op only while the result stays on the stack; stored to a package-level `string` it
  measures 8 B/op, 1 allocs/op (go1.26.1 darwin/arm64). This is the *same* escape caveat the
  file states for interface boxing twenty lines above — applied to one recipe and not its
  neighbour.
- **`allowed-tools` pre-approved two shells.** `Bash(bash*gc_claim_check.sh*)` matches
  `bash -c '<anything>' gc_claim_check.sh` — the wildcard sits exactly where `-c` goes. Both
  entries removed; the scripts prompt once, and SKILL.md says why so the next edit does not
  "fix" it by adding them back. `Bash(go test*)` still pre-approves `go test -exec=…`; that is
  unavoidable for this skill and is now recorded rather than overlooked.

## Known Coverage Gaps

| Gap | Priority |
|-----|----------|
| No live forward-eval run: `test_forward_eval.py` can hand its six scenarios to a model and grade the replies, but no model has answered them yet, so nothing shows that the skill improves a reply | **High** — the largest remaining gap |
| The direction guards pin the rules that exist today. A *new* Hard Rule is caught by `test_every_hard_rule_is_pinned_here`, but a new normative claim in a reference file is not — nothing enumerates those | Medium |
| `run_interleaved_bench.sh` is tested down to its ABBA execution order (stub binaries log their invocation sequence), and the `go test -c` builds documented in front of it run in `test_doc_execution.py`; the `git worktree` commands are not executed by any test | Low |
| AP-5's measured figures are pinned to the script's iteration constant by test, but the numbers themselves cannot be machine-compared — they vary by host. They carry an explicit toolchain/platform/date stamp instead | Low |
| sync.Pool before/after optimization fixture | Low |
| escape analysis workflow fixture | Low |
| Multi-environment comparison error fixture | Low |
## Seventh review round (2026-12-07) — nothing ran the commands, and everything ran on one toolchain

Every layer above read Markdown or compiled Go. None executed a shell command from the docs,
and every measurement came from go1.26.1. Both gaps shipped defects:

| Defect | Why no test saw it |
|---|---|
| All 10 profiling commands used `./pkg/...` or `./...`; every profile flag refuses several packages (`cannot use -cpuprofile flag with multiple packages`) | bash blocks were pattern-scanned for `git switch -` and `go test -c -o`, never run; the `-c -o` fix of round 2 was not swept to the profile flags |
| "Go ≥ 1.24: `b.Loop` is the default" — on 1.25 it disables inlining and reports 1 allocs/op for code that allocates nothing (go1.25.10; 1.26.1 and 1.27.4 report 0) | measured on 1.26 only |
| `benchstat -filter ".*/64B"` is a syntax error | the command was never run |
| `b.Run("old")` / `b.Run("new")` + benchstat gives no comparison without `impl=` names and `-col /impl` | ditto |
| `-blockprofilerate=100` described as "1 event in 100" (it is ns blocked per sample); `time.Sleep` said to appear in block profiles (it never does) | stated, never measured |
| pprof's web flame graph described root-at-bottom; it is root-at-top (`stacks.js`) | ditto |
| `int(h.Sum32()) % numShards` — negative index on 32-bit for ~48% of keys | the optimisation snippets were never compiled (the harness took `func Benchmark` blocks only) |

`test_doc_execution.py` closes the first two classes for every command and every version-gated
table now in the docs. `test_forward_eval.py` adds the harness for the missing layer — a task
handed to a model and graded — built on these same facts so it can tell a skill arm from a control
arm.

**There is still no forward eval result.** The harness, six scenarios and the A/B runner exist
and are tested offline; no live run has been made (12 model calls, run outside the sandbox).

Two errors in this round's own work, both caught before shipping: the new benchmark-patterns
text said `-count=10` alternates sub-benchmarks "within each round" — the run shows all ten
`plus` samples before the first `builder` sample; and the first block-profile probe asserted
that a pipe read leaves no trace — closing the pipe records ~13 µs of fd-lock contention, so the
test now compares recorded wait size instead of name presence.

**Mutation sweep (31 mutants, each on a copy of the skill dir, edit applied 1× each): 31/31
killed.** The one first-pass survivor was a gap in this round's own guard: renaming one Concat
variant off the `impl=` key still printed a `vs base` header, so the end-to-end test now requires
a compared row (a percentage and a p-value), not the header.
