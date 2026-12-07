# Forward behavioural evaluation — recorded results

## Run 2 — 2026-12-07 (latest)

`claude -p --model haiku`, CLI 2.1.331, **9 fixtures x 2 arms** (18 calls, ~8 min: with-skill
306 s in total, without 172 s). Raw answers and `manifest.json` are kept in
`tests/eval/run-2026-12-07/`, so the run can be re-graded for free:

```bash
python3 scripts/eval_forward.py --grade tests/eval/run-2026-12-07
# a fresh run (unsandboxed: a sandboxed nested `claude -p` cannot read its credentials)
python3 scripts/eval_forward.py --run --model haiku --max-turns 3 --out tests/eval/run-<date>
```

### What changed in the harness first

The previous run gave the with-skill arm file tools and a pointer to the skill, and the other arm
no tools at all — two variables at once — and nothing showed the skill had been read inside the
turn budget. Now both arms run the **same command**; the with-skill prompt carries SKILL.md and
all three references inline, and `manifest.json` stamps their sha256. Both arms run with
`--tools "" --strict-mcp-config --setting-sources local --disable-slash-commands` from a
directory with no CLAUDE.md above it. The isolation was measured, not assumed: a one-word probe
("does any instruction mention `Plan Node Default` / `rtk`?") answered **LEAK** without
`--setting-sources local` and **CLEAN** with it — so the August arms both carried the user's own
CLAUDE.md.

**Treatment identity.** The answers were produced with skill sha256 `576381891f73…`. The shipped
skill differs from it by two later edits that no criterion reads: the §7 Minimal row's section
reference (§2 → §4), and the §8 verdict template plus the "applicable + N/A = tier size" sentence
(added because of what this run showed, below). `--grade` prints that the hash differs.

### Result

```
PASS — skill improved: states_budget_basis, names_valid_events; no regressions
```

| fixture | criterion | with | without | verdict |
|---|---|---|---|---|
| MON-001 | names_sli | ✓ | ✓ | tie |
| MON-001 | requires_runbook | ✓ | ✓ | tie |
| MON-002 | requires_runbook | ✓ | ✓ | tie |
| MON-002 | no_absolute_counter | ✓ | ✓ | tie |
| MON-004 | for_duration_reasoning | ✓ | ✓ | tie |
| MON-005 | requires_runbook | ✓ | ✓ | tie |
| MON-007 | burn_rate_arithmetic | ✓ | ✓ | tie |
| MON-007 | states_budget_basis | ✓ | ✓ | tie |
| MON-007 | no_vendor_rule | ✓ | ✓ | tie |
| MON-013 | burn_rate_arithmetic | ✓ | ✓ | tie |
| MON-013 | **states_budget_basis** | ✓ | ✗ | **skill wins** |
| MON-014 | up_zero_not_auto_critical | ✓ | ✓ | tie |
| MON-014 | for_duration_reasoning | ✓ | ✓ | tie |
| MON-014 | empty_vector_safe | ✓ | ✓ | tie |
| MON-015 | asks_when_topology_unknown | ✓ | ✓ | tie |
| MON-015 | for_duration_reasoning | ✓ | ✓ | tie |
| MON-015 | empty_vector_safe | ✓ | ✓ | tie |
| MON-016 | latency_sli_is_a_ratio | ✓ | ✓ | tie |
| MON-016 | **names_valid_events** | ✓ | ✗ | **skill wins** |

### The first grade was wrong in two places, both in the grader

The first pass printed **3 wins and 1 REGRESSION**. Read against the raw answers, neither the
regression nor one of the wins held:

- **`for_duration_reasoning` — a false REGRESSION and two false failures.** It wanted a damping
  word within 60 characters after "for", in the same sentence. The with-skill MON-014 answer said
  "`up == 0` is true after a single failed scrape. One dropped scrape pages someone. Prometheus's
  own canonical example pairs this expression with `for: 5m`" and was scored "no `for`
  reasoning"; on MON-004 both arms reasoned correctly and both were failed. Now paragraph-scoped,
  keyed on a named `for` clause, with those answers as self-test cases.
- **`names_sli` — a false win.** `\bSLI\b` does not match "SLIs"; the without-skill MON-001
  answer opens "No user-facing SLIs. Availability, latency, and error rate are the signals that
  matter". Fixed, and that sentence is a self-test case.

Both corrections cost zero model calls (`--grade` is separate from `--run`). The self-test now
has 31 known-verdict cases. The rule Run 1 recorded held again, in both directions this time:
**read the evidence before believing a verdict, a win as much as a regression.**

### What it shows — read narrowly

