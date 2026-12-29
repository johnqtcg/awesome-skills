---
title: mysql-migration skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# mysql-migration Skill Design Rationale

`mysql-migration` is a MySQL schema migration safety reviewer and DDL generator. Its core idea is: **MySQL DDL locking behavior is version-dependent and operation-dependent in ways that are non-obvious, and the consequences of getting it wrong are severe**. When a DDL statement has to wait for a lock on a busy table, every later query on that table waits behind it, so a change that looked safe can take the whole service down. The skill exists to prevent that.

## 1. Definition

`mysql-migration` is a structured MySQL DDL safety review skill. It first collects context (version, row count, topology), then selects review depth and operating mode, then applies a DDL safety checklist item by item and gives every statement a risk band, and finally produces output via the §9 Output Contract — with Context Gate, Depth & Mode, Risk Assessment Table, Execution Plan, Migration SQL, Validation SQL, Rollback Plan, Post-Deploy Checks, and Uncovered Risks always present. It also ships a checker script for questions that can be answered from the SQL text and the server version alone (section 11).

## 2. Background and Problems

MySQL DDL safety has a specific set of failure patterns. The skill is built around these:

| Failure mode | Consequence |
|--------------|-------------|
| Wrong algorithm — COPY when INPLACE was viable | Writes are blocked for the whole table copy: minutes to hours on large tables |
| Algorithm or lock clause that the server version does not support | The statement is rejected when it runs, for example `ALGORITHM=INSTANT` on 5.7 |
| Batched ALTER with mixed algorithms | INSTANT-eligible ADD COLUMN gets silently downgraded to COPY because it was batched with a type change |
| No session guard (`lock_wait_timeout` is not set before the DDL) | Stalled DDL queues indefinitely, cascading into connection pool exhaustion; INSTANT is not exempt |
| NOT NULL on column with existing NULLs | ALTER fails; the existing rows have to be backfilled and checked first |
| `MODIFY` that states only the changed attribute | The whole column definition is replaced, so an unstated `DEFAULT`, `COMMENT`, `UNSIGNED` or `NOT NULL` is lost without an error |
| Backfill before the application writes both columns | Rows updated in between keep stale copies, and `NOT NULL` cannot detect them (section 10) |
| gh-ost without dry-run | Migration starts on production table without validating the ALTER syntax, connectivity, binlog format, or unique-key requirement |

The skill addresses these systematically. It is not solving "nobody knows SQL" — it is solving the gap between "I know what I want to do" and "I know exactly which algorithm will execute and whether it requires tools."

## 3. Why Four Mandatory Gates?

Gate 2 (mode: review/generate/plan) and Gate 4 (completeness check) exist to bound scope and prevent incomplete output. The critical design decisions are around Gates 1 and 3.

**Gate 1 (Context Collection)** addresses advice given without knowing version and row count. The skill collects version, storage engine, row count, table size, traffic, replication topology, maintenance window and migration framework before giving advice. When it recommends gh-ost or pt-osc, it also asks for the tool version, because some flags exist only from a certain release. The MySQL version must be exact (`8.0.28`, not "8.x"), because INSTANT support changes between patch releases. When items are missing, it doesn't refuse to help — it records the assumption (for example 5.7, source-replica, no maintenance window) and proceeds. This is the degradation model — graceful fallback, not silence. It stops only when the target cannot be identified as MySQL, or when the server is MariaDB, whose online-DDL rules differ.

**Gate 3 (Risk Classification)** scores every statement on five axes: concurrency, work volume, write pressure, replication and reversibility. Row count alone does not decide the risk: a 1M-row table at 20k QPS is more dangerous than a 50M-row archive nobody writes to. The statement gets the highest band that any axis reaches; scores are not averaged. Two axes at WARN also make it UNSAFE, unless the review names the one it mitigated.

The gate also adds a hard stop: any UNSAFE item without a mitigation plan blocks the output. The mitigation is gh-ost, pt-osc or a phased plan, together with a staged rollout and a reversal path rehearsed on a replica. The mitigation must be present before the output is complete.

## 4. The Algorithm Matrix as External Reference

The DDL algorithm matrix is in `references/ddl-algorithm-matrix.md`, not inline in SKILL.md. This was a deliberate design choice. Standard and Deep reviews load it; a Lite review covers only a few additive statements and loads no reference. A type change, a new `NOT NULL`, a primary-key, foreign-key, character-set or partition change, a backfill, or a column rename or removal always requires at least Standard, so none of these is reviewed without the matrix.

