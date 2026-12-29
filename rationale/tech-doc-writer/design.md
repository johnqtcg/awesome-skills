---
title: tech-doc-writer skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# tech-doc-writer Skill Design Rationale

`tech-doc-writer` is a technical-writing framework for drafting, reviewing, and improving engineering documentation. Its core idea is: **the goal of high-quality technical documentation is to let the target reader independently understand, execute, troubleshoot, look up, or decide without needing to ask someone else; therefore the writing process must first classify document type and reader goal, then determine structure, depth, verification style, degradation behavior, and maintenance rules, instead of treating all documents as the same Markdown output.** That is why the skill turns Repo Context Scan, Type and Audience Classification, Quality Scorecard, Degradation Strategy, Metadata, Anti-Staleness, and Output Contract into one fixed workflow. The scorecard items that a script can decide are checked by a bundled linter, `scripts/lint_doc.py`; the others are judged by reading the document.

## 1. Definition

`tech-doc-writer` is used for:

- writing, reviewing, and improving engineering documents,
- covering concept, task/runbook, reference, troubleshooting, and design/RFC/ADR document types,
- deciding structure and depth from reader goals and audience knowledge,
- enforcing quality gates for metadata, conclusion-first writing, executability, rollback, and terminology consistency,
- and degrading honestly when information is insufficient instead of fabricating content.

It has three modes: Write produces a new document and goes through every phase, Review reports findings on an existing document, and Improve changes only what the scorecard flags.

Its output is not just document prose. It also includes:

- mode,
- resolution (the step that settled any ambiguity, see 4.6),
- degradation level,
- doc_type,
- audience,
- scorecard,
- files,
- maintenance,
- assumptions.

From a design perspective, it is closer to a technical-documentation governance framework than to a generic prompt for polishing documents.

## 2. Background and Problems

The main problem this skill addresses is not that models cannot write technical documents. It is that documentation work naturally drifts toward several high-risk distortions:

- the document looks complete, but the target reader still cannot act independently,
- the content reads like an information dump with no clear document type or usage mode,
- the document is readable in the short term but rots quickly afterward.

Without an explicit process, the most common failures cluster into nine categories:

| Problem | Typical consequence |
|---------|---------------------|
| Document type is not classified first | runbooks read like tutorials, troubleshooting docs read like concept explainers, design docs omit alternatives |
| Audience is not analyzed first | the depth is wrong for both beginners and experts |
| No conclusion first | readers spend too long before learning what to do or what the root cause is |
| No structured metadata | ownership, status, and version scope cannot be tracked |
| Commands are not executable or have no expected output | the runbook looks usable but cannot be verified |
| Unverified commands look the same as verified ones | readers follow a command that nobody ran or traced to a source |
| Fix steps exist without rollback or failure paths | readers have no safe exit during failure |
| Terminology drifts and titles are generic | documents become hard to search, maintain, and interpret |
| No maintenance triggers exist | stale docs continue misleading readers |

The design logic of `tech-doc-writer` is to make "what kind of document is this, who is it for, what does the reader need to do, which facts must be verified, which gaps require degradation, and when must this document be updated?" explicit before writing or review is allowed to proceed.

## 3. Comparison with Common Alternatives

It helps to compare it with a few common alternatives:

| Dimension | `tech-doc-writer` skill | Asking a model to "write a technical doc" | Manual experience-driven documentation |
|-----------|-------------------------|-------------------------------------------|---------------------------------------|
| Document-type routing | Strong | Weak | Medium |
| Audience modeling | Strong | Medium | Medium |
| Conclusion-first discipline | Strong | Weak | Medium |
| Executability and verification | Strong | Medium | Medium |
| Metadata and version labeling | Strong | Weak | Weak |
| Honest degradation / unverified marking | Strong | Weak | Weak |
| Anti-staleness mechanism | Strong | Weak | Weak |
| Script checks on the finished document | Strong | Weak | Depends on the team's tools |
| Structured delivery | Strong | Weak | Weak |

