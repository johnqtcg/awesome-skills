---
title: go-benchmark skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# go-benchmark Skill Design Rationale

`go-benchmark` is a skill for Go performance benchmarking and pprof profiling. Its core design idea is: **benchmark correctness must be enforced before measurement begins, because a corrupted benchmark produces numbers that look real but mean nothing.** That is why the skill leads with Hard Rules and Mandatory Gates rather than jumping straight to code generation. On Go 1.26 and later, those rules also make `for b.Loop()` the default loop form, because it keeps the benchmarked call from being optimized away and manages the timer itself.

## 1. Definition

`go-benchmark` is a structured Go performance engineering skill. Given source code, existing benchmark output, or a pprof profile, it classifies what the user actually has, determines whether the target is benchmarkable, selects the right benchmark shape, writes or reviews benchmark code against hard correctness rules, interprets statistical output, and ends every reply that wrote, reviewed, or analyzed something with a consistent quality report.

## 2. Background and Problems

The skill is not solving "developers don't know what a benchmark is." It is solving "benchmark code that looks correct but silently measures the wrong thing."

Without systematic guidance, benchmark failures cluster into two broad categories:

**Silent corruption** — the benchmark compiles and runs, but the measurement is invalid:

| Problem | Mechanism | Why it is hard to detect |
|---------|-----------|--------------------------|
| `_ = result` discards the return | If the compiler inlines the call and finds no side effects, it removes the call because its result is unused | Output still shows ns/op; it is just measuring loop overhead |
| `b.ResetTimer()` inside the loop | Accumulated time is discarded on every iteration; only the last iteration contributes | Output still shows ns/op, but the value is far too small and changes with the iteration count |
| Setup code runs inside the loop | Expensive one-time work (DB connect, fixture load) is measured on every iteration | ns/op is inflated; the benchmark measures setup, not the hot path |
| `b.Loop` on Go 1.24–1.25 | Calls in the loop body are not inlined there, so a value that would otherwise stay on the stack can end up on the heap | `allocs/op` shows an allocation that production code never makes |
| One shared result variable (sink) inside `b.RunParallel` | Every goroutine writes the same variable, so the benchmark itself has a data race | An ordinary run prints results as usual; only `-race` reports the problem |
| Profiling without `-run='^$'` | `go test -bench` also runs the package's unit tests, and their samples land in the same profile | A "hotspot" may really be test fixture setup |
| Missing `-benchmem` | `B/op` and `allocs/op` columns are absent | Allocation regressions are invisible; a function appears fast while silently growing GC pressure |

**Statistical invalidity** — the benchmark runs correctly, but the conclusions drawn from it are wrong:

| Problem | Consequence |
|---------|-------------|
| `-count=1` for a comparison | Single-run variance can be ±30%; any delta observed could be noise |
| `±` > 5% in benchstat | The run is noisy; a change no larger than that range is unlikely to be resolved |
| p > 0.05 treated as significant | False claims of improvement that may not reproduce in production |
| All runs of one version before all runs of the other | Changes in machine state between the two blocks (heat, frequency scaling, background load) are attributed to the code change |
| Comparing across environments | Results from different machines, Go versions, or CPU settings are not comparable |

A third failure mode matters especially for an AI-driven skill: **fabrication under uncertainty.** Without explicit rules, a model asked to "analyze performance" with no data may produce plausible-sounding ns/op estimates or invent flame graph hotspots. These outputs look authoritative but are purely speculative. The skill's design explicitly forbids this.

## 3. Comparison with Common Alternatives

| Dimension | `go-benchmark` skill | Ad-hoc benchmarking | pprof alone |
|-----------|---------------------|---------------------|-------------|
| Benchmarked call not optimized away | Hard Rule (mandatory) | Depends on developer knowledge | N/A |
| Timer placement | Hard Rule (mandatory) | Depends on developer knowledge | N/A |
| `-benchmem` enforcement | Hard Rule (mandatory) | Depends on developer habit | N/A |
| Statistical validity guidance | Built-in | Applied unevenly | N/A |
| Procedure for comparing two versions | Prebuilt binaries, run alternately | No fixed procedure | N/A |
| Honest degradation when data is missing | Explicit table | No rule stops the model from guessing | N/A |
| Benchmark shape selection | Scope Gate | Decided case by case | N/A |
| Output consistency | Output Contract + Auto Scorecard | None | None |
| Reference depth (patterns, antipatterns, optimization) | 5 reference files on demand | None | Limited |

