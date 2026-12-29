---
title: writing-plans skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# writing-plans Skill Design Rationale

`writing-plans` is a structured pre-implementation planning framework for multi-step work. Its core idea is: **the goal of a high-quality implementation plan is to first verify that the request is actually clear enough to plan, that the task truly deserves a formal plan, that the file paths in the plan are trustworthy, that the risks are classified, and that a developer with zero codebase context could execute the plan directly.** That is why the skill turns the Requirements Clarity Gate, Applicability Gate, Repo Discovery Gate, Scope & Risk Gate, Execution Modes, Output Contract, Scorecard, Reviewer Loop, and Plan Update Protocol into one fixed workflow. A linter makes the checks that can be made mechanically; requirement clarity, scope, and logic stay with the author and the reviewer.

## 1. Definition

`writing-plans` is used for:

- writing implementation plans for features, bugfixes, refactors, migrations, API changes, and docs-only tasks,
- completing requirements clarification, path verification, and risk classification before implementation starts,
- keeping plans at the interface-and-verification level rather than full implementation level,
- selecting between `SKIP / Lite / Standard / Deep` based on the size and risk of the task,
- and, for Standard and Deep plans, running self-check plus reviewer-loop validation before execution handoff.

Its output is not just task decomposition. It also includes:

- an explicit mode,
- a concrete goal plus clear scope boundaries or explicit assumptions (Standard and Deep),
- file-path labels (`[Existing] / [New] / [Inferred] / [Speculative]`),
- verification commands,
- a declared risk level, with a rollback line on every Medium- or High-risk task (Standard and Deep),
- an execution handoff (Standard and Deep).

From a design perspective, it is closer to an implementation-planning governance framework than to a prompt that simply translates requirements into a checklist.

## 2. Background and Problems

The skill is not solving "models cannot write plans." It is solving the fact that default planning work can drift into several high-risk distortions:

- the requirements are still unclear, but a polished plan is written anyway,
- the task is tiny, but it is over-engineered into a formal plan,
- the plan contains many paths and code fragments that were never actually verified.

Not every one of these appears by default. In the December 2026 model evaluation, the model without the skill already asked before planning a vague request and wrote no plan for a one-line fix, but in all three runs it planned a database migration without opening a single file in the repository (see 4.12).

Without an explicit process, the most common failures cluster into ten categories:

| Problem | Typical consequence |
|---------|---------------------|
| Requirements clarity is not checked first | a "ghost plan" is written against a misunderstood task and execution later reworks it |
| Applicability is not checked first | a tiny single-file change gets a heavy formal plan whose cost exceeds execution |
| Paths are not verified | the plan contains non-existent files, line references, or modules |
| Full implementation code leaks into the plan | the plan creates false confidence and usually gets rewritten during real execution |
| Risk is not classified | migrations, auth changes, public API changes, and normal features are treated the same |
| Rollback is missing, or does not undo the change | a failed step cannot be backed out, or backing it out destroys data written since |
| Verification is vague | steps end with "check that it works" instead of runnable proof |
| No reviewer perspective exists | the plan may be well formatted but still logically flawed in dependency order or validation logic |
| No deviation protocol exists | when reality diverges from plan, no one knows whether to continue, adjust, or replan |
| The plan is not saved where the project keeps its plans | nobody looks there, so nobody follows the plan |

The design logic of `writing-plans` is to answer "is the request clear enough to plan, is formal planning even justified, which paths are verified versus inferred, how risky is the work, and what planning depth is appropriate?" before actual plan authoring begins.

## 3. Comparison with Common Alternatives

It helps to compare it with a few common alternatives:

| Dimension | `writing-plans` skill | Asking a model to "write an implementation plan" | Turning the request into a quick TODO list |
|-----------|-----------------------|--------------------------------------------------|--------------------------------------------|
| Requirements-clarity gate | Strong | Medium | Weak |
| Applicability judgment | Strong | Medium | Weak |
| Path-verification discipline | Strong | Weak | Weak |
| Mode routing (`SKIP/Lite/Standard/Deep`) | Strong | Weak | Weak |
| Risk / rollback design | Strong | Medium | Weak |
| Mechanical check of the finished plan | Strong | Weak | Weak |
| Reviewer loop discipline | Strong | Weak | Weak |
| Execution-deviation handling | Strong | Weak | Weak |
| Executability of the plan | Strong | Medium | Weak |

Its value is not only that the plan is "more complete." Its value is that the plan becomes a trustworthy engineering artifact whose paths, scope, and execution logic are explicit.

## 4. Core Design Rationale

### 4.1 The Requirements Clarity Gate Comes First

The first gate in `writing-plans` is not complexity classification. It is the Requirements Clarity Gate. The skill first decides whether the request is actually "clear enough to plan" and stops to ask questions when necessary. A request that already names specific files, describes a concrete behavior change, and has clear scope boundaries goes straight to Gate 2 without questions.

This is critical because the biggest source of planning waste is often not bad task decomposition. It is planning the wrong thing. The gate explicitly checks:

- Goal Specificity,
- Scope Boundary,
- Success Criteria,
- Constraints and Compatibility,
- Edge Cases and Error Handling (Standard / Deep only).

How many of these a request must satisfy depends on the mode it is likely to end up in. A likely `SKIP` needs none of them, and a likely `Lite` task needs only a specific goal. A likely `Standard` task also needs a scope boundary and its edge cases, plus its constraints when it changes a public interface. A likely `Deep` task needs all five.

The gate also requires clarification questions to focus on WHAT, not HOW, and allows at most two rounds of them. If something is still unclear after that, the skill marks each assumption it makes as `[Assumption]` in the plan header and proceeds. That is mature design because it prevents two opposite distortions:

- writing a plan when the request is still too vague,
- interrogating a simple clear task until planning becomes slower than implementation.

The evaluations also show the limit of this gate. In the vague-request scenario of the March 2026 evaluation, the baseline model could also ask useful questions, so the gap was smaller than in the clear-feature scenario. In the December 2026 model evaluation, the model without the skill again asked before planning. What the gate adds is a fixed form: an explicit STOP declaration, and named triggers that say what is missing.

### 4.2 The Applicability Gate Matters More Than Plan Quality Alone

At Gate 2, `writing-plans` first decides whether a formal plan is warranted at all, and routes the task into:

- `SKIP`,
- `Lite`,
- `Standard`,
- `Deep`.

This is highly distinctive because many planning failures are not really about the quality of the plan text. They are about the task not deserving a formal plan in the first place. The gate sorts tasks by these signals:

- a single-file change of <30 lines with no cross-module dependencies should be executed directly,
- docs-only or config-only changes should be `SKIP`, or `Lite` when several files must stay consistent,
- any other change of under about 200 lines in one or two modules is `Lite`,
- a change across three or more modules, or of 200-800 lines, is `Standard`,
- a change that touches a high-risk area (see 4.4) is at least `Standard`, at any size,
- work that must backfill, constrain, or convert existing data, a cross-module architecture change, or a change of more than 800 lines is `Deep`.

When several of these match, the highest mode wins, so a risky area overrides a small size. The line counts are estimates, because no code exists yet: the skill estimates from the files and modules it expects to touch, and takes the higher mode when the estimate straddles a boundary.

This solves mismatch between plan weight and task complexity. The docs-only scenario of the March 2026 evaluation is the clearest example: with-skill correctly chose `SKIP`, while without-skill roughly sensed that a big plan was unnecessary but still jumped into a large block of README content without an explicit applicability decision.

The rule can also overshoot. In the December 2026 model evaluation, the skill was asked three times to plan a new `/healthz` endpoint. Twice it counted the endpoint as a public API change and wrote a `Standard` plan of more than 100 lines for a change of a few dozen lines. The report leaves open whether a purely additive endpoint should count as an API contract change.

### 4.3 The Repo Discovery Gate Uses the Four-Label Path System

