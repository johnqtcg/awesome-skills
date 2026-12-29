---
title: fuzzing-test skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# fuzzing-test Skill Design Rationale

`fuzzing-test` is a high-signal decision and generation framework for Go fuzz testing. Its core idea is: **fuzzing starts with deciding whether the target is worth fuzzing, whether native Go fuzzing can drive it effectively, whether a strong oracle exists, and whether the cost is justified.** That is why the skill turns the Applicability Gate, Target Priority, Risk and Cost, Execution Integrity, Crash Handling, and structured reporting into one explicit engineering path. It also requires the harness itself to be checked, because a harness can report bugs in correct code, or discard almost all of its inputs without any message.

## 1. Definition

`fuzzing-test` is used for Go-code scenarios such as:

- generating fuzz tests for parsers, decoders, and protocol handlers,
- designing round-trip or property-style oracles for codecs, validators, and state transitions,
- comparing a rewritten implementation with its reference, and fuzzing functions that take a struct,
- prioritizing among multiple candidate fuzz targets,
- explicitly rejecting targets that are not worth fuzzing and recommending alternatives,
- preserving crash corpus, adding regressions, and documenting root cause after failures,
- shaping local and CI fuzz-cost strategies.

Its output is not only fuzz code. It also includes:

- an Applicability Verdict,
- concrete reasons for the verdict,
- the resulting Action (implement, stop, or redirect),

When a target is suitable and the workflow proceeds into implementation, the skill also asks the report to cover:

- a cost class and suggested fuzz-time budget,
- execution status and commands,
- quality scoring and corpus policy.

From a design perspective, it is much closer to a fuzz engineering decision framework than to a prompt that merely emits `testing.F` boilerplate.

## 2. Background and Problems

The core problem this skill addresses is not "people do not know the syntax of `f.Fuzz(...)`." It is that real Go fuzzing work tends to fail in two opposite ways:

- clearly unsuitable targets still get fuzz harnesses,
- clearly suitable targets get only a minimal runnable harness with weak bug-finding yield.

Without a clear framework, failures usually cluster into eleven categories:

| Problem | Typical consequence |
|---------|---------------------|
| Suitability is never checked first | Network-, DB-, or global-state paths get low-value fuzz harnesses |
| Oracle is vague, or is declared and then never checked | The test cannot fail for the reason it was written |
| Target priority is never ranked | Teams spend budget on low-yield functions while missing parser/decoder entry points |
| No size guard exists | Long fuzz runs risk OOM or pathological allocation paths |
| Seeds are invented casually | Initial corpus has shallow structure and may never reach the code that contains the bug |
| The harness decodes the fuzz bytes and skips on error | Almost all inputs are discarded before they reach the target, and Go does not report it |
| The oracle asks for more than the codec promises | The harness reports a bug in correct code |
| Fuzz cost is never classified | Local, PR, and nightly budgets become uncontrolled |
| Crash handling is incomplete | Bugs get fixed without preserving corpus or adding deterministic regressions |
| A run is reported without checking its output | An environment error is taken for a bug, or a run that fuzzed nothing is reported as clean |
| Output is unstructured | Teams cannot tell why a target was accepted or rejected, or what to run next |

The design logic of `fuzzing-test` is to make "should this target be fuzzed?" explicit before "how should the fuzz harness be written?"

## 3. Comparison with Common Alternatives

Before looking at the internals, it helps to compare the skill with a few common alternatives:

| Dimension | `fuzzing-test` skill | Asking a model to "write a fuzz test" | Manually adding scattered `FuzzXxx` harnesses |
|-----------|----------------------|---------------------------------------|----------------------------------------------|
| Suitability judgment | Strong | Weak | Weak |
| Rejection of unsuitable targets | Strong | Weak | Weak |
| Target prioritization | Strong | Weak | Weak |
| Oracle discipline | Strong | Medium | Medium |
| Size-guard discipline | Strong | Weak | Weak |
| Cost classification | Strong | Weak | Weak |
| Crash closure | Strong | Medium | Weak |
| Auditability of output | Strong | Weak | Weak |

Its value is not only that it can generate fuzz code. Its value is that it turns fuzzing from a one-off code patch into a test workflow that can be justified, audited, and governed.

## 4. Core Design Rationale

### 4.1 The Applicability Gate Must Come First

The first principle of `fuzzing-test` is simple: **before any fuzz code is written, the Applicability Gate must run.**