The skill is not trying to replace `go test` or `go tool pprof`. It fills the layer between "I know these tools exist" and "I am using them correctly and drawing valid conclusions."

## 4. Core Design Rationale

### 4.1 Hard Rules Come First

Before any benchmark is written or reviewed, the Hard Rules are checked. They exist to prevent corruption that does not show in the benchmark output. The rules are numbered from 0, and "classic loop" means `for i := 0; i < b.N; i++`, as opposed to `for b.Loop()`:

| Rule | Problem it prevents |
|------|---------------------|
| 0. Check the toolchain first — `go version` decides the loop form | Phantom `allocs/op` from `b.Loop` on Go 1.24–1.25 |
| 1. Sink every result — assign to a package-level `var sink T` (classic loop only) | Compiler dead-code elimination of the benchmarked call |
| 2. Timer discipline — setup before `b.ResetTimer()`, teardown with `b.StopTimer()`/`b.StartTimer()` (classic loop only) | Setup time counted in the measurement |
| 3. Always `-benchmem` on measurement runs | Invisible allocation regressions |
| 4. `-count=10` for comparisons, `-count=5` for exploration, with the two versions interleaved | Statistically meaningless single-run deltas, and changes in machine state mistaken for an effect |
| 5. Never compare across environments | Machine-specific, non-transferable conclusions |

The sink rule deserves extra explanation because it is the least intuitive. Consider:

```go
// Looks correct — assigns to blank identifier
func BenchmarkWrong(b *testing.B) {
    for i := 0; i < b.N; i++ {
        _ = smallFunc(input)
    }
}
```

If a result is assigned only to `_`, the compiler can remove the call that produces it, but only after it has inlined that call and found no side effects. The benchmark then measures an empty loop. A call that is not inlined, such as `json.Marshal`, stays. The benchmark output does not show which of the two happened, so the rule asks for a sink in every classic loop. The skill's reference files record a measurement with a small function that is inlined and has no side effects: the `_ =` version took about 0.23 ns/op, the same as an empty loop, and the version with a sink took about 0.29 ns/op. The output still shows ns/op — it just shows the wrong number, and without the empty-loop figure the two results look alike.

The fix depends on the Go version, so Rule 0 checks the toolchain first:

```go
// Go 1.26 and later: b.Loop keeps the call alive and manages the timer
func BenchmarkRight(b *testing.B) {
    for b.Loop() {
        smallFunc(input)
    }
}

// Classic loop: the store to a package-level variable keeps the call alive
var sink Result // package-level, exported or unexported

func BenchmarkRightClassic(b *testing.B) {
    for i := 0; i < b.N; i++ {
        sink = smallFunc(input)
    }
}
```

With `b.Loop`, the timer starts at the first call and stops when the loop ends, and the loop body is not optimized away. Rules 1 and 2 are then guaranteed by the loop form and no longer depend on the author's attention. In a classic loop, the store to a package-level variable is observable, so the compiler cannot remove the call. This is why the skill treats the sink as Hard Rule #1 rather than a stylistic preference.

`b.Loop` does not exist before Go 1.24, and the skill names three more cases that need a different loop form:

- **Allocation counts on Go 1.24–1.25.** There `b.Loop` keeps calls alive by disabling their inlining. On go1.25.10, a small constructor measured 1 allocs/op under `b.Loop` and 0 in a classic loop. Production code never makes that extra allocation.
- **Operations below one nanosecond.** On the machine used for the measurements, an empty `b.Loop` costs about 1.7 ns per iteration and an empty classic loop about 0.23 ns. The skill uses the classic loop here and subtracts the empty-loop figure.
- **Parallel benchmarks.** Inside `b.RunParallel`, `pb.Next()` is the loop condition, and one package-level sink written by every goroutine is a data race. Each goroutine accumulates locally and publishes its result once, after the loop.