Its value is not only that the document is better written. Its value is that it turns engineering documentation from one-off prose production into a verifiable, maintainable, and reviewable delivery process.

## 4. Core Design Rationale

### 4.1 Repo Context Scan Comes First

The skill has four gates that run in order: Gate 0 Execution Integrity, Gate 1 Repo Context Scan, Gate 2 Classify Type and Audience, and Gate 3 Quality Scorecard. Gate 0 sets rules for everything the skill writes and has no workflow step of its own, so the first step is the scan.

Before real writing begins, `tech-doc-writer` requires a quick scan of:

- `docs/`,
- `CONTRIBUTING.md`,
- `.markdownlint.json`,
- `.vale.ini`,
- `.techdocrc.json`.

This matters because technical documents are not standalone essays; they live inside a repository. Existing conventions for tone, structure, folder layout, and linting often matter more than the skill's own defaults. By making this Gate 1, the skill explicitly acknowledges that documentation consistency should serve the repository first, not an abstract writing ideal.

The skill does not only follow a local convention; it also records it. If a repository keeps metadata at the foot of the page, writes `maintainer:` instead of `owner:`, or uses other status values, the skill declares this in `.techdocrc.json`, and the linter then enforces the repository's schema. Without that file, Gate 1 would accept the local convention, and the linter run at the end would then report every local field as missing. If the repository's own conventions conflict with each other, the skill stops and asks which one to follow.

The March 2026 evaluation showed no measurable assertion delta here, because the base model already scans repositories well. The gate still acts as an important engineering safeguard against "good-looking but repo-inconsistent" documentation drift.

### 4.2 It Classifies Document Type and Audience Before Writing

This skill forces the writer to identify:

- the document type,
- who the reader is,
- what the reader must do,
- what the reader already knows.

It also maps documents into:

- concept,
- task,
- reference,
- troubleshooting,
- design.

This is the structural axis of the skill because one of the most common documentation failures is not missing content, but writing the wrong shape of document. For example:

- a task doc without prerequisites, expected output, or rollback,
- a troubleshooting doc that buries root cause behind background explanation,
- a design doc that says what was chosen but not why alternatives were rejected.

The March 2026 evaluation supports this directly: with-skill consistently chose the right structure across task, troubleshooting, and review scenarios, while without-skill produced acceptable but more ad hoc structures that depended more on improvisation.

A request can map to more than one type. When one reader goal clearly carries the document, the skill writes that type and cross-links the rest, so a runbook may open with a short explanation without becoming a concept doc. Only when two purposes are equally important, and splitting them into two documents would break either one, does the skill stop and ask. A minor second purpose therefore does not trigger an unnecessary question.

### 4.3 Audience Analysis Is a Mandatory Part of Gate 2

`tech-doc-writer` does not stop at "what type of document is this?" The same gate also requires:

1. who the reader is,
2. what the reader must accomplish,
3. what the reader already knows.

If audiences are mixed, it requires Funnel Structure:

- Executive Summary,
- Overview,
- Technical Detail,
- Appendix.

This is important because many engineering documents fail not on factual correctness, but on information layering. In mixed-audience documents, a flat stream of detail prevents leaders from reaching the conclusion quickly and prevents implementers from finding the deeper sections efficiently. The skill uses funnel structure to make "a reader can stop at the appropriate depth and still understand the document" an explicit rule.

When the request does not say who the reader is, the skill neither guesses nor asks right away. It follows the order set out in 4.6.

Audience Analysis created no measurable assertion delta in the March 2026 evaluation, because the base model already does this well, but it still functions as a prerequisite layer for writing the document correctly at all.

### 4.4 The Quality Scorecard Is the Core of the Skill

One of the skill's biggest design strengths is that it decomposes documentation quality into:

- Critical,
- Standard,
- Hygiene,

with some checks applying only to specific document types.

For example:

- task / troubleshooting docs must have copy-pasteable commands, each with a verification level (see 4.5), and expected output (Critical),
- all docs must have owner, last_updated, and status (Critical),
- task docs must contain Prerequisites and Rollback, or say that the procedure needs neither (Critical),
- the rollback of a task doc states when to use it (Standard),
- troubleshooting docs need prevention plus monitoring thresholds (Hygiene).