It requires a target to be judged on five conditions:

1. whether it has meaningful input space,
2. whether it can be driven by Go-supported fuzz parameter types,
3. whether it has a clear oracle or invariant,
4. whether it is deterministic and local enough,
5. whether it is fast enough for high-iteration fuzzing.

This is critical because the biggest source of waste in fuzzing is not ugly code. It is choosing the wrong target from the start. The `Eval 2` delta in the March 2026 evaluation, which measured an earlier version of the skill, makes this especially visible: with-skill rejected a network-dependent target outright, while without-skill creatively constructed a workaround that may run but no longer reflects the best bug-finding path.

### 4.2 Checks 1, 2 and 3 Are Hard Stops

Three Applicability checks are independently blocking:

- Check 1: whether the target has a meaningful input space,
- Check 2: whether the target can be driven effectively by native Go fuzz parameter types,
- Check 3: whether a clear oracle exists.

If any one fails, the workflow stops. That is a very strong and very intentional design choice:

- without a meaningful input space, a fuzzer explores one path and finds nothing a
  table-driven test would not,
- without fuzz-compatible types, the native harness cannot explore the real input space,
- without an oracle, even millions of iterations cannot reliably detect logic bugs.

Checks 4 and 5 are only soft warnings, marked `Warn` and never `Fail`: the skill proceeds, flags the risk, and adjusts the cost class. Regression tests require `SKILL.md` and `applicability-checklist.md` to name the same three blocking checks, and every worked example that rejects a target to do so on one of them.

Check 3 asks whether a bug could be recognized, not whether the harness contains an assertion. "No panic for any input" is therefore an accepted oracle: the Go fuzzer already fails the target on any panic, and a one-line comment shows that the missing assertion is deliberate. What the skill rejects is a mismatch. A harness that declares a round-trip, differential, or domain-constraint oracle and then drops the result cannot fail for the reason it was written. The scorecard therefore grades a harness against the oracle it declared, not by searching for `t.Fatal`.

### 4.3 It First Decides Whether Rejection Is Appropriate vs. Defaulting to a Workaround

One of the most distinctive parts of this skill is not its generation ability, but its refusal ability.

When a target is not well suited to fuzzing, many models tend to:

- stub an HTTP or DB layer,
- reshape inputs until a harness becomes technically possible,
- reduce the target to a weakened no-panic path.

Those approaches are not completely useless, but they can hide a more important engineering fact: **the requested target is not necessarily the most valuable thing to fuzz.** The March 2026 evaluation shows when this happens. In a package with several candidates, even the model without the skill left out the network-dependent function. When such a function was the only one requested, it stubbed the HTTP layer, in effect fuzzed the JSON parsing behind it instead of the requested method, and did not tell the user that there was a better option.

The current contract is more specific than a blanket refusal posture. When Check 1, 2, or 3 fails, the skill hard-stops. External dependencies are treated as a question of scope instead:

- if the harness would touch a live database, network, or clock, the skill stubs that dependency or extracts the pure layer and fuzzes that; only when neither is possible does it stop and say so,
- if the dependency is already stubbed but the results still vary, the skill proceeds, flags the non-determinism, and raises the cost class,
- if the target only reads injected configuration or state deterministically, there is no warning.

So the skill may stub a dependency too, but as a decision about what to fuzz, not as a way around a failed check. That is why `fuzzing-test` first clarifies the applicability facts and then recommends better alternatives, such as:

- fuzz a pure parser or mapping function instead,
- use table-driven unit tests for trivial logic,
- use integration tests for real DB / network paths,
- use property-based testing where complex generators are the real need.

That makes it more like a testing decision assistant than a code generator that feels obliged to emit code every time.

### 4.4 The Target Priority Gate Is a Separate Layer

When a package contains multiple possible fuzz targets, `fuzzing-test` does not assume they should all be fuzzed. It requires ranking them by expected bug-finding yield:

1. Tier 1: parsers / decoders / protocol handlers / compression / encoding,
2. Tier 2: round-trip encode / decode paths, validators / sanitizers, and state transitions with strict invariants,
3. Tier 3: differential comparison candidates, formatters / renderers, and ordinary configuration loaders.

This is an engineering-focused decision because fuzz budgets are always limited. Priority solves not "which function is more interesting?" but "which target is most likely to find real bugs within bounded time?"