**Why not just catch violations during review?** Because the error is invisible at runtime. A corrupted benchmark compiles cleanly, runs silently, and produces output that looks exactly like valid output. The skill therefore checks the rules before a benchmark is written or reviewed, and prefers the loop form that rules out two of the mistakes, instead of looking for them after the numbers have been trusted.

### 4.2 Three Mandatory Gates Run Before Any Work

Three gates run in sequence before the skill produces any benchmark code, analysis, or advice:

```
Evidence Gate → Applicability Gate → Scope Gate
```

**Evidence Gate — classify what you actually have:**

| Available | Mode | Data-basis label |
|-----------|------|-----------------|
| Source code only, benchmarks to be written | `write` | `static analysis only` |
| Existing benchmark source to check | `review` | `static analysis only` |
| Benchmark output (text) | `analyze` | `benchmark output` |
| pprof profile | `analyze` | `pprof profile` |
| Neither code nor data | `none` | `none` |

The gate does two things. First, it forces a realistic assessment of capability: with source code only, the skill can write benchmarks and reason about likely escape points, but it cannot provide real ns/op or allocs/op numbers until the benchmarks have been run. Second, it supplies the `data_basis` label that appears in the Output Contract, making the response's epistemic foundation explicit to the reader. Checking existing benchmark code and interpreting its output are separate rows: the first needs only the source, which is compared with the Hard Rules, and the second needs the output. If the user supplies both, the skill does both; `mode` then names the task the user asked for, and `data_basis` the strongest evidence. When there is neither code nor data, both values are `none`: the skill answers a conceptual question directly, and for a task it explains the workflow and asks the user what they have.

**Applicability Gate — confirm the target is benchmarkable:**

Not every function is worth benchmarking. The gate stops the workflow for:
- Trivial wrappers with no meaningful computation (a single field access, a constant return).
- Functions whose output is non-deterministic with no stable hot path to isolate.

The gate's stop message is explicit: "No meaningful benchmark target found. [Reason]. Describe what you want to optimize and I will help identify the right approach." This is intentionally more useful than generating a benchmark that will produce noisy, uninterpretable results.

**Scope Gate — select the right benchmark shape:**

| Scenario | Shape |
|----------|-------|
| One function, one scenario | `BenchmarkFuncName` |
| Comparing two implementations in one package | `b.Run("impl=old", ...)` / `b.Run("impl=new", ...)` + `-count=10` + `benchstat -col /impl` |
| Comparing two commits | One test binary per commit, run alternately (see 4.9) |
| O(n) function where input size matters | Sub-benchmarks across ≥3 input sizes |
| Goroutine-safe or cache-contested code | `b.RunParallel` |
| No baseline yet | Profile the running program to find hotspots, then benchmark those |

The gate addresses the common failure of applying the wrong shape — for example, writing a single `BenchmarkFuncName` when the function is O(n) and the performance characteristic changes radically between small and large inputs. The sub-benchmark pattern exposes this scaling behavior; a flat benchmark hides it.

Two rows contain details that decide whether the shape works at all. Sub-benchmarks named plainly `old` and `new` give `benchstat` two unrelated rows and no p-value; only names of the form `key=value` can become columns that are compared. This shape also has a limit: `-count=10` takes all ten samples of one implementation before the first sample of the other, so it suits only differences well above the noise. When two implementations are close, each goes into its own binary, and the two are run alternately. And when no benchmark exists yet, `go test -bench` has nothing to profile, so the first profile has to come from the running program, or from one minimal benchmark of the suspected path.

### 4.3 Honest Degradation Is Written into the Evidence Gate

A model skill without explicit degradation rules may fill gaps with plausible-sounding content. For performance benchmarking, the consequences are particularly harmful: an invented ns/op number or a fabricated pprof hotspot creates false confidence, which is worse than admitting uncertainty.

`go-benchmark` handles this inside the Evidence Gate. The table that sets the mode and the label also states, for each availability level, what the skill can do and what it says when the user presses for more:

