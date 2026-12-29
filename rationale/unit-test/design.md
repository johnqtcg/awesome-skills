---
title: unit-test skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# unit-test Skill Design Rationale

`unit-test` is a defect-first unit-testing framework for Go repositories. Its core idea is: **the goal of high-quality unit tests is to first classify target risk, then design high-signal cases around explicit defect hypotheses, and finally explain why the suite deserves to exist through Killer Cases, boundary checklists, tiered scorecards, and real `-race` / coverage evidence.** That is why the skill turns the Go Version Gate, Execution Modes, Defect-First Workflow, High-Signal Test Budget, Boundary Checklist, Auto Scorecard, Property-Based Testing, and Reporting Integrity into one fixed workflow. It also keeps assumptions apart from results: what nobody ran is reported as unverified, not as a result.

## 1. Definition

`unit-test` is used for:

- adding, strengthening, and fixing unit tests for Go code,
- prioritizing real defects in boundaries, mappings, concurrency, and context propagation,
- organizing tests into maintainable table-driven + `t.Run` structures,
- selecting `Light / Standard / Strict` mode based on target risk,
- and delivering tests together with race, coverage, scorecard, and residual-risk evidence.

Its output is not just test code. It also includes:

- execution mode and rationale,
- targets tested and case counts,
- Go version and version-dependent adaptations,
- boundary checklist,
- coverage / race results,
- scorecard and final PASS / FAIL, or PENDING in place of PASS when the commands could not run.

`Failure Hypothesis List`, detailed Killer Case reporting, and the JSON summary mainly belong to `Standard / Strict` mode outputs; `Light` mode intentionally reduces output to a lighter boundary check and scorecard package.

From a design perspective, it is closer to a unit-test governance framework than to a prompt that merely adds a few `_test.go` files.

## 2. Background and Problems

The skill is not solving "models do not know how to write Go tests." It is solving the fact that default unit-test generation often drifts into low-signal patterns:

- many tests exist, but the assertions are weak,
- coverage looks strong, but the suite still misses real bugs,
- lots of cases are present, but there is no visible testing methodology.

The problems this framework is meant to prevent fall into ten categories:

| Problem | Typical consequence |
|---------|---------------------|
| Coverage is chased without defect thinking | many paths appear tested, but important bugs still escape |
| Coverage is judged on the whole package | untested code outside the task fails good tests, or existing coverage hides tests that were never added |
| Target risk is not classified | simple functions get over-engineered while risky concurrent code gets only shallow happy paths |
| No Killer Case exists | maintainers cannot tell which assertions are the real regression barriers |
| Boundary coverage is not systematic | `nil`, empty, singleton, last-element, and context-cancel cases are easily missed |
| Assertions are mutation-weak | tests only check `err == nil` or `not nil`, so field-level regressions still pass |
| Test organization is scattered | one target accumulates many separate `TestXxx` functions with poor reuse and high edit cost |
| Concurrency and time-dependent tests are nondeterministic | `time.Sleep`, real timeouts, and leaked shared state make tests flaky, and without `-race` data races go unnoticed |
| Checks that nobody ran are reported as results | a defect hypothesis reads like a proven fact, and a skipped case counts as coverage |
| Output is not auditable | the team cannot see why a mode was chosen, why the suite is considered sufficient, or what remains untested |

The design logic of `unit-test` is to answer "how risky is this code, what is most likely to fail, which assertions form the regression barrier, what coverage gate is reasonable, and what level of test process should apply?" before deciding how many tests to write or how to organize them.

## 3. Comparison with Common Alternatives

It helps to compare it with a few common alternatives:

| Dimension | `unit-test` skill | Asking a model to "write unit tests" | Treating unit tests as a coverage-filling task |
|-----------|-------------------|--------------------------------------|-----------------------------------------------|
| Defect-hypothesis-driven design | Strong | Weak | Weak |
| Mode selection (`Light / Standard / Strict`) | Strong | Weak | Weak |
| Killer Case discipline | Strong | Weak | Weak |
| Boundary-checklist system | Strong | Medium | Weak |
| Concurrency / `-race` awareness | Strong | Medium | Weak |
| Test-organization consistency | Strong | Medium | Weak |
| Quality scoring and auditability | Strong | Weak | Weak |
| Coverage philosophy | high-signal first, anti-bloat | often ad hoc | often metric-driven |

Its value is not that there are "more tests." Its value is that unit tests become an explainable, auditable, and maintainable defect-defense system instead of a pile of disconnected cases.

## 4. Core Design Rationale

### 4.1 Mode Selection Comes Before Case Design

In workflow step 0, `unit-test` requires choosing `Light / Standard / Strict`. That matters because it explicitly rejects a common mistake: applying one heavy test process to every target.

It routes based on risk factors such as:

- presence of concurrency,
- dependency complexity,
- branch complexity,
- security sensitivity,
- context / deadline logic,
- collection transforms or property-based triggers.

