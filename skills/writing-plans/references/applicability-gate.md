# Applicability Gate — When to Write a Plan

Load this file when unsure whether a task needs a formal plan, or when the mode must change during
execution. SKILL.md Gate 2 holds the decision table; this file adds the edge cases. The rule is the
same in both places: **take the highest mode that any matching signal gives** (SKIP < Lite <
Standard < Deep).

## Decision Tree

```
Task received — walk every branch, keep the highest mode reached
│
├─ Single file, <30 lines, no cross-module deps? ──→ SKIP (execute directly)
├─ Docs/config/README only, no logic? ──→ SKIP, or Lite checklist if several files must agree
├─ Under ~200 lines in one or two modules? ──→ Lite
├─ Three or more modules (even if it "looks small"), or 200-800 lines? ──→ Standard
├─ Touches auth/authz, payment, schema or stored data, public API, concurrency,
│  or infrastructure (SKILL.md Gate 4 areas)? ──→ Standard at least, at any size
├─ Existing data must be backfilled, constrained or converted? ──→ Deep
├─ Crosses module boundaries as an architecture change, or >800 lines? ──→ Deep
└─ Cannot estimate the size at all, and no risk area matched? ──→ Lite, upgrade as below
```

A purely additive schema change (a new table, a nullable column nothing reads yet) is Standard.
It becomes Deep once rows that already exist must be rewritten, validated against a new constraint,
or converted to a new type.

## Estimating Size Before Code Exists

Line counts in Gate 2 and Gate 4 are estimates. Make them from evidence you can collect now:

1. List the files you expect to touch (Gate 3 discovery gives you the real ones).
2. Mark which modules or packages they belong to.
3. Estimate per file from the nearest existing example: Read a comparable file (a sibling
   handler, a similar test) and use its size, rather than a number from memory.

When the estimate straddles a boundary, take the higher mode. File and module counts are more
reliable than line counts: three or more packages is Standard regardless of the line estimate.

## Complexity Signals by Language

| Signal | Go | TypeScript/Node | Python |
|---|---|---|---|
| Multi-package change | ≥3 `internal/` packages | ≥3 workspace packages | ≥3 modules with distinct `__init__.py` |
| Test framework diversity | `_test.go` + integration tags | Jest + Playwright + Storybook | pytest + fixtures + conftest layers |
| Build complexity | Makefile with ≥5 targets | nx/turbo monorepo | tox/nox matrix |

## "Looks Small But Isn't" Signals

These tasks LOOK like they should be Lite but require Standard or Deep:

1. **Import chain depth**: changing a shared utility used by ≥5 consumers
2. **Schema + code**: any database migration paired with application code
3. **API + client**: server endpoint change that requires client SDK update
4. **Auth boundary**: any change touching authentication or authorization paths
5. **CI pipeline**: changes that alter what gates run or how artifacts are built

Dependency upgrades are sized like any other change: a patch bump with no code change is SKIP or
Lite; a major version with API breaks is Standard or Deep by the files it forces you to touch.

## Team Size Adjustment

| Context | Default Bias |
|---|---|
| Solo developer, own repo | Lite unless complexity signals fire |
| Team feature, shared repo | Standard minimum for shared understanding |
| Cross-team dependency | Deep with explicit interface contracts |

## Upgrade Protocol

This is the only copy of the upgrade rule; `plan-update-protocol.md` points here.

| From → To | Upgrade when any of these appears |
|---|---|
| Lite → Standard | the checklist grows past 15 lines; the change touches ≥3 files across different modules; a Gate 4 risk area turns up |
| Standard → Deep | existing data must be backfilled, constrained or converted; a phased rollout or a dependency graph is needed to order the work; the estimate passes 800 lines |

Announce: "Upgrading plan from [old mode] to [new mode] — [specific reason]". Then write the parts
the new mode requires (a saved plan document for Standard; dependency graph and per-phase rollback
for Deep) before continuing.