| Available | What you can do | If pressed further, say |
|-----------|----------------|----------------------------|
| Source code only | Write benchmarks + static alloc hints via `-gcflags="-m"` | "I can write the benchmarks and show likely escape points, but not real ns/op or allocs/op without running them." |
| Existing benchmark source | Check the source and its run command against the Hard Rules; return the corrected file | "I can show which rules this benchmark breaks, but not what the corrected one measures." |
| Benchmark output (text) | Interpret ns/op, flag high allocs | "I can interpret these, but without a pprof profile I can only point at likely hotspots, not confirm them." |
| pprof profile | Full Phase 3 analysis | — |
| Neither code nor data | Answer a conceptual question directly; for a task, explain the workflow and ask what they have | Ask what they have — do not guess |

The final row is the most important. When a user says "my service is slow" with nothing else attached, the correct response is to describe the three-phase workflow and ask what they can share — not to speculate about likely bottlenecks.

**Why not rely on the model's judgment?** Because with nothing to read, any bottleneck the model names is a guess. The table therefore fixes the response for each case in advance, and the skill adds one explicit ban: never invent benchmark numbers or pretend to read a flame graph that has not been provided.

### 4.4 Three-Phase Workflow Maps to Data Availability

The three-phase structure (Write → Run & Profile → Analyze & Optimize) is not a linear mandatory sequence. It is a map from what the user has to what work is possible:

- **Phase 1 (Write):** source code available, no runtime data. Output: benchmark file + run command. Cannot produce real numbers.
- **Phase 2 (Run & Profile):** provides exact commands for running benchmarks, comparing two versions, and generating pprof profiles. The agent can run them itself or hand them to the user.
- **Phase 3 (Analyze):** benchmark output or pprof profile available. Output: annotated interpretation, hotspot identification, per-hotspot fix with before/after code, next-step command.

This structure prevents two common mismatches:
- Skipping to analysis when no data exists.
- Staying in Phase 1 when the user has already provided pprof and wants optimization guidance.

The Evidence Gate determines which phase the response begins in. The phases are not re-executed in sequence on every request — they are entry points.

The `allowed-tools` list in the frontmatter supports Phase 2. It pre-approves most of the commands that the phase needs, such as `go test`, `go tool pprof`, and `benchstat`; without it, every one of these commands triggered a permission prompt. `bash` is deliberately left out. An earlier entry, `Bash(bash*gc_claim_check.sh*)`, had a wildcard directly after `bash`, so it also allowed `bash -c '<anything>'`. The comparison script described in 4.9 therefore asks for approval when it runs. So do the `git worktree` commands of that comparison, which are not on the list either.

### 4.5 Reference Files Are Split by Concern and Loaded on Demand

`go-benchmark` has five reference files:

| File | Content | Loaded when |
|------|---------|-------------|
| `benchmark-patterns.md` | Choosing the loop form, `key=value` names for comparisons, parallel benchmarks, multi-return sinks, sinks that change `B/op`, and `b.*` API details such as per-iteration setup/teardown, `b.SetBytes`, `b.ReportAllocs` | Phase 1: writing or reviewing benchmark code |
| `pprof-analysis.md` | Flame graph reading, alloc hotspot patterns, the four heap views, profiling a running program, mutex and block profiles, profile-guided optimization (PGO) | Phases 2 and 3: generating or reading pprof profiles and flame graphs |
| `optimization-patterns.md` | Fix recipes: `sync.Pool`, pre-allocation, interface boxing, string conversion, escape analysis, lock contention | Phase 3: applying fixes after profiling |
| `benchmark-antipatterns.md` | Extended anti-example catalog beyond the three inlined pairs | Extended review scenarios |
| `benchstat-guide.md` | Benchstat output, p-values, noise reduction, interleaved comparison, statistical validity | Analyzing benchstat with statistical rigor |

This split serves two goals. First, it keeps SKILL.md within the line budget that the test suite enforces — long enough to cover the full workflow with precision, short enough to stay focused. Second, it means a Phase 1 request (writing benchmarks) does not have to load pprof analysis content, and a Phase 3 request (reading a flame graph) does not have to load benchmark writing patterns. Each request pays only for what it needs.