The matrix is large (one row per operation, covering MySQL 5.7, 8.0 and 8.4, with notes). Inlining it would make SKILL.md too long to reason about quickly. More importantly, the algorithm is a **lookup table**, not reasoning logic — it tells you what the server will do, but the skill's job is to decide what you should do and why. Separating them keeps SKILL.md focused on process (when to look things up and what to do with the result) while the reference stays focused on facts. SKILL.md repeats only the few facts that are most often wrong, such as the patch releases where INSTANT support begins.

The answer has to be looked up because memory is unreliable here. In the April 2026 evaluation, the model without the skill said that adding a nullable JSON column on MySQL 5.7 could run as an instant metadata operation in some versions. MySQL 5.7 has no INSTANT algorithm at all.

The lookup only helps if the table is right. Every row is copied from the official *InnoDB Online DDL Operations* tables, the file records the source URLs and the date of the check, and a test fails when one of the audited rows is changed. That test was added after an audit in August 2026 found several rows that disagreed with the manual while all tests passed; those tests only checked that certain phrases appeared in the documents. A wrong row does harm in both directions: if it allows too much, the server rejects the statement, and if it allows too little, a safe change goes through gh-ost for nothing.

The skill also states which versions its answers cover. 5.7, 8.0 and 8.4 were checked against their own manuals. For 8.1–8.3 and 9.x the skill applies the 8.4 rules and says that this is an assumption; anything older than 5.7 or newer than 9.x is reported as unverified. An identical matrix is not enough to call a version verified: 9.x has the same online-DDL matrix as 8.4, yet 9.1.0 raised the limit on INSTANT row versions from 64 to 255.

The matrix also limits the rule that every `ALTER TABLE` must name its algorithm. On 5.7, most partition clauses accept only `ALGORITHM=DEFAULT, LOCK=DEFAULT`, so writing `INPLACE` makes the statement fail.

The same logic applies to `large-table-migration.md`: gh-ost and pt-osc command templates, the choice between the two tools, backfill code, and recovery steps are loaded on demand (Deep depth or >10M rows) rather than always present. Its gh-ost template deliberately leaves out the flags that drop old tables, because the table left by an earlier run is often the only copy of the data from before the migration.

## 5. Degradation Mode Design

The typical case looks like this: the engineer knows the target schema change but doesn't know the current table size or exact MySQL version, for example because someone shared a migration file without that context.

The skill defines four operating modes and maps each to a set of capabilities and constraints. Full means that version, size, traffic and replicas are known. Degraded means that only version and size are known. Minimal means that there is nothing but the migration SQL, as in the case above. Planning means that there is no SQL yet. The key rules:

- **Never claim SAFE without evidence.** A risk axis without data counts as WARN, because an unmeasured table may still be a busy one. A review without a traffic figure therefore cannot reach SAFE overall. An axis that would be SAFE only under an assumption, such as an assumed version, counts as WARN too and is labeled "WARN (assumed — verify against production)."
- **Missing data does not make an axis UNSAFE either.** It counts as WARN wherever it occurs. Two WARN axes still make the whole statement UNSAFE, unless the review names the one it mitigated (section 3). Missing data has only this one rule because `SKILL.md` once described missing context in three places, and the same file without context could be judged SAFE, WARN or UNSAFE.
- **Assume 5.7 (most restrictive) when version is unknown.** This prevents INSTANT recommendations that only work on 8.0.12+.
- **Name the mode explicitly.** The scorecard ends with a `Data basis` line: full context, degraded, minimal or planning. It sets the reader's expectations for the entire output — without full context, every conclusion is conditional.

The April 2026 evaluation included one review in which version and row count were unknown. With and without the skill, the response refused to call the migration safe without conditions. The response with the skill also declared its mode, used 5.7 as its only baseline, and listed the unknowns in the Uncovered Risks table. The response without it recorded them only as follow-up items. The skill measured there was an earlier version, which had neither the five risk axes nor the rule that missing data counts as WARN.

## 6. The 255-Byte Boundary Trap (utf8mb4 VARCHAR Extension)

One specific edge case is hard enough to be worth naming in the rationale: VARCHAR extension across the 255-byte storage boundary under utf8mb4.

MySQL stores the length prefix of VARCHAR differently depending on byte size:
- ≤ 255 bytes: 1-byte length prefix
- > 255 bytes: 2-byte length prefix

With utf8mb4 (max 4 bytes/char): VARCHAR(60) = 240 bytes (≤255, 1-byte prefix), VARCHAR(100) = 400 bytes (>255, 2-byte prefix). Crossing this boundary requires COPY algorithm, because the length prefix grows from one byte to two. The smallest change that crosses it is VARCHAR(63) to VARCHAR(64), which looks like adding a single character. An extension that stays on one side of the boundary can run as INPLACE with `LOCK=NONE`, but VARCHAR extension is never INSTANT, on any version. The boundary catches engineers who apply the rule "VARCHAR extension is fast" without considering the encoding-specific byte threshold.

