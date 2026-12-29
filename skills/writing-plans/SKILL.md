---
name: writing-plans
description: >
  Create implementation plans for multi-step tasks. Use when you have a spec,
  requirements, or feature request that needs decomposition into concrete steps
  before implementation (实现计划、开发计划、任务拆解、写计划). Covers feature,
  bugfix, refactor, migration, API change, and docs-only plans. NOT for
  trivial fixes or low-risk single-file edits under about 30 lines. A change to a high-risk area
  such as auth, payment, a database schema or a public API gets a plan at any
  size.
allowed-tools: Read, Write, Edit, Grep, Glob, Agent, Bash(git log*), Bash(python3 -I ${CLAUDE_SKILL_DIR}/scripts/lint_plan.py *), Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/lint_plan.py *)
---

# Writing Plans

Write implementation plans that a developer with zero codebase context can follow. Plans must be evidence-backed (paths verified), mode-appropriate (not over-engineered), and executable (every step has a verification command). Before planning, verify that the user's requirements are clear enough to plan against.

**Announce at start:** "I'm using the writing-plans skill to create the implementation plan."

## Gate 1: Requirements Clarity Gate

Before classifying complexity, verify the request is plannable. A vague request produces a plan built on assumptions.

**Fast pass-through**: If the request names specific files, describes concrete behavior changes, and has clear scope boundaries, proceed directly to Gate 2. Do not ask clarifying questions for obviously clear requests.

**STOP and ASK** if any of these apply:

| Trigger | What's Missing | Example |
|---|---|---|
| Vague action verb with no measurable outcome | Success criteria | "optimize the auth module" |
| No scope boundary stated | What's in/out of scope | "refactor the codebase" |
| Ambiguous target when multiple exist | Which component | "update the API" (when 5 APIs exist) |
| Change type unclear (behavior vs performance vs structure) | Intent | "improve error handling" |
| Backward compatibility unstated for public interface changes | Constraint | "change the response format" |

**Clarification protocol:**
1. State what you understood (to confirm or correct)
2. Ask only about WHAT the user wants, not HOW to implement it
3. Group related questions — max 3-5 questions per round
4. Maximum 2 clarification rounds. If still unclear after round 2, state remaining assumptions explicitly and proceed
5. For each assumption you make, mark it as `[Assumption]` in the plan header

**Exit condition:** Requirements are "clear enough" when you can write a one-sentence Goal and a scope boundary (what changes, what does NOT change) without inventing information the user did not provide.

Load `references/requirements-clarity-gate.md` for the full dimension checklist, mode-appropriate depth rules, and clarification examples.

## Gate 2: Applicability Gate

Classify the task before writing anything. Modes rank SKIP < Lite < Standard < Deep. **Take the highest mode that any matching row gives** — a risky area overrides a small size.

| Signal | Mode at least |
|---|---|
| One file, <30 lines, no cross-module deps | **SKIP** — execute directly, no plan |
| Docs/config/README only, no logic change | **SKIP**; Lite when several files must stay consistent |
| Under ~200 lines in one or two modules | **Lite** |
| Three or more modules, or 200-800 lines | **Standard** |
| Touches a high-risk area (Gate 4 list), at any size | **Standard** |
| Existing data must be backfilled, constrained or converted; cross-module architecture change; or >800 lines | **Deep** |

The `Under ~200 lines` row is only for changes that no SKIP row matches: a one-file edit of 20 lines is SKIP, and the same edit in a high-risk area is Standard.

**Size is an estimate** — no code exists yet. Estimate from the files you expect to touch and the modules they sit in. When the estimate straddles a boundary, take the higher mode. If you cannot estimate at all and no high-risk row matches, start Lite and upgrade by the Upgrade Protocol in `references/applicability-gate.md`.

If SKIP: tell the user "This task doesn't need a formal plan. Proceeding directly."

Load `references/applicability-gate.md` for edge cases, language-specific signals, and the Upgrade Protocol.

## Execution Modes

Gate 2 decides the mode. This section says what each mode requires.

### Lite
- 5-15 line checklist written in the reply — not saved to a file, unless project instructions say where plans go (Plan Save Location, rule 1)
- No fenced code blocks — only steps, inline paths, and verification commands
- No reviewer loop, no Execution Handoff
- Execute immediately in the current session