Before any file path is written into a plan, `writing-plans` requires every path to carry one of:

- `[Existing]`: confirmed with Glob or Read,
- `[New]`: will be created, and its parent directory was confirmed to exist,
- `[Inferred]`: follows from a project convention, but was not checked directly,
- `[Speculative]`: a guess, used only in Degraded Mode.

This is critical because whether the paths inside a plan are trustworthy determines whether the plan is executable at all. The skill also adds hard constraints:

- do not write line numbers for unread files,
- do not write complete implementation code for unverified interfaces,
- if the repo is inaccessible, switch into Degraded Mode and downgrade all paths to `[Speculative]`.

This turns path status from implicit guesswork into explicit contract. Part of that contract is also checked by a script: with `--repo`, the linter (see 4.8) confirms that every `[Existing]` path exists and that no `[New]` path does. It does not compare `[Inferred]` paths with the repository.

The evidence for this gate comes from both evaluations. In March 2026, with-skill labeled the file map systematically, while without-skill wrote endpoints it had inferred from handler file names into its output. In December 2026, the difference was in what the plan was based on: in the migration scenario, the model without the skill never opened the repository, and its plans never named the migration tool the repository uses (see 4.12).

### 4.4 The Scope & Risk Gate Is Not an Optional Add-On

At Gate 4, `writing-plans` reads the risk in two ways, from the estimated size of the change and from the area it touches, and takes the higher of the two. The result is written into the plan header as Low, Medium, or High, and it decides:

- whether rollback is needed (Medium and High),
- whether phased validation checkpoints are required (High because of size),
- whether a dependency graph is mandatory (High because of size).

The following areas count as High risk at any size, so every task in such a plan carries a rollback line unless the task states a Low risk of its own:

- auth/authz,
- payment,
- database schema or stored data,
- public API contracts,
- concurrency,
- infrastructure.

This is mature design because a plan that only says "how to do it" but never says "how to back out" is difficult to trust in real engineering environments. The migration template is the strongest example of this design: phased rollout, rollback per phase, and validation per phase are required rather than optional.

Writing the requirement down was not enough. An earlier version listed rollback in both the scorecard and the review checklist, but neither item was blocking, so a plan without rollback could still pass. Rollback is now a Critical item of the scorecard (`C6`) and a blocking item of the review (`B7`). Whether the rollback really undoes the task, and whether a failure is noticed while rollback is still possible, is decided by `SB6`, which also blocks. For example, a rollback that resets a column other code has started writing fails the review, because it destroys data written since.

### 4.5 Mode Depth Is Controlled So Explicitly

The `Lite / Standard / Deep` split is not just about length. Each mode has a different content contract:

- `Lite`: 5-15 line checklist written in the reply and executed right away, no fenced code blocks, no reviewer loop, no execution handoff,
- `Standard`: full plan document, interface-level code only, mandatory single reviewer round,
- `Deep`: full plan plus dependency graph, phased validation, rollback per phase, and up to 3 reviewer rounds.

This matters because it prevents every plan from drifting toward Deep-style verbosity. Without mode-specific depth rules, a model can easily turn every task into a heavy architecture document, which creates:

- too much documentation overhead,
- diluted attention on low-value details,
- slower transition from planning into execution.

Mode-specific depth control keeps the plan "heavy enough to be safe, light enough to be usable."

The mode can still change once work has started. The signals of 4.2 keep deciding: when the change turns out to match a signal with a higher mode, for example because existing data must be converted, the plan moves to that mode. A `Lite` checklist that outgrows its length also becomes a `Standard` plan. The skill announces the change with its reason and then adds the parts the new mode requires. When the size cannot be estimated at all and no high-risk area is involved, the skill starts with `Lite` and relies on this upgrade. The rule is kept only in `references/applicability-gate.md` and sets no thresholds of its own, because earlier copies of them had drifted apart.

### 4.6 Complete Implementation Code Is Explicitly Forbidden

The skill is strict about code level:

- `Lite` has no fenced code blocks,
- `Standard / Deep` require the mandatory code-block labels `[interface]`, `[test-assertion]`, `[command]`, and `[speculative]`; `Deep` may additionally include data-flow sketches, migration SQL, and sequence outlines,
- complete implementation code is explicitly prohibited.

This is critical because full implementation code at plan time creates a dangerous illusion: the plan looks concrete, but the code has neither been compiled nor validated, and often gets rewritten during actual execution.

In the clear-feature scenario of the March 2026 evaluation, one of the biggest without-skill failures was exactly this: full config structs, full handler logic, and full token-service code were embedded directly in the plan. With-skill stayed at the interface-and-assertion level instead. That shows the design goal of `writing-plans` is not pre-coding. It is constraining the boundary of what a plan should be.

### 4.7 Every Task Must Carry an Exact Verification Command

`writing-plans` explicitly requires at least one runnable verification command per task and rejects vague language such as "check that it works."

This is important because plan executability does not depend on how elegant the task prose is. It depends on whether the implementer can objectively determine:

- whether the step succeeded,
- whether the command verifies behavior rather than only buildability,
- whether it is a local validation or a broader regression check.

This is also why reviewer-checklist item `SB3` is blocking for Standard / Deep: a command that runs successfully but does not verify the claimed behavior still leaves the plan logically unsound.

The linter (see 4.8) can settle only whether a command is there. It rejects a task whose only check reads "run tests, verify pass" without giving a command, but it accepts `go build ./...` even when the task changes behavior. Whether the command proves the claim is left to `SB3`.

### 4.8 The Reviewer Loop Is Mandatory and Separate from Self-Check

After writing the plan, `writing-plans` requires two steps:

1. Self-Check / Format Gate,
2. Reviewer Loop / Substance Gate.

And it explicitly says:

- `Lite` skips the reviewer loop,
- `Standard` must run one reviewer round, and `Deep` can run up to three,
- a plan whose blocking issues were fixed is reviewed again as long as a round is left,
- if the last round still finds blocking issues, the skill stops before the execution handoff and lets the user decide,
- reviewer review is not skipped just because the self-check passed.

This is a deep design choice because it acknowledges that format correctness is not the same as logical soundness. The scorecard can catch:

- missing path labels,
- complete implementation code in the plan,
- missing verification commands,
- risky tasks without a rollback step,
- template placeholders left unfilled.

But the reviewer loop catches:

- task ordering that is not causally valid,
- parallel tasks that write the same file,
- commands that run but do not test the claimed behavior,
- plans that silently expand beyond the stated scope,
- rollbacks that cannot detect or undo a failure.

That is why `references/reviewer-checklist.md` makes `SB1`, `SB3`, `SB4`, and `SB6` blocking for Standard / Deep plans.

The scorecard has three tiers: all seven Critical items must pass, at least four of the five Standard items, and at least three of the four Hygiene items. Only a Critical item can stop a plan on its own.

For a saved plan, a script makes the mechanical part of the self-check. `scripts/lint_plan.py` covers `C1`-`C4`, `C6`, `C7`, and the Goal line of `C5`; the author judges the rest of the scorecard. A `Lite` checklist is checked by reading it. If the linter call is denied, the skill checks the same items by reading the plan and says in the handoff that the linter did not run. The linter also stays quiet on text that only looks like a file path, such as Go import paths and package directories. In the first run of the December 2026 model evaluation, a false finding of this kind led the model to replace an accurate sentence with a vaguer one.

A clean linter result proves only the format. An earlier version of the skill's own migration example contained a backfill rollback that would have wiped values written since the deploy, and the linter reports nothing on it.

When a subagent is available, it does the review without the author's context; otherwise the same session rereads the plan as a skeptic. Both routes use the same checklist. The subagent prompt pastes `references/reviewer-checklist.md` in full instead of keeping its own list, because an earlier copy inside the prompt had lost the whole Substance section.

### 4.9 Both `SKIP` and Degraded Mode Are First-Class Branches