The skill encodes this in the DDL algorithm matrix, in checklist item 5.1.1, in anti-example AE-15 and in the checker script. The script can only warn about the boundary (`MM010`), and only when the statement names the character set. The statement shows the new width but not the old one, so the reviewer has to compare it with `SHOW CREATE TABLE`. In the April 2026 evaluation, the model without the skill found this boundary on its own, with the exact byte calculation. The skill still makes the lookup a fixed step, because an algorithm choice should come from the version matrix, not from memory.

## 7. The §9 Output Contract

The Output Contract is the skill's completeness gate. All nine sections are required; one that does not apply says `N/A` with a reason. The sections below each prevent a specific failure:

| Section | Failure it prevents |
|---------|---------------------|
| §9.1 Context Gate | Advice given without stated assumptions — no way to verify correctness later |
| §9.3 Risk Assessment Table | Per-operation risk not explicitly labeled — reviewer cannot scan for UNSAFE |
| §9.4 Execution Plan | "Just run ALTER" without phases — no separation of INPLACE-safe from COPY-required ops |
| §9.5 Migration SQL with guards | Session guards absent — DDL queues indefinitely under MDL contention |
| §9.6 Validation SQL | Old and new data never compared — stale copies reach readers (section 10) |
| §9.7 Rollback Plan | No rollback — irreversible changes made without documented recovery path |
| §9.9 Uncovered Risks | Known unknowns invisible — reviewer assumes completeness when context is missing |

Section §9.7 does not accept a rollback that cannot work. Every MySQL DDL statement commits implicitly, so a `ROLLBACK` afterwards does nothing. The plan therefore names one of five paths for each phase: abort before cut-over, compensating DDL, application revert, roll forward, or restore from backup. An `ADD COLUMN` offered as the rollback of a `DROP COLUMN` is ruled out, because it recreates an empty column and reads as if the data had been recovered.

Section §9.9 (Uncovered Risks) has a special rule: it can never be empty. Even when most of the context is given, something stays unknown. In the April 2026 evaluation, the review that had the version, row count and topology still listed the current nullability of a column being changed and the active QPS as open. Forcing it to exist keeps the output honest about the limits of what a static review can determine.

**Scorecard** (appended after §9.9): The 12-point scoring structure (Critical 3/Standard 5/Hygiene 4) serves as the review's bottom-line verdict. It converts the narrative analysis into a binary pass/fail that can be enforced at code review time. The total alone does not decide the verdict: a PASS needs all Critical items, at least four of the five Standard items and at least three of the four Hygiene items, and any Critical failure fails the whole review.

## 8. Comparison with Common Alternatives

The ratings are a judgment, not a measurement. The "Generic model without skill" column follows the April 2026 evaluation: three scenarios, each run once with an earlier version of the skill and once without it.

| Dimension | `mysql-migration` skill | Generic model without skill | Generic static linter |
|-----------|------------------------|---------------------------|-------------------------------|
| DDL algorithm accuracy | Strong (matrix + checklist + checker script) | Medium (mostly correct, wrong about INSTANT on 5.7) | Weak (schema-only, no version awareness) |
| Large-table detection | Strong (recommends a tool when the change rebuilds a table above ~10M rows or ~10GB) | Strong (recommended gh-ost for an 80M-row table) | Weak |
| Degradation mode | Strong (named, explicit) | Medium (conditional wording, mode not formally declared) | Not applicable |
| Session guard enforcement | Strong (Critical checklist item) | Weak (not always checked) | Not applicable |
| Output structure | Strong (§9 contract) | Weak (varies by request) | Structured but narrow |
| Rollback planning | Strong (per-phase) | Medium (per-phase for the large table, incomplete in the standard review) | Not applicable |
| False claim prevention | Strong (never SAFE without evidence) | Medium | Not applicable |

In that evaluation, the gap was mainly in output structure, degradation handling and completeness, not in MySQL knowledge.

## 9. Design Decisions Not Taken

**No trigger accuracy metric**: The skill's description says to use it whenever MySQL schema changes are written, reviewed or planned, even for a "simple" `ADD COLUMN`, because lock behavior depends on version and operation. The evaluation measured the quality of the output, not how reliably that description activates the skill. Gate 2 covers the opposite case: a request that is not about a migration is stopped and redirected.