The decision of which file to load is made by explicit rules in SKILL.md, not by the model's judgment about what might be relevant. This is the same principle as the Evidence Gate: determinism over improvisation.

A shared recipe is also kept in only one place. The `sync.Pool` recipe is in `optimization-patterns.md`, and SKILL.md points to it instead of carrying a second copy that could drift.

### 4.6 Output Contract Makes Every Response Verifiable

Every `go-benchmark` response must declare four fields:

| Field | Allowed values |
|-------|---------------|
| `mode` | `write` \| `review` \| `analyze` \| `none` |
| `data_basis` | `static analysis only` \| `benchmark output` \| `pprof profile` \| `none` |
| `scorecard_result` | The full Auto Scorecard block, or `N/A (nothing to score)` for a question without code, output, or profile |
| `profiling_method` | `none` \| `cpu` \| `memory` \| `mutex` \| `block` |

Omitting any field is treated as a contract violation.

The purpose of the contract is not formality — it is verifiability. A user reading the response can immediately check: "Did this claim to produce real numbers when only source code was provided?" (Answered by `data_basis`.) "Did every applicable Critical item pass?" (Answered by `scorecard_result`.) "Did the analysis use CPU profiling or memory profiling?" (Answered by `profiling_method`.)

Without the contract, quality checking relies on reading the full response carefully. With it, the quality signals are stated explicitly in every response.

Every allowed value can be reached from some outcome of the gates, and that is why `none` is allowed. If the contract had no value for "no code and no data", a response could satisfy it only by inventing one. A plain question therefore gets the four fields on one line and no Scorecard block.

### 4.7 Auto Scorecard Ends Every Reply That Has Work to Score

Every reply that wrote, reviewed, or analyzed something ends with the Auto Scorecard. It checks the work against three tiers of criteria:

**Critical (any applicable failure means redo):**
- The loop body cannot be optimized away, either because it uses `for b.Loop()` or because a classic loop assigns to a package-level sink.
- `-benchmem` is included in every measurement run, or every benchmark measured calls `b.ReportAllocs()`.
- The timer excludes setup. `b.Loop()` does this automatically; a classic loop needs a correctly placed `b.ResetTimer()`.
- No shared variable is written inside a `b.RunParallel` body.

**Standard (at least 80% of the applicable items):**
- `-count=10` (or higher) for comparative benchmarks; `-count=5` is acceptable for exploratory runs.
- O(n) functions have sub-benchmarks across ≥3 input sizes.
- `benchstat` is used when comparing two implementations.
- Explicit alloc target stated (e.g., "goal: ≤1 allocs/op").
- Profile files named descriptively, not left as default.

**Hygiene (at least 75% of the applicable items):**
- Parallel benchmark added if function is called from multiple goroutines.
- Sub-benchmark names are human-readable.
- pprof analysis calls out top-3 hotspot functions by name.
- Environment noted when sharing results (Go version, CPU, OS).

The tiering is intentional. Critical rules protect against invalid measurements — a single violation means the work has to be redone. Standard rules protect against insufficient rigor, and Hygiene rules reflect good practice. If every item in one of these two tiers applies, one item may fail. Once an item is `N/A`, the threshold is rounded up, so all the remaining items have to pass.

Two decisions keep the score meaningful:

- **It grades a property, not an identifier.** The first Critical item asks whether the loop body can be optimized away, not whether the code contains a variable named `sink`. Requiring that name would fail a correct `b.Loop()` benchmark.
- **It scores only what the evidence can decide.** Loop form and timer placement can be seen only in source code, `-benchmem` and `-count` only in the run command, and hotspot names only in a profile. An item that the available evidence cannot decide is marked `N/A`. A Critical `N/A` does not count as a pass: if every Critical item is `N/A`, the skill says that it cannot verify them and asks for the source file.