That is also why `references/target-priority.md` exists as a separate asset. It is not extra commentary; it is a resource-allocation rule.

### 4.5 Size Guard Is Treated as a Critical Quality Requirement

The current Quality Scorecard puts size guards in the Critical section, requiring every `[]byte` / `string` harness to bound input size. The other two Critical items are the applicability verdict and an oracle that can actually fail. If any of the three is missing, the harness fails the whole scorecard, however well it does on the Standard and Hygiene items.

This is highly practical. Many baseline fuzz harnesses look fine in terms of seeds and oracles, but they omit:

- `len(data) > N`,
- upper bounds for expensive payloads.

Short local runs may still pass, but once the harness enters longer fuzz windows, scheduled CI, or multi-worker execution, OOM and allocation blow-up risk rises quickly. The evaluation report makes this visible as well: in the two scenarios with suitable targets, all five with-skill harnesses had a size guard, and none of the five without-skill harnesses did.

The size guard is also the only skip that needs no measurement. When a harness calls `t.Skip()` for any other reason, for example an impossible combination of parameters, the skip rate, that is, the share of inputs it skips, has to be measured (see 4.13).

### 4.6 Seed Mining Is Designed as "Find Real Inputs First, Then Write `f.Add(...)`"

`fuzzing-test` explicitly requires seed mining before writing `f.Add(...)` calls:

- mine real inputs from existing unit tests,
- scan `testdata/`, fixtures, samples, and golden files,
- extract payloads from production-like config or data files when relevant.

This matters because seeds are not just decoration. Their real value is that they:

- help the mutator enter meaningful structural space quickly,
- increase early coverage depth,
- reach the code that the oracle protects.

The last point was measured. Against a codec altered to flip the sign of large integers, the seed `int32(-1<<30)` exposed the defect at once, while the seeds `0`, `1`, and `-1` had still not exposed it after 25 seconds. Seeds do not lower a high skip rate, however. That depends on how the harness builds its input (see 4.13).

The skill even requires each target's seeds to cover at least three structural categories. That shows it cares not only whether seeds exist, but whether they are exploration-worthy. At least one seed must be valid, and all of them must pass on a correct implementation. The seeds in the skill's own templates are marked as placeholders and have to be replaced.

A new package may have no tests or data to mine. A plain ban on invented seeds could not be followed there, so the skill allows seeds derived from the declared contract, such as the struct definition or the format specification, and labels them `constructed (no corpus available)` in the report. What it forbids is inventing data and presenting it as real.

### 4.7 The Risk and Cost Gate Makes Fuzz Budgets Explicit

`fuzzing-test` classifies targets as `Low`, `Medium`, or `High` cost, and ties each class to different time-budget guidance:

- `Low`: local fuzz for 30-60 seconds,
- `Medium`: local fuzz for 15-45 seconds with stricter guards,
- `High`: corpus replay in PRs, real fuzzing moved to nightly or scheduled lanes.

This is a mature design because fuzzing is not simply "the longer, the better." It depends on:

- per-call execution cost,
- skip rate,
- memory profile,
- what CI can actually afford.

Making cost class part of the output helps teams treat fuzzing as a planned testing asset rather than a personal experiment.

### 4.8 It Draws a Boundary Between Native Fuzzing and Property-Based Testing

`fuzzing-test` explicitly distinguishes between:

- good native fuzzing targets: byte/string-like inputs, crash discovery, parsers,
- good property-based testing targets: complex generators, rich domain constraints, or targets that would spend most fuzz iterations in `t.Skip()`.

That boundary is important because many Go testing questions are not really "should we do generative testing?" but "should we use fuzzing or property-based testing here?"

The skill does not argue that one technique is universally better. It chooses based on target structure. That makes it more mature than a prompt that only knows how to emit fuzz harnesses.

A struct parameter is not by itself a reason to leave native fuzzing, because the struct's fields can be passed as fuzz arguments (see 4.13). The two techniques can also be combined on one target: fuzzing to find crashes, and property-based testing to check domain invariants.

### 4.9 Crash Handling Requires Corpus Preservation and Deterministic Regression

When fuzzing finds a crash, `fuzzing-test` requires a full closure loop:

1. record the minimal reproduction command,
2. keep the crashing corpus,
3. classify the failure type,
4. fix with minimal code change,
5. replay corpus and rerun a short fuzz burst,
6. document root cause and the prevention guard.