The number of targets is only a signal: it neither forces `Strict` nor rules out `Light`. Ten trivial functions can stay in `Light`; what counts is how much in the code could break without anyone noticing.

This design matters because:

- simple pure functions can stay in `Light` and avoid unnecessary overhead,
- ordinary business logic defaults to `Standard`,
- concurrent, security-sensitive, or higher-risk targets are promoted to `Strict`.

The base is the same in all three modes: mutation-resistant assertions, `-race`, the coverage gate, Reporting Integrity, and table-driven tests for any target with two or more cases. The mode decides how much method comes on top of it.

What this solves is mismatch between test-process weight and code risk. Without it, trivial logic can get wrapped in oversized methodology while dangerous code receives only a handful of shallow cases. The `mode` setting in the optional repository config (`.unit-test.yaml`) does not switch this judgment off: it is only a floor, and a higher detected mode still wins.

Process weight also follows the task. Fixing a failing test, adding tests to a target that already has some, and recovering coverage use shorter flows, which the skill calls Incremental Mode. A reduced scorecard then replaces the full one, and every item on it has to pass. A target without any test takes the full workflow, because the steps that the short flows leave out have never been done for it. A task that only fixes a test is scored on its assertions alone: it adds no tests, and the items about new cases and coverage would fail the fix on code it never touched. The flow is shorter, but the demands on assertions stay the same: weakening one just to make a test pass is not allowed.

### 4.2 The Defect-First Workflow Is Central

The most important design choice in `unit-test` is not table-driven structure and not coverage. It is the Defect-First Workflow. In `Standard / Strict` modes, the skill requires a Failure Hypothesis List before writing tests, covering at least:

- loop / index risks,
- collection-transform risks,
- branching risks,
- concurrency risks,
- context / time risks.

This is critical because the highest-value part of unit testing is not "which parameter combinations exist," but "how is this code most likely to fail." For lower-risk targets, `Light` mode intentionally skips this heavier methodology layer so that simple unit tests do not turn into oversized process.

In the March 2026 evaluation, with-skill and without-skill were almost identical in core functional-path coverage, and 12 of the 13 evaluation assertions that without-skill missed were about method: Failure Hypothesis Lists, Killer Cases, Boundary Checklists, and table-driven organization, three each. The other one was goroutine leak detection in the worker-pool scenario. In other words, the skill's main increment is not "testing more." It is "explaining much more systematically why these tests exist." That evaluation did not measure how many defects the tests catch, and in a later comparison, on 2026-09-19, the two sides tied on catching seeded bugs.

### 4.3 Killer Cases Are a Hard Constraint

In `Standard + Strict` modes, the skill requires at least one Killer Case per test target, and each Killer Case must contain four parts:

1. defect hypothesis,
2. fault injection or boundary setup,
3. critical assertion,
4. kill verification: `Kill: Verified` or `Kill: Unverified` (§4.13).

This is one of the skill's most distinctive design choices. The difference between a normal edge case and a Killer Case is that a Killer Case must point to a named defect: if nobody can name the defect it catches, it is not a Killer Case. The fourth part says whether that defect was really injected and the case seen to fail, or whether the link between them is still only a hypothesis.

This solves a very practical maintenance problem: test files are often simplified, refactored, or partially deleted over time. With the defect written down, later maintainers can see what a case protects against before they change it. In the March 2026 evaluation, without-skill covered the same core paths but lacked this explanatory layer, leaving the regression-defense boundary less explicit. In the version evaluated then, the fourth part was a removal-risk statement about the critical assertion; §4.13 explains why it was replaced.

### 4.4 The Boundary Checklist Is Explicit vs. Implicit

`unit-test` turns boundary review into:

- a 5-item checklist for `Light`,
- a 12-item checklist for `Standard / Strict`.

The checklist covers:

- `nil`,
- empty,
- singleton,
- size / last-element boundary,
- min/max boundaries,
- invalid format,
- zero-value struct/default trap,
- dependency error,
- context cancellation,
- concurrent / race behavior,
- mapping completeness,
- killer-case mapping.

This is highly practical because missed boundaries are usually not caused by ignorance. They are missed because they do not naturally surface in a stable order during test writing. Once checklist discipline is explicit, test quality no longer depends on immediate memory alone; it has a reviewable baseline.

The evaluation also showed that without-skill did not necessarily omit boundary cases entirely, but it did omit the explicit checklist. That means the team could not quickly see which boundaries were systematically covered and which were only touched incidentally.

### 4.5 The Coverage Gate Is Scoped and Rationale-Based

The skill does not reduce coverage policy to a simplistic "always >= 80%." It explicitly distinguishes:

- logic-heavy packages: default `>= 80%`,
- infra / IO-heavy packages: possibly lower, typically 60–80%, but only with explicit rationale.