It matters which types a check covers. The rule that 80% of the information should sit in lists or tables suits reference, task, and troubleshooting docs, but it would harm a design doc, which has to carry its argument in prose.

A failed item has different consequences in each tier. One failed Critical item blocks delivery. Standard and Hygiene each need at least ⅔ of their applicable items, rounded up, and items that do not apply leave the denominator. The threshold is a ratio because the number of applicable items depends on the document type: a concept doc has only two applicable Standard items, so it could never reach a fixed threshold such as 4 of 6, however good it was. Prerequisites and Rollback appear in two tiers. Whether a task doc has them is Critical, because readers who find nothing there cannot tell whether the step is unnecessary or was forgotten. How good they are, for example whether the prerequisites name the permissions, is Standard.

The model does not choose the denominators itself. `lint_doc.py --scorecard` works them out from the document type, from the document itself, for example from whether it contains a diagram or names a product version, and from the repository's configuration: where metadata is not allowed, the items about metadata do not count. The result is reported with its arithmetic, such as `Standard: 2/2 applicable (4 N/A)`. The forward-eval grader calls the same function, so its denominators match the ones the tool prints. Review mode is the exception: its output is a list of findings, not a document, so the grader only checks that the denominator falls within a range.

This is crucial because it separates "the doc looks decent" from "the doc is actually deliverable." The March 2026 evaluation explicitly names YAML structured metadata as the largest single-category gap, and it attributes the deltas in SPA titles, expected output, rollback, and conclusion-first writing to this scorecard layer as well. That shows the skill's main increment is not stronger prose, but stronger execution of documentation quality checks.

### 4.5 Gate 0 Emphasizes Execution Integrity

`tech-doc-writer` explicitly says:

- do not write commands, configs, or parameters as repository facts unless verified,
- do not claim a command was runnable unless it was actually executed,
- mark uncertain content as `<!-- UNVERIFIED: ... -->`,
- give every command a verification level; an unlabelled command counts as V3.

The levels exist because the skill writes runbooks for tools it usually cannot run, such as `kubectl`, `docker`, or `terraform apply`. If "verified" had to mean "executed," most runbooks could never pass the Critical tier. The skill therefore asks two separate questions. The first is whether the command is written in a form the reader can use. That is required at every level: no unfilled placeholders, one logical command per block, expected output shown. The second is how the command is known to be right, and it has three possible answers:

| Level | Meaning | Requirement |
|---|---|---|
| **V1 executed** | The command was run, and the output shown is real | The user approved the run, or ran it and pasted the output |
| **V2 sourced** | The command was found in a file in the repository, such as a Makefile or a CI workflow | The file and line are cited; otherwise it counts as V3 |
| **V3 unverified** | Neither of the two | The `UNVERIFIED` marker says what could not be checked |

When a step really needs V1, for example because it is destructive, the skill asks the user to run it or to allow that one command. It must not quietly fall back to V3 and present the document as complete.

The skill also approves no command in advance: `allowed-tools` contains no `Bash` grant. A grant approves every command its pattern matches, flags included, and each grant the skill used to carry could also be used to write a file or run another program. Whether a command runs, the linter included, is decided by the user's own permission settings.

The same standard covers statements, not only commands. A hard rule requires claims to be backed by proof such as logs, metrics, or code, so a troubleshooting doc has to show evidence for its root cause instead of writing "it might be a network issue."

This is highly practical because the most dangerous documentation failure is not awkward phrasing, but presenting unverified content as authoritative fact. The `UNVERIFIED` marker makes uncertainty explicit and prevents polished-looking hallucinations from being mistaken for truth. The code-example comparison in the March 2026 evaluation supports the marker: the base model could already write solid code examples, but with-skill added the extra layer of unverified-content discipline that documentation needs. The three levels were added later, and no evaluation has measured them.

### 4.6 Degradation Separates the Resolution Order from the Delivery Level