The skill has two especially mature boundary branches:

- `SKIP`: the task does not need a formal plan,
- Degraded Mode: the repo is inaccessible, so path verification cannot run.

They matter because both prevent the model from pretending everything is normal. Without `SKIP`, docs-only or tiny changes are over-engineered. Without Degraded Mode, path verification failure turns into guesswork.

Degraded Mode does not relax the risk gate. Every path becomes `[Speculative]`, code blocks shrink to `[speculative]` interface sketches, and the plan lists the discovery commands to run first, but Gate 4 still runs. The area reading comes from the request itself, so missing repository evidence never lowers the risk.

The golden fixtures cover both branches, so these are not side paths or edge patches. They are part of the main contract of the skill. The evaluations cover less: they include tasks that should be `SKIP`, but no scenario made the repository inaccessible, so Degraded Mode has not been measured on a model.

### 4.10 The Plan Update Protocol Is Essential

`writing-plans` does not treat the plan as a one-time static artifact. It explicitly requires recording:

- `[Deviation]`,
- planned X -> actual Y,
- reason,
- impact,
- downstream adjustment.

And it classifies deviations into:

- Trivial,
- Significant,
- Breaking.

This has real engineering value because deviation during execution is normal. What matters is whether the team has a shared language for deciding:

- log it and continue,
- adjust downstream tasks,
- stop and replan.

The rule that `>30%` of tasks with significant deviations should trigger plan reassessment is especially important. It turns the plan into a maintainable execution artifact rather than a disposable document.

### 4.11 The Template System Is Core Infrastructure vs. Decoration

`writing-plans` is not a generic planning prompt. It provides plan templates for:

- feature,
- bugfix,
- refactor,
- migration,
- API change,
- docs-only.

Each template hardens the most important sections for that task type. For example:

- feature emphasizes backward compatibility,
- bugfix emphasizes reproduction and regression scope,
- migration emphasizes phased execution, rollback, validation, and lock analysis,
- docs-only is primarily designed for `SKIP` / `Lite` paths.

This solves the problem of all plans taking the same shape regardless of task type. The structure now actually matches the nature of the work.

An earlier version of the migration template gave wrong PostgreSQL advice. The current one was rewritten against the PostgreSQL documentation source, and it lists the facts its steps rely on, such as which statements take which lock and when `SET NOT NULL` can skip its full table scan. These facts have not been checked on a live server. For any other engine, the template tells the reader to check that engine's documentation before reusing the statements.

### 4.12 The Measured Increment Is a Plan Based on the Actual Repository

The evaluations show that the baseline model can do several useful planning behaviors on its own. In the December 2026 model evaluation (one model, four scenarios), the checks that did not depend on the skill's own format passed both with and without the skill. Without it, the model already:

- asked questions before planning a vague request,
- wrote no plan document for a one-line fix,
- knew the safe steps for enforcing `NOT NULL` on a large PostgreSQL table,
- saved the plan where `CLAUDE.md` said to put it.

The difference appeared in the migration scenario, and it was the same in all three runs. With the skill, the model:

- made between 10 and 30 tool calls in the repository, while the model without the skill made none,
- named goose, the migration tool the repository uses,
- wrote `-- +goose NO TRANSACTION`, which keeps `ADD CONSTRAINT … NOT VALID` and `VALIDATE` out of one transaction, so that the ACCESS EXCLUSIVE lock is not held through the full table scan,
- saved the plan to a file, although the request had not asked for one.

The March 2026 evaluation reported a much larger gap: a pass rate of 98.5% with the skill and 44% without it. Most of its assertions check the skill's own labels and headings, such as the gates, path labels, code-block labels, mode decisions, reviewer loop, and output contract. They show that the format was followed, not that the plan was better.

That means the core value of `writing-plans` is not simply "better task breakdown." It is that the plan rests on the repository it will be executed in, and that its paths, commands, risk, and rollback are written in a form that can be checked before execution. This has a price: over the 16 graded calls of the December evaluation, the calls with the skill cost 3.9 times as much as those without it, while the gains listed above appeared in only one of the four scenarios.