In the April 2026 evaluation of an earlier version, across 24 assertions in 3 test scenarios, With-Skill passed 100%; Without-Skill passed 46%. The widest gap was in output structure, which is what the Output Contract and the Scorecard enforce: neither appeared in any of the three replies without the skill. The gap was smallest in reading benchstat output, where the model without the skill already judged p-values and noise correctly. Section 4.10 explains which part of this evaluation no longer applies.

### 4.8 Anti-Examples Are Inlined, Not Just Referenced

SKILL.md contains three BAD/GOOD code pairs directly in the body:

1. `_ = smallFunc(input)` in a classic loop vs `for b.Loop()` — the compiler removes an inlined call whose result is unused.
2. Setup inside the loop vs setup before the loop — measuring setup instead of the hot path.
3. One run vs ten runs that alternate with the baseline + benchstat — statistically invalid delta.

These are the three most common silent benchmark errors. They are inlined (not in a reference file), so every review can compare incoming code with them without loading another file. Edge cases are in `benchmark-antipatterns.md`, which is loaded on demand.

The test suite's golden fixtures (BENCH-001 through BENCH-011) record these errors and related scenarios. The tests check that the fixtures and the text of the skill agree, and they run the good-practice snippets under `-race`. They do not show how a model answers.

### 4.9 Comparisons and Profiles Follow a Fixed Procedure

A correct benchmark can still lead to a wrong conclusion if the two versions are run carelessly. Phase 2 therefore prescribes how to compare two commits: build one test binary per commit in separate git worktrees, then let `scripts/run_interleaved_bench.sh` run the two binaries alternately. Each part of the procedure has a reason:

- **Alternating runs.** If all samples of the old version run before all samples of the new one, any change in machine state in between ends up in the difference and is attributed to the code change. Alternating spreads it over both sides and needs no extra samples.
- **ABBA order.** The side that runs first changes every round, so a short-lived effect such as a warm cache cannot always favor the same side.
- **Prebuilt binaries.** Compilation stays out of the measured window, and the worktrees leave the user's own checkout untouched.
- **No reuse of result files.** The script refuses to run when a result file already exists, because `benchstat` groups samples by benchmark name and would mix an old run into the new comparison.

The skill also limits what may be concluded from the `benchstat` output. `±` is the range of the confidence interval around the median, not a coefficient of variation, and `~` is reported as "no measurable change". A small p-value shows that the two sample sets differ, not that the code change caused the difference: in one measurement, an unmodified copy of the same package came out 2.43% slower with p=0.000. The noise of the machine itself has to be known before a small improvement can be believed.

A profile can mislead without any error message as well, so the profiling commands follow fixed rules too:

- `-run='^$'` is mandatory. Without it the package's unit tests run too, and a "hotspot" may turn out to be test fixture setup.
- Each command names exactly one package, because `go test` refuses a profile flag when the pattern matches several.
- Profile files get descriptive names. A generic `cpu.prof` is overwritten by the next run, and `-diff_base` then compares the file with itself.
- The heap view depends on the question: `-alloc_objects` for GC pressure, `-inuse_space` for memory that is still in use. `alloc_space` is a total since the process started, not a memory footprint, and none of the four views is RSS.

### 4.10 The Skill Checks Its Own Advice by Running It

A skill about trustworthy numbers has to get its own facts right. Several of its earlier statements turned out to be wrong when they were checked, for example that disabling GC makes `allocs/op` more stable, that converting a value to `any` always allocates, and that `b.Loop` can be recommended from Go 1.24 on without restriction. Its profiling commands used package patterns such as `./...`. `go test` rejects a profile flag when the pattern matches several packages, and no test had ever run these commands.

The regression suite therefore executes the advice instead of only reading it:

- Every Go example in SKILL.md and the reference files that is not labeled `BAD` is compiled in a package of its own, and every benchmark among them runs under `-race`. The `sync.Pool` recipe and the sharding example are run as well.
- The recommended `go test` commands run in a small module with two packages, and the recommended `benchstat` commands run on sample result files.
- The allocation counts that `benchmark-patterns.md` gives for `b.Loop` and for sinks are measured again on each listed toolchain that is available on the machine.
- Each Hard Rule has a test that fails if the rule is reversed. Earlier tests only looked for key phrases, and they still passed after a rule had been turned into its opposite.

