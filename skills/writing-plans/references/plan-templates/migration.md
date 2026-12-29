# Migration Plan Template

**Trigger signals:** schema change, data backfill, new constraint on existing rows, column type
change, moving data between stores. Dependency upgrades are not migrations: size them with Gate 2.

**Default mode:** Deep when existing data must be backfilled, constrained or converted; Standard
for every other schema change, such as a new table, a nullable column nothing reads yet or a dropped column. Same rule as SKILL.md
Gate 2 and `applicability-gate.md`.

**Risk:** High — schema and stored data are a Gate 4 risk area at any size.

## Required Sections

1. **Pre-migration validation** — current state checks, data integrity baseline
2. **Phased execution** — additive → write path → backfill → constraint → cleanup; never one
   statement that adds a column and constrains existing rows at once
3. **Rollback per phase** — each phase independently reversible. A rollback must undo exactly
   what its phase added, and must not destroy data written since (see Task 3 below)
4. **Validation checkpoints** — a query or command per phase, run before the next phase starts
5. **Lock/downtime analysis** — which statements take which lock, for how long, and under what
   `lock_timeout`

For a Standard (purely additive) migration, sections 1 and 2 shrink to the single additive phase;
sections 3-5 still apply.

## Engine Facts the Skeleton Relies On (PostgreSQL)

Checked against the PostgreSQL `ALTER TABLE` reference (`doc/src/sgml/ref/alter_table.sgml` on
the REL_10, REL_11, REL_12, REL_17 and REL_18 branches, 2026-12-15):

- **Every `ALTER TABLE` form takes ACCESS EXCLUSIVE unless the docs note otherwise** — including a
  nullable `ADD COLUMN`. It blocks reads and writes while it waits for the lock and while it holds
  it, so run DDL under a short `lock_timeout` and retry on timeout.
- **`ADD COLUMN` with a non-volatile `DEFAULT` does not rewrite the table** (PostgreSQL 11+: the
  value is stored in the catalog). A volatile default such as `clock_timestamp()` does rewrite.
- **`SET NOT NULL` scans the whole table under ACCESS EXCLUSIVE**, unless a valid
  `CHECK (col IS NOT NULL)` already proves there are no NULLs (PostgreSQL 12+: the scan is
  skipped). `SET NOT NULL` has no `NOT VALID` option. Up to 17, `NOT VALID` exists only for CHECK
  and foreign-key constraints; 18 adds `ADD CONSTRAINT … NOT NULL col NOT VALID`.
- **`VALIDATE CONSTRAINT` takes SHARE UPDATE EXCLUSIVE** — reads and writes continue while it scans.

Other engines differ (MySQL online DDL, Oracle, MongoDB). Check that engine's documentation, or a
migration skill for it if one is installed, before reusing these statements.

## Skeleton (Deep, PostgreSQL)

```markdown
# [Migration Name] Implementation Plan

**Goal:** [One sentence]
**Mode:** Deep
**Risk:** High
**Lock/downtime:** Tasks 1 and 4 take ACCESS EXCLUSIVE briefly, each under `SET lock_timeout = '3s'` with retry; Task 4's VALIDATE scans under SHARE UPDATE EXCLUSIVE; Task 3 takes row locks only, one batch at a time.

**Dependency Graph:**
Task 1 [blocks: 2] → Task 2 [blocks: 3] → Task 3 [blocks: 4] (strictly sequential)

### Task 1: Add nullable column
  Migration: `ALTER TABLE X ADD COLUMN Y <type>;`
  Validation: `SELECT count(*) FROM information_schema.columns WHERE table_name = 'X' AND column_name = 'Y';` → 1
  Rollback: `ALTER TABLE X DROP COLUMN Y;`

### Task 2: Deploy code that writes Y on every insert and update
  Validation: `<integration test command>` — new rows carry Y
  Rollback: revert the deploy (Y is nullable and nothing reads it yet)

### Task 3: Backfill existing rows in batches
  Batch size: N rows per transaction, pause between batches.
  Validation: `SELECT count(*) FROM X WHERE Y IS NULL;` → must reach 0
  Rollback: stop the job. Do NOT reset Y to NULL: rows written by the Task 2 code carry real values and would be lost, while backfilled values are harmless as long as Y is nullable.

### Task 4: Enforce NOT NULL without a long lock
  Migration:
    `ALTER TABLE X ADD CONSTRAINT X_Y_not_null CHECK (Y IS NOT NULL) NOT VALID;`
    `ALTER TABLE X VALIDATE CONSTRAINT X_Y_not_null;`
    `ALTER TABLE X ALTER COLUMN Y SET NOT NULL;` — scan skipped, the valid CHECK proves it
    `ALTER TABLE X DROP CONSTRAINT X_Y_not_null;`
  Validation: `SELECT attnotnull FROM pg_attribute WHERE attrelid = 'X'::regclass AND attname = 'Y';` → t
  Rollback: `ALTER TABLE X ALTER COLUMN Y DROP NOT NULL;` and, if the task stopped midway, `ALTER TABLE X DROP CONSTRAINT IF EXISTS X_Y_not_null;`
```
