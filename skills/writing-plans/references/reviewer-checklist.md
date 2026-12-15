# Plan Document Review Checklist

Use this checklist when reviewing a plan document. Each item is PASS / FAIL / N/A.

This file is the only copy of the checklist. `plan-document-reviewer-prompt.md` pastes it into the
reviewer subagent's prompt rather than keeping its own list — an earlier embedded copy had lost the
whole Substance section.

The checklist has three sections:
- **Blocking Items** — format and safety violations; any FAIL → plan not approved
- **Non-Blocking Items** — structural observations; flag but don't reject
- **Substance Items** — logic and soundness checks; SB1/SB3/SB4/SB6 are blocking for Standard/Deep

---

## Blocking Items (any FAIL → plan not approved)

| # | Check | How to Verify |
|---|---|---|
| B1 | Applicability Gate ran and mode declared | Plan header states "Mode: Lite/Standard/Deep", or a SKIP decision is documented |
| B2 | Every file path has `[Existing]`/`[New]`/`[Inferred]`/`[Speculative]` label | Search for unlabeled file paths. With repo access, Glob every `[Existing]` path — a missing file is a FAIL |
| B3 | No TODO/TBD/placeholder unfilled | Search for "TODO", "TBD", "FIXME" and `<...>` slots copied from a template |
| B4 | Every task has ≥1 runnable verification command | Look for `Run:`, `Validation:` or a `[command]` block per task |
| B5 | No complete implementation code in Standard/Deep plans | Code blocks should be labeled `[interface]` or `[test-assertion]`, not full functions |
| B6 | Requirements clarity gate ran — plan goal is specific and scope is bounded, or assumptions are explicitly marked `[Assumption]` | Read the Goal sentence. Is it concrete and actionable? Check for `[Assumption]` markers if scope was ambiguous. |
| B7 | Risk declared, and every Medium/High-risk task has a rollback step | Header has `Risk:`. Risk is High whenever the plan touches auth/authz, payment, schema or stored data, public API, concurrency or infrastructure, whatever its size. Each Medium/High task has a `Rollback:` line that undoes what that task added |

---

## Non-Blocking Items (flag but don't reject)

| # | Check | How to Verify |
|---|---|---|
| N1 | Independent tasks identified and marked parallelizable | Look for `[parallel]` or `[depends:]` annotations |
| N2 | Code blocks labeled with type | `[interface]`/`[test-assertion]`/`[command]`/`[speculative]` |
| N3 | Plan saved to the location SKILL.md § Plan Save Location gives | Project instructions, then `plansDirectory`, then `docs/plans/`, then project root |
| N4 | Execution handoff section present (Standard/Deep) | Plan ends with execution options |
| N5 | Discovery summary included (or Degraded mode declared) | Header has "Repo Discovery" or "Degraded mode" note |

---

## Substance Items (logic and soundness — requires adversarial reasoning)

These checks require reading the plan as a skeptic who has NOT seen the codebase. The Scorecard self-check cannot catch these — they demand an outside perspective.

**SB1, SB3, SB4, SB6 are blocking for Standard/Deep mode.**

| # | Check | How to Verify | Blocking? |
|---|---|---|---|
| SB1 | **Task ordering is causally valid** — each task only assumes outputs that prior tasks actually produce | For every task with `[depends: N]`, verify Task N produces what this task requires as input. Look for tasks that read a file before any task has created it, or call a function before any task has defined it. | **Yes** |
| SB2 | **Parallel tasks have no shared write targets** — tasks marked parallelizable don't both modify the same file | List all files modified in each parallel task group. Flag any file appearing in two parallel tasks. | No (flag as risk) |
| SB3 | **Verification commands test the stated claim** — each `[command]` block actually exercises the behavior described in the step, not just that the command exits 0 | Read each verification command in isolation. Would it pass even if the step's implementation was wrong? If `go build ./...` is the only verification for a behavioral change, flag it — build success ≠ correct behavior. | **Yes** |
| SB4 | **Scope is bounded by the stated Goal** — no step implements something not required by the Goal | Re-read the Goal sentence, then scan every task and step. Flag any step that adds functionality, changes unrelated files, or refactors code not mentioned in the Goal. | **Yes** |
| SB5 | **`[Speculative]` paths are mutually consistent** — inferred paths follow the same naming/structure convention | For plans with multiple `[Speculative]` paths, check they use consistent naming patterns (e.g., all controllers in `src/controllers/`, not some in `src/handlers/`). Inconsistent speculation signals that discovery was incomplete. | No (flag) |
| SB6 | **Medium/High-risk tasks detect failure and their rollback really undoes them** — a step or command surfaces a failure before the rollback opportunity is lost, and the rollback reverses exactly what the task added without destroying data written since | A rollback command alone is not enough: look for a verification (e.g. a count query, health check, smoke test) that runs before the next phase. Then read the rollback against the task: a rollback that drops a different object than the task created, or that resets a column other code has started writing, is a FAIL. | **Yes** (Standard/Deep) |

---

## Calibration

- Only FAIL blocking items when the issue would cause real implementation problems.
- A missing `[Existing]` label is blocking (the implementer might create a file that already exists).
- A missing `[parallel]` annotation is non-blocking (just slower execution).
- If the plan is Lite mode, B5 is N/A (Lite plans have no fenced code blocks), and SB items are not run.
- If the plan declares Degraded mode, B2 labels should all be `[Speculative]` — verify they are. Degraded mode does not lower risk: B7 still applies.

## Status Rule

**Issues Found** when any Blocking item (B1–B7) FAILs, or — for a Standard or Deep plan — when SB1, SB3, SB4 or SB6 FAILs. Otherwise **Approved**.

---

## Review Output Format

```
## Plan Review

**Status:** Approved | Issues Found

**Blocking Issues (if any):**
- [B# or SB#]: [specific issue] — [why it matters for execution]

**Non-Blocking Notes:**
- [N# or SB#]: [observation] — [suggestion]

**Scorecard:** B: _/7 | N: _/5 | SB: _/6
**Overall:** PASS | FAIL
```