The gate applies to the code the task answers for. By default every test target (the function or method under test) has to reach it, and the package total is reported beside it without being gated. If the package total were the gate, untested code that nobody asked about would fail good tests, and a task could also pass on coverage it never added. The package total is the gate only when the task itself is package-wide: the user asks for package coverage, the task is a coverage recovery, or the config sets `coverage.scope: package`. In a PR, the gate applies to the functions the diff adds or changes. §4.17 describes when a target below the gate still meets it.

It also insists that:

- coverage must not be inflated with low-signal tests,
- even when coverage may be lower, boundary discipline still remains,
- when tests span several packages, the number is read from the merged `-coverpkg=./...` profile and not from the per-package console line, which prints 0.0% for a package without tests of its own even when another package's tests cover it fully,
- "has no `_test.go` file" is not a valid reason to exclude a package: covered code counts toward the gate, and uncovered code is reported as a gap.

This is mature design because it rejects two common extremes:

- treating coverage as the whole truth,
- abandoning coverage gates entirely because they are imperfect.

`unit-test` instead keeps coverage as one quality threshold while never letting it replace defect-first design.

### 4.6 Assertion Mutation Resistance Is Emphasized So Strongly

The skill repeatedly requires mutation-resistant assertions while adapting assertion style to project convention. It supports:

- `require` / `assert` in `testify`-based projects,
- `cmp.Diff` when `go-cmp` is the established convention,
- `t.Fatalf` / `t.Errorf` in stdlib-only projects,
- no existence-only checks like `err == nil` or `not nil`,
- business-field assertions rather than object existence.

This solves the core weakness of low-signal tests. A test that only proves "an object came back" may still pass when fields are swapped, defaults are wrong, or the last mapped item is missing. What the skill truly enforces is not one assertion library, but sufficient assertion strength to express business correctness.

The first rule in `bug-finding-techniques.md` is Mutation-Resistant Assertions. Two of the skill's own tests show the difference, one for each kind: when the implementation drops the last element, an assertion that only checks for a non-empty result still passes, while the Killer Case fails. The skill cares about which exact field must fail when behavior regresses, not just whether execution reached the path.

### 4.7 Test Structure Rules Are So Concrete

The skill requires:

- top-level naming adapted to target type,
- `t.Run` groups that map 1-to-1 to test targets,
- table-driven cases once a target has two or more meaningful scenarios,
- defect-oriented readable case names,
- preferring `t.Parallel()` when safe, but only when truly isolated.

This is not just style. It is about maintenance cost. In the evaluation, without-skill often produced many separate `TestXxx` functions. Functionally that was sometimes fine, but it makes incremental additions more expensive and repeats setup more often. With-skill consistently used table-driven + `t.Run`, making future case additions cheaper. A target with a single real scenario may still use a flat test, because a one-row table would only satisfy the form.

The number of cases is not padded either. Each mode has a typical budget (3-6, 5-12, or 8-15+ cases per target), and it is a soft ceiling, not a minimum. How many cases a target gets depends on its distinct logic paths; near-duplicate inputs and existence-only assertions must not be added to reach a number.

### 4.8 Concurrency Testing Is Designed Around Determinism

`unit-test` explicitly requires:

- running `go test -race`,
- avoiding `time.Sleep` for synchronization,
- using channel barriers, WaitGroups, and channel sequencing for deterministic control,
- controlling the clock in tests of timeouts, retries, and tickers instead of waiting in real time,
- running with `go test -shuffle=on` to find tests that depend on execution order,
- avoiding unsafe `t.Parallel()` combinations, such as `t.Setenv` in a parallel test, which panics on every Go version.

This is important because the biggest risk in concurrent unit tests is not that they "will not run." It is that they fail only sometimes, or pass locally and fail in CI. The patterns in `references/concurrency-testing.md` effectively turn concurrency testing from "guessing scheduling with time" into "controlling scheduling with synchronization primitives."

Time is treated in the same way. A test that waits for a real 5-second deadline makes the suite slow, and a shortened deadline turns into a flaky test on a loaded CI runner. The skill therefore controls the clock: `testing/synctest` on Go 1.25+, and an injected wait on older versions. The Go Version Gate decides which one applies by reading `go.mod` before any test is written.

`-race` is a default requirement in all three modes, for every package under test. Only `race.required: false` in the repository config turns it off, and the report then has to say so.

### 4.9 Property-Based Testing Is Supported but Not Allowed to Replace Table-Driven Tests

The skill takes a restrained approach to property-based testing:

- not applicable in `Light`; a target that shows such a pattern moves up to `Standard`,
- optional recommendation in `Standard`,
- required recommendation or implementation in `Strict` when the pattern fits.

It only recommends this path for patterns such as roundtrip, idempotency, preservation, commutativity, parse validity, and monotonicity, and it explicitly says:

- property-based tests verify invariants,
- table-driven tests verify exact boundaries and concrete outputs,
- Killer Cases are still not replaced by property-based tests.

This is mature design because it avoids another testing distortion: seeing one invariant and trying to replace hand-written boundary tests with randomized checks. The skill's position is clear: property-based testing adds breadth; it does not replace defect-driven or boundary-driven tests.