The skill does not insist on pretending complete information exists. It splits one decision that
used to be muddled together into two: how a gap gets resolved, and what gets delivered.

**How ambiguity gets resolved — Retrieve → Ask → Assume**, a fixed sequence, each step running
only if the previous one failed:

| Step | Action |
|---|---|
| **R1 Retrieve** | Search the repo/doc corpus — existing docs' stated audience, README, `CONTRIBUTING`, ADRs, callers of the code being documented. One focused round. |
| **R2 Ask** | One consolidated question naming the specific missing facts. Asked once, not once per gap. |
| **R3 Assume** | Proceed on an explicit, labelled assumption. |

**What gets delivered — Level 1 Full / Level 2 Partial / Level 3 Scaffold.**

Level 1 is the complete document. Level 2 applies when only the audience is still unknown: the
document is written for the broadest reasonable audience, and a marker at the top says that this
audience is assumed. Level 3 applies when content is still missing: the reader gets section headings
with `<!-- TODO: ... -->` placeholders, plus a list of what was searched and not found.

The first decision determines most of the second. A gap closed by R1 or R2 leads to Level 1. An
assumption made in R3 leads to Level 2 when only the audience is unknown, and to Level 3 when
content is missing.

The important part is that these are two decisions, not one. An earlier version had a "Level 2.5:
Active Retrieval" wedged into the delivery scale, which conflated *how the skill decided* with
*what the reader receives* — retrieval is an action, not a deliverable, and a reader cannot be
handed "a Level 2.5". Worse, Gate 2 said "unclear audience → STOP and ASK" while the level table
said "audience uncertain → assume the broadest and continue", with no stated ordering: two runs
could legitimately do opposite things on identical input.

