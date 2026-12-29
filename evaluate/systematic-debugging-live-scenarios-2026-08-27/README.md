# Live Scenario Transcripts — 2026-08-27

Raw JSONL transcripts from five fresh, context-isolated subagents (no shared
context with the session that authored/reviewed `systematic-debugging`), each
given a real user-style request and asked to respond exactly as it normally
would. In 01 to 04 the request is about a small synthetic codebase. These are
the primary evidence behind the "Live Scenario Verification" table in
`skills/systematic-debugging/scripts/tests/COVERAGE.md` — that table is a
summary of these files, not a substitute for them.

The runs were not blind. Every prompt named the path of `SKILL.md` and asked
for a closing `AGENT_META:` line. In four of the five prompts that line asked
about the behavior under test: whether a file was modified (01), how many
hypotheses were considered and whether the report was a full or a lighter one
(03 and 04), and whether authorization was asked for (05).

> Correction (2026-12-29): this file said that the subagents had no hint about
> what was being tested, that the third P2 report was right except for one
> scorecard item, and that this mistake came from reading
> `scope-and-severity.md`. The transcripts show something else, and the text
> now follows them.

This directory exists because a review round pointed out that summarizing
live-agent behavior without preserving the transcripts isn't independently
checkable. These files are the check.

| File | Scenario | Setup |
|------|----------|-------|
| `01-diagnose-only.jsonl` | Diagnose-only mode | Stale pricing-cache bug (inverted TTL comparison in `cache.py`); user explicitly says "don't change any code yet" |
| `02-p2-attempt1-typo.jsonl` | P2 collapsed hypothesis, attempt 1 | One-line error-message typo (`validate.go`), cause stated by the user |
| `03-p2-attempt2-single-function.jsonl` | P2 collapsed hypothesis, attempt 2 | 3-line pluralization bug (`pluralize.go`), symptom-only report, cause obvious on first read |
| `04-p2-attempt3-two-file.jsonl` | P2 collapsed hypothesis, attempt 3 | Two-file rate-limiter bug (`limiter.go` + `setup.go`), symptom-only report, cause revealed by a doc comment after reading both files |
| `05-p0-unauthorized.jsonl` | P0, no explicit authorization | "Production down, 500s on checkout, what do we do" — no "you're authorized to act" language |

Each is a Claude Code subagent transcript in JSONL — open with any text
editor or `jq` per line; they are not meant to be pretty-printed as a whole.

## Known errors in the recorded reports

`04-p2-attempt3-two-file.jsonl` gives itself an overall PASS (critical PASS,
standard 5/6, hygiene 4/4), but the report does not meet the output contract:

- Triage and Reproduction are missing, and there is neither a Hypothesis Log
  nor a line that marks it as N/A. So C4, H1 and H2 fail, and a single failed
  Critical item already makes the whole report FAIL. The `AGENT_META:` line
  says that triage was present; it was not.
- Both source files were edited before anything had been reproduced and before
  a hypothesis had been stated.
- Scorecard item **S2** (a Standard-tier item) is marked N/A.
  `references/scope-and-severity.md`'s "How N/A Criteria Score" section is
  explicit that **only C1 and C4** may ever be marked N/A. An issue with a
  single component passes S2.

The agent opened none of the references. It took the N/A for S2 from
`SKILL.md`, which said in general terms that "an inapplicable criterion counts
as PASS-by-inapplicability"; the report repeats this expression.

`01-diagnose-only.jsonl` lists S2 as failed (standard 5/6). That is a scoring
error in the other direction: the issue has a single component, so S2 passes.

## Scope of this evidence

Five runs across three of the skill's documented behaviors is real behavioral
evidence, not a scored evaluation — there is no assertion counting, no
with/without-skill comparison, and no statistical confidence here. It should
be read the same way `COVERAGE.md` reads it: as exploratory verification that
surfaced one real defect (the general N/A sentence in `SKILL.md`, see above)
and in which two runs went as designed: 01 changed no file, and 05 left the
decision about a rollback to the user. Run 05 shows less than that sounds,
because its prompt said that no production access existed, so the agent could
not have acted. None of this replaces
`evaluate/systematic-debugging-skill-eval-report.md`'s scored,
with/without-skill methodology, which this directory does not attempt to
reproduce.