This is highly valuable because the biggest benefit of fuzzing is rarely "it ran for a long time." It is "the discovered bug became a durable regression asset." If the crashing input never lands in `<pkg>/testdata/fuzz/FuzzXxx/`, the same defect can easily reappear later.

When a round-trip or differential check fails, one question has to be settled before anything is fixed: is the harness wrong, or the implementation? The skill answers it from the documented contract, not from confidence in the code, because finding bugs in code its author believed correct is the whole point of fuzzing. The crash report must record one of three verdicts, together with the contract clause that decided it:

- `harness_wrong`: the contract does not require this input to be preserved, so the harness gets a domain guard (see 4.12),
- `implementation_wrong`: the contract says the value must survive, so the implementation has a bug, and the input is kept as a regression corpus entry,
- `contract_ambiguous`: the contract settles neither side, so the failure is reported as an open question with its reproducer.

A harness fix that cites no clause cannot be told apart from hiding a bug. Whatever the verdict, the reproducer is kept, and no assertion is relaxed just to make the test pass again.

### 4.10 References Are Loaded Selectively vs. Expanded Every Time

The reference structure in `fuzzing-test` is intentionally restrained:

- `applicability-checklist.md` is loaded for the details of a suitability decision: borderline cases, accepted oracle forms, and the Go version check,
- `target-priority.md` is loaded only when three or more candidates need prioritization,
- `crash-handling.md` is loaded only after an actual crash,
- `ci-strategy.md` is loaded only when CI integration is requested,
- `advanced-tuning.md` is loaded only for tuning, skip-rate measurement, nested struct input, OOM, leak, or flaky-run work, or when a run passed without fuzzing,
- `anti-examples.md` is loaded only to avoid or check for common harness mistakes.

This is a strong design choice because fuzz tasks differ widely. Most ordinary generation tasks need only the gate rules and templates. Heavier contexts such as crash closure, CI integration, or performance tuning should not be paid for on every invocation.

This is a classic production-grade pattern: keep the default context compact, and load heavy engineering detail only when it becomes relevant.

The March 2026 evaluation named the size of `SKILL.md` as the main risk and suggested trimming its coverage-feedback, troubleshooting, anti-example, and Go-version content. Most of that detail now lives in the references. A regression test also holds `SKILL.md` to a line budget, because the whole file is loaded every time the skill is triggered. The budget counts lines, not words, however. Compared with the evaluated version, the file has fewer lines but more words, so loading it has not become cheaper.

### 4.11 Go Version, Race, Parallelism, and Struct-Aware Input Are Part of the Same Framework

The current skill goes beyond basic `testing.F` generation and explicitly includes:

- a Go Version Gate,
- race detection alongside fuzzing,
- worker-parallelism guidance,
- struct input built from native fuzz arguments (see 4.13),
- fuzz performance baseline measurement.

That means the design goal is no longer merely "generate a harness." It is to address the real engineering questions that appear throughout a fuzzing lifecycle:

- does the toolchain that runs the tests support `testing.F`,
- should a concurrent path also be fuzzed under `-race`,
- how many workers can run in parallel, given the target's memory use and the CI runner,
- how can a struct be fuzzed without decoding it in the harness,
- is the current `execs/sec` baseline high enough to justify longer fuzz windows.

The version gate looks at the toolchain, not at `go.mod`. `testing.F` belongs to the standard library, so `go version` decides whether it exists: below 1.18 the skill stops, and from 1.18 on it proceeds. A low `go` directive only limits which language features the harness may use. A gate on the directive would wrongly stop legacy modules, which are the ones that most need fuzzing.

That makes the skill much closer to a fuzz engineering handbook than to a single-pass code template.

### 4.12 A Round-Trip Oracle Must Hold on Correct Code

A round-trip harness can fail although the code under test is right. Its seeds are only part of its input. The fuzzer generates the rest, including values that the codec is allowed to change. `encoding/json`, for example, replaces invalid UTF-8 with U+FFFD, so a harness that only checks `got != orig` reports a mismatch against a correct codec within a second. An earlier version of the skill's own round-trip template had exactly this defect.

The template therefore carries a domain guard, which skips every input that the codec may legitimately rewrite before the assertion is reached. When no guard can express the contract, the skill falls back to a weaker check: after one encode/decode pass, a second pass must not change the value again. This order of preference rests on a measurement: against a codec altered to flip the sign of large integers, the guarded comparison caught the defect and the weaker check missed it.