### 4.10 Generated Code Exclusion Is Necessary

`unit-test` explicitly excludes:

- `*.pb.go`,
- `*_gen.go`,
- `wire_gen.go`,
- `mock_*.go`,
- `*_mock.go`,
- files marked with `Code generated ... DO NOT EDIT`.

This is necessary because generated code is usually better validated by its generator's own guarantees or by testing the higher-level behavior around it. Without this exclusion, a model can easily spend effort where coverage is easy to raise but long-term value is low. The important point is not that generated code should never be tested, but that the skill treats it as outside the default high-value scope. If the user explicitly asks for such tests, the skill writes them and notes that these files are typically validated by the generator's own test suite.

The default scope of hand-written code is limited as well. Constructors and private helpers are tested only when the user asks for it or when they contain logic that can break, such as validation or defaulting.

### 4.11 Auto Scorecard and Reporting Integrity Exist Together

The skill's output is not allowed to stop at "tests added." It must report at least:

- mode,
- boundary checklist,
- coverage / race results,
- a scorecard: 13 items in `Standard / Strict`, 7 in `Light`, and fewer in Incremental Mode (§4.1),
- final PASS / FAIL, or PENDING in place of PASS when the commands could not run.

In `Standard / Strict` modes, it must additionally include:

- version adaptation,
- hypothesis / killer-case mapping,
- fuller methodology output,
- JSON summary.

The result does not depend on the total alone. The 13 items are split into three tiers, and a single failed Critical item (mutation-resistant assertions, Killer Cases, or the coverage gate) makes the whole result FAIL whatever the total is. The other two tiers, Standard and Hygiene, each need at least 4 of 5 items, and the total must be at least 11 of 13. A Critical item also cannot be marked N/A with just any rationale. The assertion item and the Killer Case item are never N/A. The coverage item may be N/A in three cases only: an entry point covered by a smoke test, generated code, or an environment where coverage cannot be measured and the exact commands are given. If any written reason were enough, the Critical items would pass by default. The 7-item `Light` scorecard applies the same rule to its two Critical items, assertions and coverage.

At the same time, Reporting Integrity says the model must not claim `-race` or coverage results unless they were actually run, and must provide exact commands when execution is not possible. The scorecard is still filled in then, but PASS becomes PENDING, because nothing was executed and PASS would be an unsupported claim. FAIL stays FAIL: when the code alone shows that a Critical item fails, for example a target without a Killer Case, no run would change that.

The value of this pairing is that unit tests become an auditable delivery artifact rather than only a code change. The team gets not only test files, but also answers to:

- why this mode was selected,
- which defects are covered, especially in `Standard / Strict` outputs,
- which killer cases are critical in `Standard / Strict`, and which of them were actually run against their defect,
- whether coverage / race requirements were really met,
- what residual risks remain.

The clearest advantage in the March 2026 evaluation also sits here: methodology output and audit traceability were the main differentiators.

### 4.12 Trigger Design Is Part of the Skill's Architecture

`unit-test` treats its Description as part of the design. The Description:

- names the requests it answers: unit tests (asked for in Chinese or English), adding or fixing Go tests, table-driven and subtest organization, and a minimum coverage gate,
- explicitly excludes benchmark / fuzz / integration / E2E / load / mock tasks,
- states that finding bugs comes before test volume.

The March 2026 evaluation measured trigger accuracy as a separate dimension, and the result was `20/20`. This was a simulation: subagents judged 20 queries in each of three rounds, and nothing was measured in real use. The result also does not apply to the Description in this repository. The text tested then was a longer one, which listed more trigger keywords and told the model to read the skill before writing, reviewing, or fixing any `_test.go` file. The current Description contains neither the extra keywords nor that instruction, and the report has no trigger measurement for it.

This belongs in the rationale because it shows that `unit-test` is not merely adding more rules. It is also solving "when should this skill activate, and when should it yield to another testing skill?"

### 4.13 Two Claims About a Killer Case, Two Experiments

A killer case makes two claims that read almost identically and are established by
different experiments:

| Claim | Experiment | Conclusion |
|-------|-----------|------------|
| **This case catches defect D** | inject D; re-run | test FAILS ⇒ holds |
| **Assertion A is what catches D** | inject D *and* delete only A; re-run | test PASSES ⇒ holds; test still FAILS ⇒ **refuted** |

The skill originally mandated the second claim — every killer case had to state "if this
assertion is removed, the known bug can escape detection" — while its workflow verified
neither. Two separate defects followed from that.

*The claim was unfalsifiable as written.* Nothing in a green test run distinguishes an
assertion that would catch the defect from one that would not, so the sentence was
mandatory to write and impossible to check. It was reliably satisfied by assertion.