**Not a single-tool skill**: When both tools can do the job, gh-ost is the default because it adds no triggers to the source table, throttles on replica lag and server load, and lets the operator choose the moment of the cut-over. gh-ost supports no foreign keys in either direction, so a table that has one, or a change that adds one, goes to pt-osc. So does a server whose binlog format is not ROW. A table that already has triggers can stay with gh-ost from version 1.1.8 on, through `--include-triggers`; otherwise it goes to pt-osc with `--preserve-triggers`, which does not allow the old table to be kept. The skill never drops triggers just to make a tool run. A change that the server can run as INSTANT needs neither tool. When pt-osc adds a foreign key, child rows without a parent row are by default left out of the new table without an error, so the skill first requires a query that proves there are none. The skill doesn't lock engineers into one tool.

**Not a one-file-per-skill structure**: A test keeps `SKILL.md` within a line budget, and references are loaded on demand. Correctness rules that every depth needs stay in `SKILL.md` even if the budget has to be raised for them, because a Lite review loads no reference and would never see them. The skill body is the reasoning logic, the references are the lookup tables.

## 10. Phase Order: Dual-Write Before Backfill

The skill splits a non-trivial migration into five phases:

1. add nullable columns and new indexes
2. release application code that writes both the old and the new schema
3. backfill the rows written before that release, then check that old and new agree
4. move reads to the new schema, then add constraints
5. in a separate release, stop writing the old schema and drop the old columns

The order of phases 2 and 3 matters most. If the backfill ran first, a row that the old code updates before the release would keep a stale copy in the new column. The backfill only selects rows where the new column is NULL, so it would never return to that row. The `NOT NULL` constraint in phase 4 would not notice either, because the value is wrong, not missing.

The skill therefore sets two conditions. The backfill starts only when dual-write is live everywhere. Before anything reads the new schema, a query that compares old and new on every row must return 0. The query uses `<=>`, so a NULL on only one side counts as a difference.

Every phase also has to state its pre-condition, SQL, validation, rollback and go/no-go criteria.

## 11. What the Scripts Check, and What They Cannot

Tests that compare the documents with each other cannot find a statement that is consistent and wrong. That is how the wrong matrix rows in section 4 went unnoticed, and the same audit found a test example, labeled as good practice, whose gh-ost command combined a replica host with `--allow-on-master`, a flag that is only for connecting to the master. Each script below answers a question that such tests cannot:

| Script | Question it answers | Limits |
|--------|---------------------|--------|
| `lint_migration.py` | Would this server version reject the statement? Does it ask for `LOCK=NONE` on an operation that blocks writes? Is there a way to recover? | Reads statements only, not the current schema, table size or traffic. A statement that openly uses `LOCK=SHARED`, or `ALGORITHM=COPY` without `LOCK=NONE`, blocks writes, but it is not reported |
| `verify_against_server.sh`, `verify_matrix.sh` | Does a real server accept and reject what the matrix says? | Needs a disposable MySQL instance; tries representative statements, not every row |
| `mutation_sweep.py` | Do the tests fail when a known defect is put back? | Covers only the defects in its list |
| `run_model_eval.py` | Does the skill change what a model produces? | Needs a model; sees only what fixed patterns and the checker can detect |

`lint_migration.py` is run on the migration under review. The others are optional and serve the maintenance of the skill itself.

The checker handles questions that depend only on the statement and the server version, such as the version limits of INSTANT, `LOCK=NONE` on an operation that blocks writes, or a gh-ost flag used the wrong way. Its result is evidence for the review and does not replace it. For example, it cannot tell whether a `MODIFY` changes the type or only the nullability, because that depends on the current column definition. A type change written with `ALGORITHM=INPLACE, LOCK=NONE` is therefore not reported, although the server would reject it. A clean run means that no problem it knows was found, not that the migration is safe.

When the checker cannot read a file, or is not certain which rules the target version follows, it says so instead of reporting a clean result. A version that was not checked against its own manual, or that has no patch number, produces a warning. Liquibase XML, YAML and JSON changelogs and migrations written in Go, Java or Python are reported as not read. A MariaDB version string is refused. With `--fail-on warning`, these warnings fail the run.

The server check is the only one that can prove the matrix wrong. It tests both directions: a statement that the matrix lists as rejected but the server accepts also counts as an error. It can also settle an open question: the 8.0 manual says in one place that `CONVERT TO CHARACTER SET` can run in place and in another that it must use COPY. Until then the skill follows the online-DDL table, states the contradiction and gives a fallback. The script creates and drops a schema, so it runs only after the operator has declared the instance disposable.

The model evaluation does not use a model as the grader, so the same responses always get the same score. It fails when a response written with the skill contains SQL that the checker rates critical, even if the response without the skill is just as bad.

`scripts/tests/COVERAGE.md` records what has not been done yet: neither the server check nor the model evaluation has been run. The matrix therefore still rests on the manual, and the April 2026 evaluation of an earlier version is the only measurement of what the skill changes.