Before such a harness is trusted, it has to pass two commands:

- a seed replay with `-v`, because a seed that the guard skips tests nothing, yet the package still reports `ok`,
- a short fuzz run, which has to generate inputs (see 4.15) and stay clean; if it does not stay clean, the failure goes through the verdict described in 4.9.

### 4.13 Struct Fields Become Fuzz Arguments, and the Skip Rate Is Measured

When a target takes a struct, the obvious harness accepts `[]byte`, decodes it as JSON, and calls `t.Skip()` when decoding fails. The skill itself once recommended this. Measurement then showed that such a harness skips 98–99% of its inputs, because almost every change the fuzzer makes to the bytes breaks the JSON. Nearly the whole fuzz budget is spent on inputs that never reach the target.

The skill therefore passes the struct's fields as separate fuzz arguments and builds the struct inside the harness. Nothing is decoded, so no input is lost to a decode error. A field that Go cannot fuzz directly is composed from arguments that it can: a slice from one argument cut into elements, an optional pointer from a `bool` plus a value, a nested struct from its own fields.

Two other remedies were measured and rejected:

- more valid seeds: with ten instead of three, the harness still skipped about 98% of its inputs,
- `go-fuzz-headers`: it also skipped about 98% on a nested struct, because it reads a random length before each string, and that length almost never fits the data that is left.

If the input really arrives as JSON, the decoder itself is the target, and a decode error is then an expected result rather than a skip.

Go does not report skips: the status line of a fuzz run counts executions only. The skill therefore provides a small counter to add to the harness, and it sets a limit. The measured skip rate must stay below 50%, and if it was not measured, the report has to say `Not measured`. Above that limit, the input has to be restructured before fuzzing continues.

### 4.14 Fuzz Inputs Live in Two Places, and CI Treats Them Differently

Go writes fuzz inputs to two different locations. The skill calls mixing them up the most common error in fuzz workflows:

| Kind of input | Location | What happens to it |
|---------------|----------|--------------------|
| Input that made the target fail | `<pkg>/testdata/fuzz/FuzzXxx/`, written only on failure | It is committed and becomes a regression test |
| Input that only increased coverage | `$GOCACHE/fuzz/` | It is never committed; CI caches it |

A seed file that somebody writes by hand also goes into `testdata/fuzz` and is committed, because Go replays every file there.

The CI strategy has two lanes that follow from this:

- the PR lane replays the committed corpus and does not restore the cache, so the result depends only on what is in git; a replay failure fails the PR. A short fuzz run is optional and is meant only for `Low` cost targets; by default, a crash that it finds does not block the merge,
- the scheduled lane does the long fuzz runs and carries `$GOCACHE/fuzz` from one run to the next, so each run starts from the inputs found before.

A new failing input exists only in the CI workspace, which is deleted after the run. Both lanes therefore upload it as an artifact. The PR lane also prints a warning, because a step that does not block the merge would otherwise leave the check green although a real crash was found. The input becomes a permanent regression test only when somebody commits it.

In both lanes, every fuzz step also checks that something was fuzzed, and fails if not. Otherwise, renaming a target would leave a step that is always green and never fuzzes. That is a mistake in the workflow and not a search result, so it does block the merge.

### 4.15 The Execution Integrity Gate Separates Findings from Environment Failures

Three rules decide what the skill may report about a run:

- a command that was not executed is never reported as run. The report says `Not run in this environment`, gives the reason, and lists the exact commands,
- a run that passed counts as executed only if Go's last status line shows more executions than the number of inputs the run started with. The skill quotes that line in the report,
- a failed run is a finding only when Go prints `Failing input written to …` or an assertion line. A bare `FAIL` comes from the environment.

The second rule exists because `go test -fuzz` also passes when it fuzzes nothing, for example when the target name is misspelled or the harness skips itself. An execution count above zero is not enough either, because the seeds and the cached inputs are replayed first and are counted too.

The third rule exists because a fuzz run can also fail for reasons that have nothing to do with the target. Fuzzing writes to `$GOCACHE/fuzz`, and when an agent sandbox makes that directory read-only, the run ends in `FAIL` although no bug was found. The skill names this error and its remedy, a writable cache, so that it is not mistaken for a crash.

