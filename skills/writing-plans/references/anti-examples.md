# Anti-Examples — Plans You Must NOT Produce

Each entry shows a BAD pattern and its GOOD replacement. If your plan matches a BAD pattern, fix it before proceeding.

## 1. Path Fabrication

```
BAD:  Modify: `src/auth/handler.go:45-67`  ← line numbers without reading the file
GOOD: Modify: `src/auth/handler.go` [Existing] — update validateToken function
```

Why: Line numbers change constantly. Fabricated paths cause implementers to waste time searching.

## 2. Complete Implementation Code

```
BAD:  (50 lines of full function implementation in plan)
GOOD: [interface] func ValidateToken(ctx context.Context, token string) (*Claims, error)
      [test-assertion] require.NoError(t, err); assert.Equal(t, expectedUserID, claims.UserID)
```

Why: Plan-time code hasn't been compiled or tested. It creates false confidence and usually needs rewriting.

## 3. Over-Decomposition

```
BAD:  20-line bugfix split into 8 tasks:
      Task 1: Read the file  Task 2: Understand the bug  Task 3: Write test
      Task 4: Run test  Task 5: Fix bug  Task 6: Run test  Task 7: Lint  Task 8: Commit

GOOD: 1 task, 5 steps: Write failing test → verify it fails → fix → verify pass → commit
```

Why: Overhead of task management exceeds the work itself. Use Lite mode for simple fixes.

## 4. Rigid TDD for Non-Code Changes

```
BAD:  docs-only change forced through "write failing test → implement → verify" cycle
GOOD: Lite mode checklist: rename `--old-flag` in `README.md`, `docs/cli.md` and `docs/install.md`
      → Run: `grep -rn -e '--old-flag' README.md docs/` (expected: no match) → commit
```

Why: Not all changes have testable behavior. Docs, config, and CI changes need verification, not TDD.

## 5. Forced Sequential on Independent Tasks

```
BAD:  Task 1 → Task 2 → Task 3 → Task 4 → Task 5  (all sequential)
      where Tasks 1,2,3 touch different files with no shared state

GOOD: Tasks 1,2,3 [parallel] → Task 4 [depends: 1,2] → Task 5 [depends: 3,4]
```

Why: Sequential ordering wastes execution time and obscures actual dependencies.

## 6. Vague Verification

```
BAD:  "Check that it works"  /  "Verify the implementation"
GOOD: Run: `go test ./pkg/auth/... -v -run TestValidateToken`
      Expected: PASS, 3 test cases
```

Why: Without a concrete command, the implementer can't objectively verify success.

## 7. Framework Assumption

```
BAD:  "Write tests using Jest" ← without checking what the project actually uses
GOOD: [After discovery] "Project uses Vitest (detected from package.json). Write tests using Vitest."
```

Why: Framework mismatch causes failed imports and wasted debugging time.

## 8. Missing Rollback on Risky Changes

```
BAD:  Migration plan for adding NOT NULL column with no rollback steps
GOOD: Phase 1: Add nullable column → Phase 2: Backfill in batches
      → Phase 3: CHECK (col IS NOT NULL) NOT VALID, VALIDATE CONSTRAINT, then SET NOT NULL
      Rollback: DROP COLUMN (Phase 1); stop the job, never NULL the column back out (Phase 2);
      DROP NOT NULL (Phase 3)
```

`NOT VALID` alone is not the end state: until `VALIDATE CONSTRAINT` runs, existing rows are
unchecked. PostgreSQL facts behind this: `plan-templates/migration.md` § Engine Facts.

Why: Medium/High risk changes without rollback leave production exposed if something goes wrong.

## 9. Ignored Save Convention

```
BAD:  "Save plan to docs/superpowers/plans/..."  ← while CLAUDE.md says "write plan to tasks/todo.md"
GOOD: project instructions → `plansDirectory` setting → docs/plans/ → project root
      (SKILL.md § Plan Save Location)
```

Why: Projects state their conventions in prose instructions, not in a fixed key. A plan saved where
nobody looks is a plan nobody follows.

## 10. Planning Against Vague Requirements

```
BAD:  User says "optimize the auth module" → plan immediately written with 8 tasks
      covering token caching, connection pooling, query optimization, and session cleanup

GOOD: "Before planning, I'd like to clarify: are you targeting latency reduction,
      memory usage, or code maintainability? And which part of auth — token validation,
      session management, or the OAuth flow?"
```

Why: Plans built on assumptions get rewritten. A 2-minute clarification prevents a 20-minute replan.