### 4.13 The Plan Is Saved Where the Project Keeps Its Plans

A plan that needs a file goes to the first location that applies:

1. the place named in project instructions such as `CLAUDE.md`, `AGENTS.md`, or `CONTRIBUTING.md`,
2. the `plansDirectory` setting of Claude Code,
3. `docs/plans/`, if it exists,
4. the project root, with a `plan-` prefix so that the file stands out.

Project instructions come first because projects state their conventions in prose, not in a fixed key, and a plan saved where nobody looks is a plan nobody follows. They also override the `Lite` default: a checklist normally stays in the reply, but it is saved when the project says where plans go.

### 4.14 The Skill's Own Rules and Examples Are Checked Against Each Other

A review in December 2026 found that the earlier checks measured a plan's format while several of the skill's own rules contradicted each other. For example, two files set different upgrade thresholds, and some examples marked as good had no verification command. Three measures now guard against this:

- the reviewer checklist and the upgrade rule each exist in one file only; tests compare the rules that must appear in several files, such as the list of high-risk areas, and check over a grid of sizes and risks that the mode table and the decision tree give the same mode,
- every test fixture, every good or bad example in `references/golden-scenarios.md`, and every template skeleton is graded by the same `scripts/lint_plan.py` that runs on real plans,
- `scripts/mutation_sweep.py` breaks one rule at a time in a copy of the skill and requires the tests to notice.

None of these tests calls a model. They show that the files agree on the rules the tests cover, not that a model follows those rules. For that, `scripts/model_eval.py` compares runs with and without the skill (see 4.12).

## 5. Problems This Design Solves

Combining the current `SKILL.md`, key references, and the evaluation report, the skill solves the following problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| A plan is written against vague requirements | Requirements Clarity Gate | Less rework from misunderstandings |
| Small tasks are over-engineered | Applicability Gate + `SKIP/Lite` | Planning cost becomes more proportional |
| Plans contain ghost paths | Repo Discovery Gate + four-label system + `lint_plan.py --repo` | File maps become more trustworthy |
| Plans turn into premature implementation | Code Level by Mode + anti-examples | Plan boundaries become clearer |
| Risky tasks have no rollback path | Scope & Risk Gate + `C6` / `B7` / `SB6` + templates | Execution becomes safer |
| Steps are not objectively verifiable | Mandatory verification commands | Plans become more executable |
| Structure is correct but logic is not | Reviewer Loop | Plans become more robust |
| Execution drift is unmanaged | Plan Update Protocol | Plans stay maintainable during execution |
| Plans are saved where nobody looks | Plan Save Location rules | Plans end up where the project expects them |
| The skill's own rules or examples contradict each other | Single copies + linter-graded examples + mutation sweep | Contradictions in the rules the tests cover are caught |

## 6. Key Highlights

### 6.1 The 4-Gate Front-End Is the Core Structural Backbone

The skill decides whether the request is plannable, whether planning is even justified, whether paths are trustworthy, and how risky the work is before the plan is written.

### 6.2 `SKIP / Lite / Standard / Deep` Routing Is Extremely Practical

Docs-only changes, tiny bugfixes, normal features, and migrations are handled differently instead of being forced through one planning style. A high-risk area raises the mode even when the change is small.

### 6.3 The Four-Label Path System Is Highly Distinctive

It turns plan paths from "plausible-looking" into explicit, auditable path states, and the linter compares `[Existing]` and `[New]` with the repository.

### 6.4 Semantic Code-Block Labels Prevent Plans from Becoming Fake Implementations

`[interface]`, `[test-assertion]`, and `[command]` keep the plan at the right level of detail.

### 6.5 The Reviewer Loop Upgrades the Plan from Formatted to Trustworthy

This is one of the clearest differences between `writing-plans` and ordinary checklist generation. The review looks at what the linter cannot see: task order, shared write targets, whether a command tests the claim, scope, and whether a rollback really works.