The skill is just as careful about the commands it may run without asking. `gh issue` is deliberately not on that list: posting a crash reproducer to an issue tracker sends out data that nobody has reviewed for publication, so it needs the user's approval. `go clean` is allowed only in the form `go clean -fuzzcache`, because a wildcard would also allow deleting the module cache.

### 4.16 The Templates and the Grader Are Checked by Running Them

The skill ships one harness template for each of its four fuzz modes: parser robustness, round-trip, differential, and multi-parameter. Templates are the part that gets copied most, so the regression suite runs them instead of only reading them. It extracts every template from the documents, compiles it, replays its seeds, fuzzes it for a few seconds against a correct implementation, and measures its skip rate. It also runs the CI and Makefile recipes as printed, and requires them to fail when the target was renamed. Compiling alone was not enough: the round-trip template once compiled and still failed on correct code.

The suite also contains a grader for complete answers, and tests that grader on hand-written good and bad answers. The grader extracts the harness from an answer and checks it in both directions. The harness must really fuzz and stay clean on the correct implementation, and it must fail on a version with a known defect when it is given an input that triggers the defect. One direction is not enough, because a harness that fails on everything also appears to find the defect. One of the cases is a trivial function for which the correct answer contains no harness at all. Without it, always writing a harness would score as well as running the gate.

Everything that executes a harness needs a Go toolchain and is skipped without one. The repository's own CI runs without Go, so a green CI run says nothing about these checks.

A separate script, `scripts/mutation_sweep.py`, checks the tests themselves. It changes one rule at a time, for example a scoring threshold, and requires the intended test to fail. An earlier sweep had shown that the suite of that time missed nine of sixteen such changes, but it ran from a scratch directory and could not be repeated. This script makes the check repeatable.

## 5. Problems This Design Solves

Combining the current `SKILL.md`, references, and evaluation report, the skill addresses the following engineering problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| Unsuitable targets still get fuzzed | Applicability Gate + Hard Stop | Rejects and stops the workflow explicitly |
| Fuzz effort is aimed at the wrong targets | Target Priority Gate | Pushes budget toward high-yield targets first |
| A declared oracle is never checked | Oracle / invariant requirement + scorecard | Requires the harness to assert what it declared |
| A round-trip harness fails on correct code | Domain guard + short fuzz run before the harness is trusted | Separates harness errors from real bugs |
| Long fuzz runs risk OOM | Size guard + harness guards | Bounds expensive or pathological inputs |
| Seeds never reach the code that contains the bug | Seed mining strategy | Uses real inputs to improve exploration |
| Most inputs are skipped before they reach the target | Struct fields as fuzz arguments + measured skip rate | Spends the fuzz budget on the target |
| Local and CI budgets are uncontrolled | Risk and Cost Gate | Makes fuzz-time allocation explicit |
| Crash fixes do not persist | Crash Handling + corpus policy | Preserves replayable regression inputs |
| A run that fuzzed nothing is reported as clean | Execution Integrity Gate + a check in every CI fuzz step | Counts a pass only when Go's status line shows generated inputs |
| An environment failure is reported as a bug | Execution Integrity Gate | Counts a failure as a finding only with a failing input or an assertion line |
| Reports are not auditable | Output Contract + structured self-check practice | Makes verdict, rationale, and action explicit; when implementation proceeds, it also makes execution details and quality checks easier to surface consistently |
| It is unclear when to choose another test method | Fuzz vs property-based boundary + alternative strategies | Helps users pick the right test approach |

## 6. Key Highlights

### 6.1 "Decide Whether It Should Be Fuzzed First" Is the Core of the Skill

This is the largest source of differentiation. The most important gain in the evaluation is not more elaborate fuzz code. It is knowing when to stop.

### 6.2 Its Rejection of Unsuitable Targets Is Deliberately Strong

When an unsuitable target is the only one requested, a model without the skill may still produce code for it, as `Eval 2` shows. `fuzzing-test` protects engineering decision quality before protecting output volume.

### 6.3 It Systematizes Size Guards, Cost Class, and Quick Commands

Each of these rules is simple on its own, but together they greatly improve the long-term operability of fuzzing within teams and CI.

### 6.4 It Takes Real Seeds and Real Structure Seriously

The skill does not treat `f.Add(...)` as decoration. It treats seed quality as a core determinant of exploration quality. It also keeps the structure of the input: a struct is built from its own fields, not decoded from random bytes.