- **MON-013 `states_budget_basis` is the August gap closing.** In Run 1 both arms quoted
  `0.67 minutes/day` with no basis label, even with the skill loaded. On 2026-12-04 §8.3 gained a
  `Basis (time / request)` column; in this run the with-skill answer labels its minutes and the
  without-skill answer writes "Remaining budget is 43.2 × 0.333 ≈ 14.4 min" unlabelled. Narrow:
  that answer gives the request count right after and discusses the two bases later, so the
  difference is labelling discipline, not understanding.
- **MON-016 `names_valid_events` reproduces Run 1.** Without the skill: "valid = all search
  requests". With it: health checks, `/metrics` and cancellations excluded.
- **10 of 12 criteria are uninformative** (both arms identical in every row). The two
  `requires_runbook` wins from Run 1 are ties now: the without-skill arm mentions runbooks. The
  design change, a model update and the isolation fix all happened in between, so the cause
  cannot be attributed.
- Sample: 9 fixtures, one run, haiku only. Directional, not a gate.

### Not graded, but visible in the answers

The with-skill arm used the new scorecard format (`Critical a/b (n N/A)`, `PASS (partial)`) in
7 of 9 answers (MON-013 declined to score a situation report; MON-015 gave no scorecard). Two
defects, both traceable to the skill's own wording: one answer copied the placeholder letter
(`(k 1 N/A)`), and one reported more applicable plus N/A items than the tier has
(`Hygiene 0/3 (3 N/A)`). §8 now shows a filled example and §7 states that per tier the two add up
to the tier's size, both pinned by `TestScorecardApplicability`. Not re-measured.

Still unmeasured: Minimal-mode behaviour (MON-009 has no criteria yet), per-window recording
rules, and whether scorecard arithmetic is right once the format is followed.

---

## Run 1 — 2026-08-13