The tests that need Go or `benchstat` are skipped on a machine where that tool is not installed.

The tables of measurements in `benchmark-patterns.md`, `benchmark-antipatterns.md`, and `optimization-patterns.md` name the Go version and the platform they come from, because the figures vary from one machine to another. `scripts/gc_claim_check.sh` repeats the measurements behind the GC claims, so a reader can check them locally.

None of this shows that a model follows the rules. The April 2026 evaluation compared replies with and without the skill, but it measured an earlier version, and part of the gap it found does not exist under the current rules. In the writing scenario, the model without the skill used `for b.Loop()` and no sink. The report counted that as a failure, but the current rules accept it. A new A/B script, `scripts/eval_ab.py`, exists, but no live comparison has been run with it yet.

## 5. Problems This Design Addresses

Cross-referencing `SKILL.md`, the reference files, the test suite, and the evaluation report, the skill targets these concrete engineering problems:

| Problem | Corresponding design | Practical effect |
|---------|---------------------|-----------------|
| Silent benchmark corruption via `_ =` | `b.Loop` by default, Hard Rule #1 (sink) in classic loops + inlined anti-example | Checked before the benchmark is written; not detectable from benchmark output alone |
| Timer corrupted by setup in loop | Hard Rule #2 (timer discipline) + inlined anti-example | Identified with specific line reference and one-line fix |
| Loop form that does not suit the Go version | Hard Rule #0 (toolchain check) | No phantom `allocs/op` from `b.Loop` on Go 1.24–1.25 |
| Data race in a parallel benchmark | Critical Scorecard item + race-free template | The template avoids the race, and one run under `-race` confirms it |
| Missing `-benchmem` | Hard Rule #3 | Allocation regressions stay visible on every measurement run |
| Statistically invalid comparisons | Hard Rule #4 (`-count=10`) | Prevents claims from noisy single-run deltas |
| Changes in machine state attributed to the code change | `scripts/run_interleaved_bench.sh` | The effect is spread over both versions |
| Unit tests or overwritten files distort a profile | Fixed rules for profiling commands | The profile contains only the benchmark, and the baseline is not overwritten |
| Cross-environment comparison | Hard Rule #5 | Prevents non-transferable conclusions |
| Benchmarking untargetable functions | Applicability Gate | Stops before generating useless code |
| Wrong benchmark shape for the scenario | Scope Gate | O(n) functions get size sweeps; concurrent code gets RunParallel |
| Fabricated analysis when no data exists | Honest Degradation in the Evidence Gate | Every degradation path is explicit, not model-discretion |
| Inconsistent output quality | Output Contract + Auto Scorecard | Every response declares its data basis, and scored work also shows its quality status |
| Benchmark patterns not recalled in full | 5 reference files loaded on demand | API depth available without bloating the main file |
| Wrong advice in the skill itself | Tests that run the `go test` and `benchstat` commands and the benchmark templates | A command that does not run, or a `b.Loop` figure that no longer holds, fails the suite |

## 6. Key Highlights

### 6.1 Preventing Silent Corruption Before It Happens

The most important contribution of this skill is that it catches the class of errors that are invisible at runtime. A benchmark producing wrong numbers looks identical to one producing correct numbers. Hard Rules convert this invisible risk into a mandatory pre-flight check, and on Go 1.26 and later the `b.Loop` default rules out two of these errors by itself.

### 6.2 Making the Evidence Explicit

Every response declares its `data_basis`. This forces honest accounting: if only source code was available, the response cannot claim to provide real ns/op values. The Evidence Gate, which includes the Honest Degradation rules, makes this accounting a fixed step rather than a matter of individual discipline.

### 6.3 Consistent Output Makes Quality Auditable

The Output Contract requires every `go-benchmark` response to state the same four fields. The Auto Scorecard requires every reply that wrote, reviewed, or analyzed something to end with a quality summary in a fixed format. This makes it possible to audit a batch of benchmark reviews without reading each response in full.

### 6.4 Reference Depth Without Context Bloat