*And the mandate was unsound.* Even run correctly, injecting the defect cannot establish
it. The good answer that ships with the skill's own tests (`good.md` under
`scripts/tests/llm_eval/`, called the exemplar below) proved this: with the dropped-tail mutation applied,
deleting its length assertion left the test **still failing**, caught by the last-element
identity assertion. The exemplar's mandated sentence was false about its own test —
and `test_removing_an_assertion_can_still_leave_the_mutation_caught` now pins that by
execution.

So the two claims are separated. The kill check is mandatory and reported as
`Kill: Verified` (defect injected, failure observed and quoted) or `Kill: Unverified`
(+ reason). An assertion-necessity claim is optional and permitted only after its own
removal check — and the reference warns that the negative result is the common one,
because a good case asserts cardinality *and* identity and most single defects trip both.

The underlying insight is that **necessity is a property of an (assertion, defect) pair,
not of an assertion**. The identity assertion is indispensable against a reordering
defect that preserves length; the length assertion is indispensable against a duplication
defect that preserves identities; neither is indispensable against a dropped tail. Keep
both — just do not claim either is load-bearing without the experiment that shows it.

Scorecard #11 scores the kill status, not the outcome: an honest `Unverified` still
PASSES, while an unlabelled kill claim FAILS. Punishing an environment that cannot run Go
would only teach the model to assert `Verified` falsely — the failure mode being closed,
not a stricter version of it.

The kill check never edits the file under test. It injects the defect with
`go test -overlay`, which swaps the file's contents at build time and leaves the source on
disk unchanged. An earlier recipe edited the real file and copied it back afterwards; had the
session ended in between, the defect would have stayed in the user's code, with nothing in
the tree to show it.

The reference lists four ways such a run can mislead. A test that fails on the mutated code
may also fail on the original, which means that the test itself is wrong; or the assertion
that fails may not be the one the case names. An overlay whose path is not the path `go` uses for
the file, for example because of a symlink, is ignored without a message: the test runs the
original code and passes. The kill check therefore has to be seen to FAIL before a removal
check made with the same overlay is believed. And when the mutated code does not compile,
the run fails although no test ran, so that is not a kill.

### 4.14 A Check on Form Cannot Certify a Claim About Content

The skill's regression tests include a grader, `scripts/tests/test_llm_skill_eval.py`. It reads a
model's response, runs the Go test in it, and decides whether the response passes. Only maintainers
run it; it does not run when someone uses the skill. Three separate defects in this grader were the
same mistake at different depths:

| The check looked at | It certified | Counterexample that passed |
|--------------------|--------------|----------------------------|
| a ```json fence exists | "the summary is machine-readable" | a fence containing `NOT JSON` |
| the document parses and has the fields | "the summary is coherent" | `line_pct: 20`, `met: false`, `13/13 PASS` |
| the report is coherent | "the report describes this test suite" | "5 cases, H1+H2 covered" over a single 3-element input |

Each fix moved the boundary one step from form toward content, and each gap was found by
an experiment rather than by re-reading the rules — which is itself the argument for the
skill's Reporting Integrity clause.

Two design rules came out of it. **Validate types before consistency, and never guard a
consistency rule with a type test** — an `isinstance` guard turns a wrong type into a
skipped check, so `"critical_pass": "three"` graded clean. **Link the pillars that a
verdict depends on**: the coverage gate is Critical scorecard item 13, so a measured
coverage miss must appear as a failed Critical item and an overall FAIL. Without that
link every field can be locally consistent while the verdict is impossible.

The content-level check that closed the third row is deliberately narrow: run the emitted
test with `go test -v` and compare the claimed case count against the cases the toolchain
executed. That is not semantic analysis — it compares two things that already had to
agree, which is usually where an over-claiming report breaks first.

The same mistake later turned up in the tests of SKILL.md itself. An external evaluation
made eight changes to the file, and the suite stayed green through six of them, because the
tests only asked whether a string such as `>= 80%` occurred somewhere, or whether a table
row existed at all. Tests added since then check the values that decide a result (the
coverage gate, the mode requirements, the pass rule of the `Light` scorecard) in the section
or table cell that states them. Many older tests still only check that a phrase occurs
somewhere in the file.

### 4.15 Discovered, Ran, Verified — Three Different Things

A test case can be in three states that a naive check collapses into one:

| State | Evidence | What it supports |
|-------|----------|------------------|
| **Discovered** | the case exists and is named | nothing |
| **Ran** | `go test -v` printed a line for it | nothing on its own — `--- SKIP` prints a line |
| **Verified** | it reached `PASS` or `FAIL` | its assertions executed |

The skill's own harness collapsed *ran* into *verified*: it collected `PASS`, `FAIL` and
`SKIP` alike, so changing two subtests to `t.Skip()` — names unchanged, count unchanged —
left the grader reporting their hypothesis covered. Nothing had asserted anything.

The same confusion is available to the skill's user, which is why the rule now lives in
Reporting Integrity rather than only in the grader: a boundary item marked `Covered` by a
skipped case is the identical error, and a `Kill: Verified` label on a skipped killer case
is worse — it asserts an executed result for a case that did not run.

The general form: **a status is data, and dropping it converts a negative result into a
positive one.** Any check that reduces a per-item result set to a set of names has done
this, whether the items are test cases, migrated rows, or linted files.

### 4.16 A Hypothesis Is Only Checkable If You Can Name the Mutation

The Failure Hypothesis List asks what could go wrong. The sixth review round (2026-09-10) showed that this is not
enough on its own: a hypothesis can be stated in prose, mapped to a case, matched by
name — and still describe a behaviour that nothing asserts.

The exemplar's H2 promised "a nil/empty slice yields an empty but **non-nil** result".
Its case supplied the input and asserted length and elements. `len(nil) == 0`, so
changing the implementation to `var out []string` — which returns `null` where the
contract promises `[]` — satisfied every assertion. The hypothesis had an input scenario
and no verification.

The fix is a rule with teeth: **for each hypothesis, name the change to the
implementation that would violate it.**

- If you cannot name one, the hypothesis is not checkable as written. Rewrite it until
  you can — that rewriting is where a vague hypothesis becomes a testable one.
- The case must carry an assertion that the named change would break. Supplying the
  input is not verification.

In the harness this became structural: every hypothesis owns a mutation, and the emitted
test must kill each. Before that, the fixture kept three parallel lists — the wording, the
required case, the mutation — and H2 appeared in two of them. Two lists that must agree
drift; three is worse. Collapsing them into one entry per hypothesis makes the omission
that hid H2's gap impossible to express.

A second lesson is about where the answer comes from. Whether non-nil is part of the
contract is a question about the contract, not the implementation:
`make([]T, 0, n)` happening to return non-nil today is not a promise. If the contract
says it, assert it; if it does not, narrow the hypothesis. An exemplar that asserts more
than the contract promises invents a requirement for the code it tests — which is the
mirror image of the defect being fixed.

That mirror image needed its own guard, and a mutation run proved it: deleting the
non-nil sentence from the source's doc comment left everything passing. So each
hypothesis now carries two links pointing in opposite directions — a **mutation** (kill
it, and the hypothesis is verified) and **contract evidence** in the source (match it,
and the hypothesis is legitimate). A hypothesis with only the first can be a fabricated
requirement; one with only the second is an unverified promise. Both are needed, and
neither substitutes for the other.

### 4.17 A Gate Needs an Honest Exit; an Eval Needs the Installed Skill

The ninth review round (2026-12-04) moved the coverage gate from the package total to each test target. That is the
right scope, and it made one case much more likely: a small function whose only miss is
a branch no input can reach. `Encode` returning the error from `json.Marshal` of a struct
of strings and ints measured 75% with every reachable path tested. Item 13 is Critical
and allowed N/A only for entry points, generated code, or unmeasurable coverage, while
the skill forbids padding tests for coverage. The only "passing" moves left were a
contrived test or a changed SUT. The exit added on 2026-12-14 is narrow and accounted:
a target below its gate still meets it only when **every** missed block is listed as
`file.go:line — reason`, in the report and in `coverage.unreachable`. The grader rejects
`met: true` below the gate when that list is empty or an entry lacks a location or a
reason. It also reads the coverage profile of the emitted test and rejects a list that
leaves out a block of the gated code that the test never ran, because otherwise one honest
entry would excuse every other untested branch. "Hard to reach" is explicitly not
"unreachable": a dependency error a fake can return, a context you can cancel, an input you
can build must be tested.

The 2026-12-14 review also found that the command SKILL.md gave for "what does this target
still miss" was wrong on the profile SKILL.md itself recommends. A `-coverpkg` profile
holds several records for the same block: one from each test binary, plus a set with count 0
for the code of a package that has no tests of its own, even when a sibling package covers
that code fully. Reading single records therefore listed every block of a 100%-covered
function as never executed. The command now sums each block's hits
first, and a behavioral test runs it on a merged profile.

Two findings came only from running the installed skill. `allowed-tools` granted `Write`
but not `Edit`, so the tool that replaces a whole file was pre-approved and the one that
changes the named lines was not; under `--permission-mode dontAsk` the Edit that would add
cases to an existing test file was denied and the run changed nothing. And the live eval
could never have shown this: it pasted SKILL.md into the prompt and listed the outputs
it wanted, which measures a different artifact (no `allowed-tools`, no references, the
answer's shape given away). It now installs the skill in a scratch module, sends a
one-line `/unit-test` request, and grades the `_test.go` file the model wrote together
with its response; a model-free test proves that wiring before any paid run.

The first run of the new harness found the next gap at once. With `go` denied, the model
wrote its tests, reported `Kill: Unverified`, printed the commands — and then "Scorecard:
not scored" and no JSON. The rules already allowed an honest scorecard there
(`Kill: Unverified` passes item 11, an unrun `-race` is item 12 N/A, unmeasured coverage is
item 13 N/A (c)), but SKILL.md never said they still apply, and the JSON could not carry it:
`line_pct` had to be a number and `met` a boolean, and `0`/`false` reads as a measured
Critical FAIL. The schema now has `coverage.measured`, with `line_pct` and `met` set to
`null` when it is `false`, and Reporting Integrity says the scorecard and JSON stay
mandatory when nothing could run. A result that would be PASS is then `PENDING`, with
`summary.pass` set to `null`.

These live runs (2026-12-14, Claude Code v2.1.331, Sonnet, `--permission-mode dontAsk`) are a
small sample: each combination was run once. In every run the tests
the model wrote compiled, passed on the correct code, and caught every injected mutation;
all the failures were in the report. The last run still left out the item-by-item scorecard
when nothing could run, and the path in which the model may run `go` has not been measured.

### 4.18 No Shell Command Is Approved in Advance

`allowed-tools` lists only `Read`, `Write`, `Edit`, `Grep`, and `Glob`. No shell command is
approved in advance, not even `go test`, although the skill depends on running it. The
reason is that such an approval is matched by command prefix, and a prefix rule cannot
exclude flags:

| Command | What a flag makes it do |
|---------|-------------------------|
| `go test -exec <prog>` | runs any program, and still prints `ok` when that program exits 0 |
| `go vet -vettool=<prog>` | runs any program |
| `git diff --output=<file>` | writes any file |
| `sort -o <file>` | writes any file |

All four were reproduced. Each such command therefore asks for approval once, and that
prompt is where a person reviews it.

The cost is that these checks cannot run when nobody can answer the prompt. Under
`--permission-mode dontAsk`, for example, no `go` command is approved, so Killer Cases can
only be reported as `Kill: Unverified` and the final result is at best PENDING. The skill then has to
print the exact commands, so that the user can run them.

## 5. Problems This Design Solves

Combining the current `SKILL.md`, key references, and the evaluation report, the skill solves the following problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| Unit tests chase coverage only | Defect-First Workflow | Tests are shaped more like bug-finding than path-counting |
| Code outside the task decides the coverage verdict | Gate per test target (§4.5) | Good tests do not fail because of code nobody asked about |
| High-risk and low-risk code use the same process | Execution Modes | Test-process weight matches code risk |
| Critical assertions get deleted during refactors | Killer Case tied to a named defect | Maintainers can see which defect a case protects against |
| Boundary cases are missed | Boundary Checklist | Coverage becomes more systematic |
| Assertions are low-signal | Mutation-Resistant Assertions | Field, mapping, and state regressions are easier to catch |
| Concurrency and time-dependent tests are flaky | `-race` + deterministic concurrency patterns + controlled clock | Tests become more reliable |
| Test organization is scattered | table-driven + `t.Run` + target adaptation | Maintenance cost goes down |
| Test completeness is not auditable | Scorecard + Reporting Integrity | Teams can judge deliverability more clearly |
| A killer case's central claim is asserted, never checked | Mandatory `Kill:` status (§4.13) | The kill is either executed and quoted, or explicitly a hypothesis |
| "Kills the mutation" is read as "this assertion is indispensable" | Two claims, two experiments (§4.13) | The stronger claim is optional and requires its own removal check |
| A kill check can leave the defect in the user's code | `go test -overlay` (§4.13) | The file under test is never edited |
| A format check is trusted as a content check | Types before consistency; linked pillars; report-vs-run comparison (§4.14) | The grader in the skill's own tests rejects a coherent-looking report that contradicts its own code |
| A skipped case is read as coverage | Discovered / ran / verified kept distinct (§4.15) | `--- SKIP` no longer marks an item `Covered` or a killer case `Kill: Verified` |
| A hypothesis states a behaviour nothing asserts | Name the mutation per hypothesis (§4.16) | An unmutatable hypothesis is rewritten, not shipped |
| A coverage number is read without its measurement scope | Merged-profile rule + reason-based exclusions (§4.5) | Covered code is not left out of the gate, and a real gap is reported instead of excluded |
| A target cannot reach the gate because a block is unreachable | Unreachable blocks listed with a reason (§4.17) | No contrived test and no change to production code just to pass |
| A command approved by prefix can do more than intended | No shell command approved in advance (§4.18) | Such commands ask first, and a person reviews them |

## 6. Key Highlights

### 6.1 It Turns Unit Testing from a Coverage Exercise into a Defect-Discovery Process

This is the central idea of the skill. In the March 2026 evaluation, only the with-skill runs produced a formal list of defect hypotheses; §6.6 says what that evaluation did not show.

### 6.2 `Light / Standard / Strict` Makes Test Intensity Match Risk

Not every code path deserves the same process overhead, and this skill makes that judgment explicit.

### 6.3 Killer Cases Are a Highly Distinctive Design Feature

For every `Standard / Strict` target, at least one case must name the defect it catches, and the report must say whether that defect was injected and the case seen to fail.

### 6.4 Boundary Checklists and Scorecards Make Test Quality Auditable

The team no longer has to rely on intuition about whether the suite is "probably enough."

### 6.5 It Is Especially Strong on Concurrent and Time-Sensitive Go Code

Channel barriers, error fan-in, panic recovery, a controlled clock, `-race`, and `t.Parallel()` safety rules show specialized design around Go's high-risk testing areas.

### 6.6 Its Real Increment Is Methodology and Auditability, Not Raw Path Count

The March 2026 evaluation compared the two sides on three concurrency and time-sensitive targets, with one run each. Both sides covered the same core functional paths. The difference was in the evaluation assertions: 34/34 passed with the skill and 21/34 without it. Of the 13 misses, 12 were about Failure Hypothesis Lists, Killer Cases, Boundary Checklists, and table-driven organization, and one was about goroutine leak detection. Only the with-skill runs produced a scorecard. That means the core value of `unit-test` is testing governance, not simply "generating more test cases."

This evidence has limits. The evaluation did not measure how many defects the tests catch, and in the comparison of 2026-09-19 the two sides tied on catching seeded bugs (the evaluation report records only this conclusion, because the report of that comparison was not kept in the repository). The numbers above were measured on 2026-03-11. They do not cover the `Light / Standard / Strict` modes (§4.1) or property-based testing (§4.9): the earliest version in git, from 2026-03-13, has neither, and both were added on 2026-03-23. The numbers were also not measured again after the later changes described in §4.5, §4.7, §4.8, §4.11, and §4.13 to §4.18.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Adding unit tests for Go logic code or boundary behavior | Very suitable | This is the core use case |
| Concurrent, context-sensitive, or mapping-heavy code with real bug risk | Very suitable | Defect-First + `-race` are highly targeted here |
| Restructuring existing `_test.go` files into table-driven subtests | Very suitable | Scorecard and Killer Case rules are practical |
| Fixing a failing test or filling a coverage gap | Suitable | Incremental Mode uses a shorter flow and a reduced scorecard |
| An environment where `go` cannot run | Limited | Tests can be written, but Killer Cases stay unverified and the result is at best PENDING |
| Reviewing test quality without changing the tests | Not the main use | The Description does not name it; `skills/go-test-review/` is written for this |
| Benchmarks | Not suitable | Should go to benchmarking / performance workflows |
| Fuzz tests | Not suitable | Should go to fuzzing workflows |
| Integration / E2E / load tests | Not suitable | All are outside unit-test scope |
| Mock generation | Not suitable | That is not test design itself |

## 8. Conclusion

The real strength of `unit-test` is not that it can write Go tests faster. It is that it systematizes the parts of unit testing that most often become formalistic: choose the right mode based on risk, list defect hypotheses first, design a Killer Case for each target, run it against its defect or report it as unverified, and then constrain the final suite with boundary discipline, mutation-resistant assertions, deterministic concurrency control, real coverage / race evidence, and a tiered scorecard.

From a design perspective, the skill expresses a clear principle: **the key to high-quality unit testing is not running more functions once, but being able to explain which bugs the suite is preventing, which of them it has actually been seen to catch, which boundaries have been systematically covered, which risks still remain, and whether those conclusions are backed by real `-race` and coverage evidence.** That is why it is especially well suited to Go logic testing, concurrency-sensitive code, and test-quality improvement work.

## 9. Document Maintenance

This document should be updated when:

- the Hard Rules, Go Version Gate, Tool Approval and Sandbox, Execution Modes, Defect-First Workflow, Incremental Mode, Coverage Gate, Auto Scorecard, Property-Based Testing, Reporting Integrity, or Output Expectations in `skills/unit-test/SKILL.md` change,
- key patterns or examples in `skills/unit-test/references/killer-case-patterns.md`, `bug-finding-techniques.md`, `boundary-scorecard.md`, `concurrency-testing.md`, `pr-diff-scoping.md`, or `property-based-testing.md` change,
- the eval of skill output in `skills/unit-test/scripts/tests/llm_eval/` changes,
- key supporting results in `evaluate/unit-test-skill-eval-report.md` or `evaluate/unit-test-skill-eval-report.zh-CN.md` change.

Review quarterly; review immediately if the mode-selection rules, Killer Case discipline, scorecard structure, or trigger description of `unit-test` change substantially.

## 10. Further Reading

- `skills/unit-test/SKILL.md`
- `skills/unit-test/references/killer-case-patterns.md`
- `skills/unit-test/references/bug-finding-techniques.md`
- `skills/unit-test/references/boundary-scorecard.md`
- `skills/unit-test/references/concurrency-testing.md`
- `skills/unit-test/references/pr-diff-scoping.md`
- `skills/unit-test/references/property-based-testing.md`
- `skills/unit-test/references/unit-test-config.example.yaml`
- `skills/unit-test/scripts/tests/COVERAGE.md`
- `skills/unit-test/scripts/tests/llm_eval/README.md`
- `evaluate/unit-test-skill-eval-report.md`
- `evaluate/unit-test-skill-eval-report.zh-CN.md`