### Standard
- Full plan document saved to file
- Interface-level code only (signatures, key assertions — not full implementations)
- **Mandatory Reviewer Loop (1 round)** — always runs after self-check, not conditional on self-check result
- Supports subagent-driven or inline execution

### Deep
- Full plan document + dependency graph
- Phased validation checkpoints + rollback strategy per phase
- **Mandatory Reviewer Loop (up to 3 rounds)** — always runs after self-check, not conditional on self-check result
- Subagent-driven execution recommended

## Gate 3: Repo Discovery Gate

Before writing ANY file path into the plan:

1. **Read project structure** with Glob and Read: top-level dirs, package manager, test framework, CI config
2. **Label every path** (all four levels defined in `references/repo-discovery-protocol.md`):
   - `[Existing]` — verified via Glob/Read
   - `[New]` — will be created, parent dir verified
   - `[Inferred]` — based on project convention, not directly verified
   - `[Speculative]` — degraded mode only, no verification possible
3. **NEVER write line numbers** for files you haven't read
4. **NEVER write complete implementation code** for functions whose interface you haven't verified

Load `references/repo-discovery-protocol.md` for the full discovery checklist.

If repo is not accessible: see Degraded Mode below.

## Gate 4: Scope & Risk Gate

Risk is the **higher** of two readings. Record it in the plan header as `**Risk:** Low | Medium | High`.

| Reading | Low | Medium | High |
|---|---|---|---|
| Size estimate | ≤200 lines | 201-800 lines | >800 lines |
| Area | none below | — | auth/authz, payment, schema or stored data, public API contract, concurrency, infrastructure |

The area reading needs no repository: it comes from the request itself.

| Risk | What the plan must contain |
|---|---|
| Low | Nothing extra |
| Medium / High | Every task carries a `**Rollback:**` line, plus a verification that would surface a failure before rollback stops being possible |
| High by size (>800 lines) | Also a dependency graph, phased rollout, and validation checkpoints between phases (Deep mode) |

A task may state its own `**Risk:**`; otherwise it inherits the plan's.

## Plan Content Rules

### Code Level by Mode

| Mode | What to Include | What NOT to Include |
|---|---|---|
| Lite | Step descriptions + verification commands | Any fenced code blocks |
| Standard | `[interface]` signatures, `[test-assertion]` key assertions, `[command]` CLI commands | Complete function implementations |
| Deep | Same as Standard + data flow sketches, migration SQL, sequence outlines | Complete implementations, hardcoded config values |

### Code Block Labels (mandatory for Standard/Deep)
- `[interface]` — function signature, struct definition, type contract
- `[test-assertion]` — expected behavior check, not implementation
- `[command]` — exact CLI command to run
- `[speculative]` — best guess, needs verification during execution

## Plan Document Structure (Output Contract)

### Header (Standard and Deep)
```markdown
# [Feature Name] Implementation Plan

**Goal:** [One sentence]
**Mode:** Standard | Deep
**Risk:** Low | Medium | High
**Architecture:** [2-3 sentences]
**Tech Stack:** [Key technologies]
**Repo Discovery:** [Verified project conventions, test framework, CI setup]

---
```

A Lite checklist starts with `**Mode:** Lite` and nothing else.

### Dependency Graph (Deep mode only)
```
Task 2 [depends: 1] [blocks: 4, 5]
Task 3 [depends: 1] [blocks: 5]
Tasks 2, 3 are parallelizable.
```

### Tasks (mandatory)
Each task has:
- **Files:** with `[Existing]` / `[New]` / `[Inferred]` / `[Speculative]` labels
- **Steps:** using `- [ ]` checkbox syntax
- **Verification:** at least 1 runnable command per task, written as `Run: \`...\``, `Validation: \`...\`` or a `[command]` block
- **Rollback:** when the task's risk is Medium or High (Gate 4)

### Risk & Rollback (Standard + Deep)
- Per-task rollback for Medium/High risk, as Gate 4 requires
- Validation checkpoints between phases