Five reference files covering benchmark patterns, pprof analysis, optimization fixes, antipatterns, and benchstat interpretation give the skill genuine depth for complex tasks — without burdening simple requests with content they do not need. The skill loads only what the current request requires.

### 6.5 Its Own Advice Is Tested by Running It

The regression suite runs the documented `go test` and `benchstat` commands and every recommended benchmark template, and it repeats the allocation measurements for `b.Loop` and for sinks. This matters for this skill in particular, because some of its earlier advice sounded right and turned out to be wrong when it was run.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Writing benchmark functions from scratch | Yes | All Hard Rules enforced at generation time |
| Reviewing existing benchmarks for correctness | Yes | Systematic Hard Rule audit vs. pattern matching |
| Interpreting benchstat output | Yes | p-value, `±` threshold, and statistical validity guidance, although the model already did most of this without the skill in the April 2026 evaluation |
| Reading a pprof flame graph | Yes | Hotspot identification, alloc vs. time profiling selection |
| Finding the hotspots of a running Go service | Yes | `pprof-analysis.md` explains how to profile a running program; benchmarks are then written for the hotspots found |
| Comparing two implementations or two commits | Yes | Scope Gate selects the right shape; Hard Rule #4 requires `-count=10`; two commits, or two implementations that are close, are run alternately |
| Profiling a trivial wrapper | No | Applicability Gate stops this explicitly |
| Getting real ns/op without running the code | No | Evidence Gate declares `static analysis only`; no fabrication |
| Benchmarking across two machines to compare | No | Hard Rule #5 prevents this conclusion |

## 8. Conclusion

The skill's real strength is not that it generates syntactically correct benchmark code. It is that it enforces the correctness properties that make benchmark results trustworthy. Through Hard Rules that start from the toolchain, three Mandatory Gates with Honest Degradation built in, a fixed procedure for comparisons and profiles, and a consistent Output Contract, it converts a domain where errors are invisible and conclusions are frequently wrong into a domain where quality is checkable and claims are grounded in declared evidence.

From a design standpoint, this skill is a clear example of one core principle: **the output of a benchmark is not a number — it is a claim about the performance of code. Claims require evidence, and evidence requires honesty about what was actually measured.** Every design decision in `go-benchmark` follows from this principle. The skill holds its own advice to the same standard: its `go test` and `benchstat` commands and its benchmark templates are tested by running them.

## 9. Document Maintenance

This document should be updated when:

- The Hard Rules, loop-form exceptions, Mandatory Gates, workflow, Output Contract, Auto Scorecard, or `allowed-tools` in `skills/go-benchmark/SKILL.md` change.
- Any reference file in `skills/go-benchmark/references/` changes substantially.
- The comparison procedure in `skills/go-benchmark/scripts/run_interleaved_bench.sh` changes.
- Key data in `evaluate/go-benchmark-skill-eval-report.md` or `evaluate/go-benchmark-skill-eval-report.zh-CN.md` that supports conclusions in this document changes, or a live comparison is run with `skills/go-benchmark/scripts/eval_ab.py`.
- The golden fixture set in `skills/go-benchmark/scripts/tests/golden/` is expanded or revised, or `skills/go-benchmark/scripts/tests/COVERAGE.md` changes what a test layer proves.

Review quarterly; review immediately if the `go-benchmark` skill undergoes significant refactoring.

## 10. Further Reading

- `skills/go-benchmark/SKILL.md`
- `skills/go-benchmark/references/benchmark-patterns.md`
- `skills/go-benchmark/references/pprof-analysis.md`
- `skills/go-benchmark/references/optimization-patterns.md`
- `skills/go-benchmark/references/benchmark-antipatterns.md`
- `skills/go-benchmark/references/benchstat-guide.md`
- `skills/go-benchmark/scripts/run_interleaved_bench.sh`
- `skills/go-benchmark/scripts/gc_claim_check.sh`
- `skills/go-benchmark/scripts/eval_ab.py`
- `skills/go-benchmark/scripts/tests/COVERAGE.md`
- `evaluate/go-benchmark-skill-eval-report.md`
- `evaluate/go-benchmark-skill-eval-report.zh-CN.md`