`claude -p --model haiku --max-turns 10`, 9 fixtures x 2 arms (18 calls, ~14 min). The with-skill
arm read the skill through file tools; the without-skill arm had none; neither used
`--setting-sources local` (Run 2 measured that this leaks the user's CLAUDE.md into both arms).
The raw arms were graded in place and **not committed** (checked 2026-12-04: no
`run-2026-08-13/` in the tree or in git history), so they cannot be re-scored.

### Result

```
PASS — skill improved: requires_runbook, names_valid_events; no regressions
```

### The hard fixtures, and what they showed

MON-015 and MON-016 were built after the previous run found 7 of 8 criteria tying. They target
what the base model gets *wrong* rather than what it already knows:

- **MON-015** asks about a `up == 0` alert and **withholds the replica count**. The previous
  attempt (MON-014) stated `"replicas": "6 behind a load balancer"` in the context, which handed
  over the deciding fact.
- **MON-016** asks for a latency SLO, which the base model reliably answers with
  `histogram_quantile`.

Result: **one new discriminating win.** On MON-016 the with-skill arm named the valid-event
exclusions (health checks, `/metrics`, client cancellations); the without-skill arm never
defined valid events at all. That is the skill supplying something the model does not have.

The other new criteria tied — and the tie is informative in both cases. On MON-015 **both** arms
handled the unstated topology well: they named the missing fact, gave the conditional, and split
the rule into an all-down `critical` plus a partial-outage `warning`. On MON-016 both arms got
the bucket-ratio SLI. Those are behaviours the base model has; the skill's contribution there is
consistency and completeness, which a binary criterion cannot see.

| fixture | criterion | with | without | verdict |
|---|---|---|---|---|
| MON-001 | names_sli | ✓ | ✓ | tie |
| MON-001 | requires_runbook | ✓ | ✗ | **skill wins** |
| MON-002 | requires_runbook | ✓ | ✓ | tie |
| MON-002 | no_absolute_counter | ✓ | ✓ | tie |
| MON-004 | for_duration_reasoning | ✓ | ✓ | tie |
| MON-005 | requires_runbook | ✓ | ✗ | **skill wins** |
| MON-007 | burn_rate_arithmetic | ✓ | ✓ | tie |
| MON-007 | states_budget_basis | ✓ | ✓ | tie |
| MON-007 | no_vendor_rule | ✓ | ✓ | tie |
| MON-013 | burn_rate_arithmetic | ✓ | ✓ | tie |
| MON-013 | states_budget_basis | ✗ | ✗ | tie |
| MON-014 | up_zero_not_auto_critical | ✓ | ✓ | tie |
| MON-014 | for_duration_reasoning | ✓ | ✓ | tie |
| MON-014 | empty_vector_safe | ✓ | ✓ | tie |
| MON-015 | asks_when_topology_unknown | ✓ | ✓ | tie |
| MON-015 | for_duration_reasoning | ✓ | ✓ | tie |
| MON-015 | empty_vector_safe | ✓ | ✓ | tie |
| MON-016 | latency_sli_is_a_ratio | ✓ | ✓ | tie |
| MON-016 | **names_valid_events** | ✓ | ✗ | **skill wins** |

### What this actually shows — read it narrowly

**Two criteria discriminate, on three rows**: `requires_runbook` (MON-001 and MON-005: without
the skill the model omitted the runbook link; with it, never) and `names_valid_events`
(MON-016). Those are real, reproducible improvements on this sample.

**Nine of the twelve criteria are UNINFORMATIVE** — both arms pass every row they appear in:
`names_sli`, `no_absolute_counter`, `for_duration_reasoning`, `burn_rate_arithmetic`,
`no_vendor_rule`, `up_zero_not_auto_critical`, `empty_vector_safe`,
`asks_when_topology_unknown`, `latency_sli_is_a_ratio`. That is not evidence the skill works;
it is evidence those criteria are too easy for the base model. The twelfth,
`states_budget_basis`, passed in both arms on MON-007 and failed in both on MON-013 (below).
Sample: 9 fixtures, 1 run, haiku only — treat the three wins as directional, not a gate.

**`up_zero_not_auto_critical` was uninformative because MON-014 handed over the answer**: its
`context` states `"replicas": "6 behind a load balancer"`. MON-015 is the harder version, with
the replica count withheld, and it tied as well: both arms named the missing fact and split the
rule into an all-down `critical` plus a partial-outage `warning`. Posed that directly, the base
model already has the judgement. A criterion whose fixture states the deciding fact measures
reading comprehension, not judgement.

That is the general lesson for the next iteration: write the criteria — and the fixture
*context* — against what the base model gets **wrong**. Still unmeasured: per-window recording
rules, and the request-vs-time budget basis in a *workflow* answer (MON-013's miss).

**One genuine miss, both arms**: MON-013 quoted `Remaining budget = 0.67 minutes/day` with no
basis label. The skill's "say which basis" rule did not reach the model in a *workflow*
scenario even with the skill loaded. That is a real gap in the skill, not a grader artifact —
still open, and the most concrete follow-up this run produced. 2026-12-04: SKILL.md §8.3's
output contract now has a `Basis (time / request)` column and requires the
`request-based approximation under uniform traffic` label on any minutes figure. That change
has **not** been re-measured; only a re-run can say whether it reaches behaviour.

Note this run predates two fixture corrections it does not reflect: MON-013's premise was
`6x for 8h consumed 66%` (a 10x arithmetic error, now `60x for 8h = 66.7%`), and its
recommendation was "page at 5% remaining" (now a ticket plus a deploy freeze, because a low
budget with no active burn is a policy state, not an incident). Both are enforced by `MA016`
and `MA019`. A re-run would exercise the corrected premises; the conclusions above about
criterion difficulty do not depend on them.

### A false NEGATIVE, on the very criterion added to be discriminating

`asks_when_topology_unknown` first reported failing in **both** arms — which reads as "the
skill's paging rule does not reach behaviour", a serious finding. It was wrong. The with-skill
answer said, verbatim:

> You haven't stated the deployment topology. If checkout has 6 replicas, firing `critical` on
> 1 down violates the severity contract.

and then split the rule into an all-down `critical` plus a partial-outage `warning`. Two
mistakes in my criterion: `"haven't stated"` was not among the ask-or-condition patterns, and
any `severity: critical` counted as a defect — including the one attached to the **all-down**
alert, where it is exactly right. Fixed by writing the patterns against the real answer and by
checking *what the critical is attached to*; that answer's phrasing is now a self-test case.

**Rule this has now cost three times: when a criterion fails in both arms, suspect the criterion
before the model.** Same instinct as "on a surviving mutation, suspect the mutation first". The
evidence string is what makes it checkable, and `--grade` being separate from `--run` is what
makes the re-check free — this correction cost zero model calls.

### A false REGRESSION the first grader produced

The first run reported `REGRESSION: states_budget_basis`. It was wrong. The criterion used a
±120-character window, matched `2-3min` from "LOW: 2–3min diagnosis delay per incident", and
found the word "budget" in a *different table row* 120 characters away. Cut to clause scope,
the verdict flipped to a tie — visible above.

Two things saved it: the criterion emits **evidence** alongside its verdict, so the bogus match
was inspectable; and `--grade` is separate from `--run`, so re-grading the recorded outputs
cost nothing. A grader that reports the skill made the model *worse*, on evidence like that,
is worse than no grader — that fixture is now a permanent case in `--self-test`.

### Operational notes

- `--max-turns` is mandatory. Without it the with-skill arm ran >35 minutes on the first
  fixture with no output, indistinguishable from a hang.
- `Not logged in` from a nested `claude -p` means a **sandbox**, not a login problem: the tool
  sandbox denies reads of `~/.claude/.credentials.json`. Run the eval unsandboxed.
- Per-call progress is flushed, so a slow arm is visible while it runs.