### Execution Handoff (Standard and Deep)
```
Plan saved to `<path>`. Execution options:

1. **Subagent-Driven (this session)** — fresh subagent per task, review between tasks
2. **Parallel Session** — open new session, batch execution with checkpoints

Which approach?
```

Lite has no handoff: the checklist is executed right away.

If companion skills (`subagent-driven-development`, `executing-plans`) are unavailable:
provide inline execution guidance without external skill dependency.

## Plan Save Location

Use the first rule that applies. A Lite checklist is saved only under rule 1.

1. **Project instructions** (`CLAUDE.md`, `AGENTS.md`, `CONTRIBUTING.md`) say where plans go → follow them. If they name a file (for example "write plan to `tasks/todo.md`"), write the plan into that file.
2. **`plansDirectory`** is set in Claude Code settings (`.claude/settings.json` or `.claude/settings.local.json`; a path relative to the project root) → save there.
3. **`docs/plans/`** exists → save there.
4. Otherwise save to the project root.

Filename: `YYYY-MM-DD-<feature-name>.md`. In the project root, prefix it with `plan-` so it stands out among other root files.

## Anti-Examples

Load `references/anti-examples.md` for the full list. Key suppressions:

1. **Path fabrication**: writing `src/auth/handler.go:45-67` without reading the file
2. **Implementation code in plans**: 50-line function body that hasn't been compiled
3. **Over-decomposition**: 20-line bugfix split into 8 tasks with 40 steps
4. **Rigid TDD for everything**: docs-only changes forced through test-first workflow
5. **Ignoring parallelism**: 5 independent tasks forced into sequential order
6. **No verification commands**: steps ending with "check that it works"
7. **Framework assumption**: "use Jest" when project actually uses Vitest
8. **Missing rollback**: database migration without undo steps
9. **Ignored save convention**: plan written to a fixed folder while the project's instructions name another
10. **Planning against vague requirements**: writing a plan without clarifying ambiguous instructions first

## Plan Update Protocol

During execution, when reality diverges from plan:

1. Record: `[Deviation] Task N Step M: planned X → actual Y (reason: Z)`
2. Assess: Trivial (continue) / Significant (adjust downstream) / Breaking (pause, replan)
3. Update plan file if impact is non-trivial
4. If >30% of tasks deviate significantly: pause execution, reassess plan

Load `references/plan-update-protocol.md` for the full protocol.

## Degraded Mode

If repo is not accessible or discovery cannot run:

1. Announce: "Degraded mode — repo structure not verified"
2. Mark ALL file paths as `[Speculative]`
3. Do not write line-number references
4. Include "Discovery commands to run first" section in the plan
5. Reduce code blocks to `[speculative]` interface sketches only
6. Still run Gate 4: the area reading comes from the request, and size from what the request describes. Missing repo evidence never lowers the risk.

## Post-Writing Workflow

After finishing the plan document, run these two gates in sequence. **Both are required for Standard and Deep mode.** They are complementary, not substitutable: the Self-Check catches format violations; the Reviewer Loop catches logic problems that only emerge when you read the plan as a skeptic who never saw the codebase.

```
Step 1 → Self-Check (Format Gate)       — always run, fixes structural errors
Step 2 → Reviewer Loop (Substance Gate) — mandatory for Standard/Deep, skip for Lite
Step 3 → Execution Handoff              — Standard/Deep only
```

### Step 1 — Plan Quality Scorecard (Format Gate)

For a saved plan (Standard/Deep), run the linter as a call of its own — the tool result reports a non-zero exit:

```
python3 -I ${CLAUDE_SKILL_DIR}/scripts/lint_plan.py --repo <project-root> <plan-file>
```

Keep this spelling: the permission grant matches the command text, so a relative script path, another interpreter flag, or a `cd …&&` / `; echo` around it is denied in non-interactive runs. If the call is denied anyway, check C1-C4, C6 and C7 by reading the plan, and say in the handoff that the linter did not run.

It checks C1-C4, C6, C7 and the mechanical half of C5 (a Goal line), and with `--repo` confirms every `[Existing]` path exists and no `[New]` path does. Leave out `--repo` in Degraded mode. Fix every finding it prints, then judge the rest yourself. For a Lite checklist, check C1, C2, C4 and C7 by reading it.

**Critical (ALL must pass)**