### 6.5 Its Crash Handling Has a Full Closure Loop

From preserving corpus to replaying regressions and documenting prevention guards, it ensures that fuzz findings do not remain one-off discoveries. For round-trip and differential failures, it also requires the contract to decide which side is wrong.

### 6.6 The Current Version Goes Further Than the Evaluation Snapshot

The March 2026 evaluation ran three scenarios on an earlier version of the skill, each once with the skill and once without it. With the skill, 35 of 35 assertions passed; without it, 16 of 35. The evaluation most strongly validates the skill's value in Applicability Gate discipline, rejection ability, size guards, and structured output. In the two scenarios with suitable targets, the model already wrote good seeds and oracles by itself, so the gain lies mainly in process discipline.

Two groups of rules have no such comparison behind them:

- crash handling, CI integration, the Go Version Gate, `-race`, and worker parallelism, because no scenario exercised them,
- the domain guard, the contract-based verdict, struct fields as fuzz arguments, skip-rate measurement, and the proof that a run really fuzzed, because they were added later. They rest on the skill's own measurements and regression tests.

The grader described in 4.16 has so far been run only on hand-written good and bad answers. No answer from a live model has been graded with it yet.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Parser / decoder / protocol handler | Yes | These are the highest-yield fuzzing targets |
| Round-trip codec | Yes | Strong invariants make fuzzing valuable |
| Rewrite of an existing implementation | Yes, at lower priority | The old implementation serves as the oracle |
| Validator / sanitizer | Yes | No-panic plus domain constraints are clear |
| Function that takes a struct | Yes | Its fields can be fuzz arguments, so nothing has to be decoded |
| Package-level screening across multiple candidates | Yes | Target prioritization and rejection are highly valuable |
| Network / DB / heavily external paths | Usually no | Prefer fuzzing the pure logic layer or using integration tests |
| Trivial wrappers | No | Unit tests are more appropriate |
| Functions without a clear oracle | No | Even many iterations will not reliably find logic bugs |
| Inputs that need complex generators with domain constraints | Not always for native fuzzing | Property-based testing may be the better fit |
| Toolchain older than Go 1.18 | No | `testing.F` does not exist there; property-based testing is the first alternative |

## 8. Conclusion

The real strength of `fuzzing-test` is not that it can write a `FuzzXxx` template. It is that it systematizes the engineering judgments most often ignored in fuzz testing: run the Applicability Gate first, use priority and cost class to decide what to fuzz and how deeply, and then use size guards, real seeds, strong oracles, checks on the harness itself, and crash-closure rules to make the resulting harnesses both bug-finding and maintainable.

From a design perspective, the skill embodies a clear principle: **high-quality fuzzing depends less on "running more" than on choosing the right target, defining the right oracle, making sure that inputs reach the target, controlling cost, and turning discoveries into replayable assets.** That is why it is especially well suited to parsers, codecs, validators, and multi-target screening work.

## 9. Document Maintenance

This document should be updated when:

- the gates (Applicability, Target Priority, Risk and Cost, Execution Integrity, Go Version), the templates, the Output Contract, the Quality Scorecard, or the Guardrails in `skills/fuzzing-test/SKILL.md` change,
- key rules in `skills/fuzzing-test/references/applicability-checklist.md`, `target-priority.md`, `crash-handling.md`, `ci-strategy.md`, `advanced-tuning.md`, or `anti-examples.md` change,
- the skill's recommendations around Go version, `-race`, parallelism, struct input, skip rate, or corpus policy change materially,
- key supporting conclusions in `evaluate/fuzzing-test-skill-eval-report.md` change,
- the gap between the evaluation snapshot and the current implementation grows further.

Review quarterly; review immediately if the gates, guardrails, or crash/CI strategy of `fuzzing-test` changes substantially.

## 10. Further Reading

- `skills/fuzzing-test/SKILL.md`
- `skills/fuzzing-test/references/applicability-checklist.md`
- `skills/fuzzing-test/references/target-priority.md`
- `skills/fuzzing-test/references/crash-handling.md`
- `skills/fuzzing-test/references/ci-strategy.md`
- `skills/fuzzing-test/references/advanced-tuning.md`
- `skills/fuzzing-test/references/anti-examples.md`
- `skills/fuzzing-test/scripts/tests/COVERAGE.md`
- `evaluate/fuzzing-test-skill-eval-report.md`