### 6.6 Its Measured Increment Is Fit to the Repository, Not Generic Decomposition Skill

The evaluations show that the baseline model can already do some natural question-asking and simple decomposition. What the skill measurably added is a plan based on the repository (see 4.12). The evidence has limits:

- the December 2026 evaluation used one model, with one call per scenario in each run,
- the skill was invoked by name, so whether it triggers on its own was not measured,
- the Agent tool was disallowed, so the reviewer subagent was not exercised,
- the grader was corrected after its verdicts on these same answers had been read, so it is unproven on new answers,
- no scenario tested Degraded Mode or the Plan Update Protocol.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Multi-file feature / bugfix / refactor / migration | Very suitable | This is the core use case |
| Cross-module or high-risk work | Very suitable | Three or more modules or a high-risk area get at least `Standard`; converting existing data or a cross-module architecture change gets `Deep` |
| Docs-only, config-only, or tiny direct fixes | Often no formal plan needed | These usually route to `SKIP` or `Lite` |
| Single-file, <30-line, <5-minute tasks | Not suitable for formal planning | The Applicability Gate skips them, unless they touch a high-risk area |
| Repo inaccessible but an execution frame is still needed | Suitable | Degraded Mode exists for this |

## 8. Conclusion

The real strength of `writing-plans` is not that it can break a request into more steps. It is that it systematizes the most failure-prone parts of pre-implementation planning: clarify requirements first, decide whether planning is even justified and in which mode, verify paths and stack assumptions, classify the risk, and then constrain the plan with interface-level code blocks, exact verification commands, rollback steps for risky tasks, a linter, a reviewer loop, and a deviation protocol.

From a design perspective, the skill expresses a clear principle: **the key to a high-quality implementation plan is not splitting work into the finest possible granularity, but making sure the plan is grounded in clear requirements and verified paths, that each step can be objectively validated, that independent steps are marked as parallel, that risky steps can be rolled back, and that reality has a protocol for changing the plan when execution diverges from it.** That is why it is especially well suited to feature planning, migration planning, and complex bugfix planning.

## 9. Document Maintenance

This document should be updated when:

- the four Gates, Execution Modes, Output Contract, Plan Save Location, Scorecard, Reviewer Loop, Degraded Mode, or Plan Update Protocol in `skills/writing-plans/SKILL.md` change,
- key rules in `skills/writing-plans/references/requirements-clarity-gate.md`, `applicability-gate.md`, `repo-discovery-protocol.md`, `reviewer-checklist.md`, `plan-update-protocol.md`, `anti-examples.md`, or the plan templates change,
- the checks in `skills/writing-plans/scripts/lint_plan.py` or the instructions in `skills/writing-plans/plan-document-reviewer-prompt.md` change,
- the core supporting results in `evaluate/writing-plans-skill-eval-report.md` or `evaluate/writing-plans-skill-eval-report.zh-CN.md` change, for example after a new run of `skills/writing-plans/scripts/model_eval.py`.

Review quarterly; review immediately if the gate structure, mode routing, path-label system, or reviewer loop of `writing-plans` change substantially.

## 10. Further Reading

- `skills/writing-plans/SKILL.md`
- `skills/writing-plans/references/requirements-clarity-gate.md`
- `skills/writing-plans/references/applicability-gate.md`
- `skills/writing-plans/references/repo-discovery-protocol.md`
- `skills/writing-plans/references/reviewer-checklist.md`
- `skills/writing-plans/references/plan-update-protocol.md`
- `skills/writing-plans/references/anti-examples.md`
- `skills/writing-plans/references/golden-scenarios.md`
- `skills/writing-plans/references/plan-templates/migration.md`
- `skills/writing-plans/plan-document-reviewer-prompt.md`
- `skills/writing-plans/scripts/lint_plan.py`
- `skills/writing-plans/scripts/model_eval.py`
- `evaluate/writing-plans-skill-eval-report.md`
- `evaluate/writing-plans-skill-eval-report.zh-CN.md`