| # | Check |
|---|---|
| C1 | Applicability Gate ran and mode declared |
| C2 | Every file path labeled `[Existing]`/`[New]`/`[Inferred]`/`[Speculative]` |
| C3 | No complete implementation code in Standard/Deep mode |
| C4 | Every task has ≥1 runnable verification command |
| C5 | Requirements clarity confirmed (or assumptions explicitly marked `[Assumption]`) |
| C6 | Risk declared (Gate 4); every Medium/High task has a rollback step |
| C7 | No unfilled placeholders (`TODO`, `TBD`, `FIXME`, `<...>`) |

**Standard (≥4/5 must pass)**

| # | Check |
|---|---|
| S1 | Repo discovery ran (or Degraded mode declared) |
| S2 | Tasks are single-responsibility (one concern per task) |
| S3 | Independent tasks identified and not forced sequential |
| S4 | Test/verification steps precede commit steps |
| S5 | Plan follows Output Contract structure |

**Hygiene (≥3/4 must pass)**

| # | Check |
|---|---|
| H1 | Plan saved to the location the Plan Save Location rules give |
| H2 | Execution handoff offered (Standard/Deep) |
| H3 | No hardcoded environment assumptions without fallback |
| H4 | Mode-appropriate depth (Lite not over-engineered, Deep not too thin) |

**Format Gate PASS**: All Critical pass AND ≥4/5 Standard AND ≥3/4 Hygiene

### Step 2 — Reviewer Loop (Substance Gate)

**Lite mode**: Skip — execute the checklist.

**Standard and Deep mode**: The Reviewer Loop is **MANDATORY regardless of Step 1 result**. A plan that passes the Scorecard is well-formatted; it is not necessarily logically sound. The Reviewer catches what the Scorecard cannot: task dependencies that contradict the stated order, parallel tasks that write to the same file, verification commands that run but don't test the claimed behavior, scope that silently exceeds the stated goal, and rollbacks that cannot detect or undo a failure.

`references/reviewer-checklist.md` is the only copy of the checklist. Two execution paths:

- **Subagent available**: dispatch a reviewer with `plan-document-reviewer-prompt.md`, pasting the checklist into it in full. The subagent reviews without author context and returns the checklist's output block.
- **Single session (no subagent)**: Deliberately adopt a reviewer mindset — step back from authorship and read the plan as a skeptic seeing it for the first time. Work through every checklist item, with extra attention to the Substance section (SB1–SB6), which requires adversarial reasoning the self-check cannot perform.

The checklist's Status rule decides whether issues are blocking.

**Rounds:** Standard has 1 round, Deep up to 3. After each round:

- No blocking issues → go to Step 3.
- Blocking issues, and a round is left → fix them, re-run Step 1 on the changed sections, then review the plan again.
- Blocking issues in the last round (for Standard, the only one) → stop before Step 3. Show the user each issue with the fix you made or propose, and let them choose: one more round, or execution with these issues known.

### Step 3 — Execution Handoff

Proceed only after both gates pass, or after the user has chosen execution with the issues of the last round known. Offer the user execution options per the Execution Handoff template in the Output Contract section above.

## Reference Loading Guide

| Scenario | Load |
|---|---|
| Unsure whether requirements are clear enough | `references/requirements-clarity-gate.md` |
| Unsure whether to write a plan, or the mode must change | `references/applicability-gate.md` |
| Starting a plan (always) | `references/repo-discovery-protocol.md` |
| Choosing plan shape | `references/plan-templates/<scenario>.md` |
| Self-checking quality | `scripts/lint_plan.py` + scorecard in Step 1 above |
| Reviewer evaluating plan | `references/reviewer-checklist.md` |
| Dispatching a reviewer subagent | `plan-document-reviewer-prompt.md` |
| Execution diverges from plan | `references/plan-update-protocol.md` |
| Need examples of good/bad plans | `references/golden-scenarios.md` |
| Checking common mistakes | `references/anti-examples.md` |

## Context Note

This skill does not depend on specific companion skills or worktree setup.
It recommends `subagent-driven-development` and `executing-plans` when available,
but provides self-contained guidance when they are not.
Worktree isolation is recommended but not required.