Retrieval-before-degrading survives as R1, and it is still the differentiator from a generic
writing prompt — technical-writing gaps are usually not "the information does not exist" but
"the information is in the repo and has not been retrieved yet." What changed is that R1 is now
a step in a state machine whose transitions are defined, `R3` requires a bounded definition of
"cannot ask" (pre-authorised, non-interactive, or already declined — never merely "the user has
not replied yet"), and every response must record which step resolved it. A `Level 2` claim with
no resolution line is an unproven degradation, and the forward-eval grader rejects it.

No evaluation has results for this part yet. The March 2026 one had no degradation scenario, and
the three scenarios reported for the live comparison of July 2026 (see 4.15) do not include the
two that were written for it.

### 4.7 It Enforces Conclusion First

Across document types, the skill emphasizes:

- the core conclusion belongs in the first paragraph,
- and troubleshooting docs especially must put root cause up front.

This is critical because engineering readers usually come with a task, not a desire for a slow reading experience. If the conclusion is buried, search and comprehension costs rise immediately. The deadlock-troubleshooting scenario in the March 2026 evaluation is the clearest example: with-skill began with the root cause; without-skill first explained what a deadlock is and only later arrived at the conclusion. Both were readable, but the cost of reaching the answer was very different.

### 4.8 Task and Troubleshooting Executability Is So Strict

For task and troubleshooting documents, `tech-doc-writer` is explicit:

- commands must be copy-paste-runnable in form, whatever their verification level (see 4.5),
- each key step must have expected output,
- verification must exist,
- task docs must include rollback trigger conditions and rollback steps.

The meaning of this design is that it turns engineering documentation from descriptive explanation into an operational runbook. Without expected output, readers cannot tell whether a command succeeded; without rollback, they have no safe exit when things go wrong; without verification, the document can direct actions but cannot confirm outcomes. In the March 2026 evaluation, the without-skill outputs already had runnable commands and verification steps; what they lacked was a rollback section and the expected output of one key command, both in the deployment runbook.

### 4.9 SPA Title Rules Are Part of the Gates

The skill explicitly requires SPA titles:

- Simple,
- Profit,
- Accurate.

This looks like a writing detail, but it is really a searchability and maintenance rule. Titles such as:

- Notes,
- Guide,
- Documentation,

are nearly useless for future retrieval. SPA titles naturally encode:

- keyword searchability,
- reader benefit,
- scope boundaries.

"Simple" is measured by weight, not by a character count: a CJK character counts 1.0, a Latin letter or digit 0.5, the budget is 20, and a leading identifier such as `RFC-042:` is exempt. A flat limit of 20 characters would allow very different amounts of content in different scripts, and it would reject the RFC and ADR titles that the skill itself recommends. Filler such as "Overview of" is not acceptable at any length. The linter checks both rules, but it cannot judge "Profit" or "Accurate": a document titled only "Notes" passes.

In the March 2026 evaluation, only one title written with the skill was scored, and it met the rule (`Deploy Order Service`). The two titles scored without the skill were both longer than 20 characters, and one of them was also judged too generic. That evaluation still used a flat limit of 20 characters, so it says nothing about the current weight budget.

### 4.10 Metadata Is Required by Default, and `applicable_versions` When the Text Names a Version

Unless the repository has a convention of its own (see 4.1), the skill puts these fields at the top of every document:

- `title`,
- `owner`,
- `status`,
- `last_updated`,
- `review_cadence`,
- `applicable_versions`, when the text names a product version.

The linter reports a missing `title`, `owner`, `status`, or `last_updated` as Critical, and a template slot that nobody filled, such as `<team or person>`, counts as missing. When the text names a version and `applicable_versions` is absent, it gives a warning. The metadata is therefore added before the linter runs. If the repository does not allow metadata in its documents (`metadata.location` is `none`), the linter asks for none of these fields.

This is critical because technical docs age, and stale docs are more dangerous than missing docs. Owner defines responsibility, status defines whether the doc should be trusted, last_updated and review_cadence define freshness, and applicable_versions tells the reader whether the instructions are safe to apply at all. The March 2026 evaluation showed structured metadata as the most stable differentiator, which confirms that this is both easy for default writing to omit and highly important for documentation governance.

One status value needs an explanation. `needs-update` marks a document that is known to have drifted but is still the best reference available. Without it, the author would have to choose between `active`, which claims the content is correct, and `deprecated`, which tells readers not to use it.

The metadata also has to stay in the document. If the frontmatter is delivered in a code fence of its own, every tool, the linter included, sees a document without metadata. The Output Contract therefore requires one contiguous Markdown document.

### 4.11 Review Mode Emphasizes Severity, Before/After Fixes, and Positive Acknowledgement

In Review mode, `tech-doc-writer` does not stop at pointing out defects. It requires:

- findings grouped by Critical / Major / Minor,
- concrete before/after fixes,
- and explicit acknowledgement of what already works.

Improve mode itself is framed more around minimal-diff correction and preserving structure that already works; positive acknowledgement is reinforced by the review patterns reference rather than Improve mode alone. This is mature design because documentation review should not exist to prove the reviewer is clever; it should help the author act next. Problem descriptions without before/after examples often still require a second round of interpretation; purely negative reviews create poor collaboration dynamics. The review scenario in the March 2026 evaluation showed this clearly: both sides found similar issues, but with-skill produced more structured, actionable feedback. Both sides graded the findings by severity; the difference was that only with-skill gave a before/after fix for every finding and named what already worked.

Improve mode has one measurement. In March 2026 the with-skill run was blocked from writing the improved file, so there was nothing to score on that side. In the live comparison of July 2026 (see 4.15), with one run per side, the edit made with the skill changed 57 lines and the one made without it 112. The skill cut the change by about half, but it still exceeded the budget of 40 lines.

### 4.12 Anti-Staleness Is a Separate Maintenance Mechanism

`tech-doc-writer` explicitly settles three things for every document:

- when it must be updated,
- how often it is reviewed, recorded in the metadata as `review_cadence`,
- and how status evolves from `active` to `needs-update`, and then back to `active` after a revision or on to `deprecated`.

It also lists the mandatory triggers:

1. commands, configs, or parameters change,
2. a version upgrade changes defaults,
3. incident handling or on-call routing changes,
4. a reader follows the doc and it fails.

The cadence goes into the metadata because a recommendation in a chat message cannot be enforced. The linter compares it with the document's age: a `monthly` document is reported after 60 days (30 days plus 30 days of grace), and a document without a cadence after 365 days. A cadence name the linter does not know, such as a misspelled `montly`, also falls back to 365 days, so it is reported together with the accepted names. A date in the future is reported too. When an overdue document still says `active`, the finding tells the author to revise it or to set `needs-update`. Task and troubleshooting docs also get a warning when they have neither a cadence nor a maintenance section.

Age is compared because the presence of a date proves nothing about freshness: a `last_updated` of `2000-01-01` used to pass without a single finding. The check still has two limits. It is a warning, so it does not block delivery, and it appears only when somebody runs the linter. A document can go stale without any commit, so the CI guidance recommends running the linter over the whole tree on a schedule, in addition to checking the documents changed in each PR. The sample workflow in `docs-as-code.md` does both, and it fails when a document it checks is overdue. A document whose status already warns the reader (`needs-update` or `deprecated`) is the exception, so an author who follows the linter's advice gets a passing job. It runs a copy of `lint_doc.py` kept in the user's repository, because the skill is not installed on the CI machine.

This has major governance value because most bad docs are not bad on day one; they become bad later. By placing maintenance triggers inside the writing process, the skill turns "docs become stale" from implicit common sense into explicit contract.

### 4.13 References Are Loaded Selectively by Type

The skill's references are not meant to be loaded all at once:

- `templates.md` is loaded only for the classified doc type,
- `writing-quality-guide.md` is loaded by section for funneling, BAD/GOOD examples, code examples, review patterns, anti-examples, or visual expression,
- `docs-as-code.md` is loaded only for CI / PR / auto-generation / documentation infrastructure tasks.

This is sensible because technical documentation spans many shapes, and the quality bar is not identical across them. Selective loading keeps high-frequency general rules in `SKILL.md` while moving lower-frequency specialized patterns into references, balancing breadth of capability with token cost.

### 4.14 A Linter Checks What a Script Can Decide

The scorecard is applied in two layers. First, `scripts/lint_doc.py` runs on every document the skill writes or changes. Then the model reads the document and judges the remaining items. Without the first layer, even simple questions, such as whether a date is real or a table still contains `TBD`, would depend on the model's attention.

| Severity | Checks | Applies to |
|---|---|---|
| Critical | `metadata`, `status-value`, `date-format`, `fence-balance` | Every document type |
| Critical | `table-cells`, `table-columns` | Reference docs; in other types `table-cells` is only a warning and `table-columns` does not run |
| Warning | `staleness`, `cadence-value`, `title-h1-match`, `single-h1`, `title-weight`, `code-fence-lang`, `pangu-spacing`, `applicable-versions` | Every document type |
| Warning | `maintenance` | Task and troubleshooting docs |

These are the defaults. In `.techdocrc.json`, a repository can change the required fields, the status values, and the review windows, and it can switch off some of the checks, for example the staleness check for an archive.

A Critical finding blocks delivery, just like a failed Critical item on the scorecard. A false alarm at that level rejects a correct document, which costs more than a miss, so `table-columns` reports a table only when there is enough evidence that it really is a parameter table. New checks are also run over the Markdown files of this repository before they ship, because a hand-written test case contains only what its author thought of. That step has caught real mistakes. `pangu-spacing` requires exactly one space between CJK and Latin characters, and all 78 findings of its first rule against double spaces were false.

The skill calls this layer a floor, not a proof. The linter sees whether the structure holds, not whether the content is right. It does not check whether the conclusion comes first, whether terms are consistent, whether the prerequisites are complete, or whether a command carries a verification level. A runbook that consists of one destructive command, with no expected output, no rollback, and no verification level, gets no Critical finding as long as its metadata is in order.

### 4.15 It Records What Its Tests Prove and What They Do Not

`scripts/tests/COVERAGE.md` states for each test layer what it proves and what it cannot see. In short:

| Layer | What it proves | What it does not prove |
|---|---|---|
| Contract and golden-scenario tests | The rules are written down and agree with each other | That following them produces a good document |
| Linter tests | Each check behaves as specified | The overall quality of a document |
| Template tests | Every template passes the linter's Critical checks once it is filled in, and fails them before that | The quality of the prose |
| Forward-eval grader | It accepts the good example and rejects the bad one in five scenarios | That a live model passes |
| Cross-layer drift test | `SKILL.md` and the linter name the same checks; this document mentions the steps R1 to R3 and does not present the removed Level 2.5 as current | That this document covers everything the skill does today, or that its reasoning is sound |
| CI example test | The shell steps of the sample workflow check the right documents and fail when they should | That the third-party actions work, or that GitHub triggers the workflow as intended |
| Live comparison, `ab_eval.py` | Whether the skill adds anything over the same model without it | How stable the result is, because the only run so far used one sample per cell |

The template tests exist because the templates are the most-copied part of the skill, and there was a time when copying any of them produced a document that failed the metadata check. The live tests need a model and are off by default. The regression script then reports `PASS WITH SKIPS` instead of a plain pass, because the examples only show that the grader can tell good from bad, not that a model follows the skill.

The March 2026 evaluation was small: three scenarios, each run once with the skill and once without it, scored against 38 assertions. Seven of them could not be scored on the side with the skill, because that run was not allowed to write the improved file.

The live comparison has been run once, in July 2026: three scenarios, each written once with the skill and once without it, all scored by the same grader. Neither side passed a single scenario. The failed checks came to 8 with the skill and 7 without it. One check, on reference loading, counts twice against the side with the skill; without that double count the totals are 6 and 7, which is a tie for a run of this size. Two differences clearly favored the skill. The base model never reported how many scorecard items applied, while the skill did so in two of three runs, one of them with a wrong count. In the minimal-diff scenario, the skill changed about half as many lines. Because no run passed, the report treats the March 2026 score of 9.01/10 as not reproduced until a benchmark with several samples has been run.

The grader has a limit of its own: it follows the skill's rubric, so the side without the skill is judged partly on conventions it was never told about. The changes of December 2026 have not been measured with a model, and no evaluation so far includes a concept, reference, or design document.

## 5. Problems This Design Solves

Combining the current `SKILL.md`, key references, the linter, and the evaluation report, the skill solves the following problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| Document type and structure are mismatched | Type Classification + Templates | Makes structure more predictable |
| Reader layering is unclear | Audience Analysis + Funnel Structure | Better aligns information depth |
| Core message is buried too deep | Conclusion First | Gets readers to the answer faster |
| Commands cannot be verified | Expected Output + Verification + verification levels | Makes docs more executable and shows how each command was checked |
| Failure handling is missing | Rollback rules | Makes operations safer |
| Docs rot easily | Metadata + Anti-Staleness | Improves maintenance and ownership |
| Missing facts tempt fabrication | Execution Integrity + Degradation Strategy | Produces more honest output |
| Review advice is too vague to use | Severity + Before/After + Output Contract | Makes feedback actionable |
| Checks depend on the model's attention | Linter + computed denominators | Gives the checkable items the same answer every time |
| The skill's defaults contradict the repository's | Repo Context Scan + `.techdocrc.json` | Lets the linter enforce the repository's own schema |

## 6. Key Highlights

### 6.1 It Turns Technical Writing into Reader-Task-Driven Workflow

The process does not begin by deciding what to say. It begins by deciding what the reader must accomplish, and then shaping the document accordingly.

### 6.2 Document-Type Classification Is One of Its Most Visible Structural Strengths

Once task, troubleshooting, design, reference, and concept docs are routed explicitly, they are much less likely to take the wrong shape.

### 6.3 The Quality Scorecard Is the Biggest Practical Source of Increment

The March 2026 evaluation shows that the gains in metadata, conclusion-first writing, SPA titles, expected output, and rollback quality mostly come from this scorecard layer.

### 6.4 Its Handling of Uncertain Information Is Highly Engineered

Verification levels, `UNVERIFIED` markers, and staged degradation let the document remain honest under uncertainty rather than pretending to be complete.

### 6.5 The Anti-Staleness Mechanism Has Real Governance Value

Many documentation tools focus only on how to write. `tech-doc-writer` also encodes when the document must be updated, and its linter reports documents that are overdue for review, which makes docs behave more like maintained assets.

### 6.6 Its Real Increment Is Documentation Governance More Than Basic Writing Ability

The March 2026 evaluation shows that the base model can write solid engineering prose, code examples, and troubleshooting explanations. The real delta came from metadata, type routing, conclusion-first discipline, expected output, rollback, and structured review. That means the skill's core value is technical-document governance, not simply "better wording."

How large the gain is today remains open. That evaluation scored an earlier version, and the live comparison of July 2026 did not reproduce its score (see 4.15).

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Runbooks, operation guides, and troubleshooting docs | Very suitable | Executability and verification gates are strong |
| API docs, parameter references, and design docs | Very suitable | Type templates and metadata rules are highly useful |
| Reviewing or improving existing docs | Very suitable | Scorecards and before/after fixes are very practical |
| Mixed-audience engineering docs | Very suitable | Funnel structure helps layer information |
| Information gaps that may still be answerable from the repo | Very suitable | R1 retrieval runs before any degradation |
| A repository with its own metadata convention | Very suitable | `.techdocrc.json` makes the linter enforce the local schema |
| Short one-off notes with no maintenance expectations | Not always optimal | The framework intentionally adds governance overhead |

## 8. Conclusion

The real strength of `tech-doc-writer` is not that it can make engineering prose sound more like a standard answer. It is that it systematizes the judgments that technical documentation most often gets wrong: classify the document type and audience first, choose structure accordingly, enforce quality gates for conclusion-first writing, executability, metadata, and terminology, state how each command was verified, leave to a linter what a script can decide, degrade honestly when facts are missing, attach structured output at delivery time, and declare maintenance triggers for the future.

From a design perspective, the skill embodies a clear principle: **the key to high-quality technical documentation is not writing more information, but helping the target reader reach the conclusion faster, know what to do, know how to verify it, know how to recover when it fails, and know when the document must be updated.** That is why it is especially well suited to engineering-team runbooks, troubleshooting guides, API docs, design documents, and documentation review workflows.

## 9. Document Maintenance

This document should be updated when:

- the Execution Modes, Mandatory Gates, Quality Scorecard, Degradation Strategy, Output Contract, Language rules, or Anti-Staleness mechanism in `skills/tech-doc-writer/SKILL.md` change,
- key templates, writing rules, or docs-engineering practices in `skills/tech-doc-writer/references/templates.md`, `writing-quality-guide.md`, or `docs-as-code.md` change,
- the checks, severities, exemptions, or configuration keys in `skills/tech-doc-writer/scripts/lint_doc.py` change,
- the test layers, their stated limits, or the live results in `skills/tech-doc-writer/scripts/tests/COVERAGE.md` change,
- key supporting conclusions in `evaluate/tech-doc-writer-skill-eval-report.md` or `evaluate/tech-doc-writer-skill-eval-report.zh-CN.md` change.

Review quarterly; review immediately if the document-type routing, quality scorecard, degradation strategy, metadata rules, anti-staleness mechanism, or linter of `tech-doc-writer` change substantially.

## 10. Further Reading

- `skills/tech-doc-writer/SKILL.md`
- `skills/tech-doc-writer/references/templates.md`
- `skills/tech-doc-writer/references/writing-quality-guide.md`
- `skills/tech-doc-writer/references/docs-as-code.md`
- `skills/tech-doc-writer/scripts/lint_doc.py`
- `skills/tech-doc-writer/scripts/tests/COVERAGE.md`
- `skills/tech-doc-writer/scripts/tests/ab_eval.py`
- `evaluate/tech-doc-writer-skill-eval-report.md`
- `evaluate/tech-doc-writer-skill-eval-report.zh-CN.md`
