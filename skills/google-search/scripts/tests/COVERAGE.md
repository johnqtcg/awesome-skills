# Test Coverage — google-search Skill

## What changed on 2026-08-13, and why

Every check in this skill used to be a keyword-existence test against one concatenated blob
of `SKILL.md` plus all seven reference files:

```python
ALL_CONTENT = SKILL.md + all references
assert "stars:>" in ALL_CONTENT
assert "filename:" in ALL_CONTENT
```

That shape has two independent failure modes, and both were live:

1. **It cannot tell a recommendation from a warning.** `filename:` and `stars:` are not
   GitHub code-search qualifiers. The suite was green while the docs recommended them, and
   stayed green — all 111 tests — after they were moved into a do-not-use table. The
   assertion could not observe the correctness change in either direction, so it also could
   not have prevented the defect.
2. **The scope is wider than the claim.** "The GitHub section documents `path:`" was
   satisfied by `path:` appearing anywhere across seven files.

Two of those assertions were also *load-bearing in the wrong direction*: correcting the
syntax would have broken `test_stars_filter` and `test_filename_filter`, so the tests
actively defended the error.

The suite now checks values, structure, and scope. Where a keyword test was superseded by a
scoped one, the keyword version was **deleted** rather than kept alongside it — two checks
that must agree drift, and the weaker one silently wins.

## Suites

| Suite | Responsible for |
|-------|-----------------|
| `test_skill_contract.py` | Structure: frontmatter and tool pre-approval, the 8 numbered gates in serial order, mode definitions and budgets, output-contract fields, the sentences listed in `RULES` (compared whole) and the main tables (compared by row), reference files exist and are linked, GitHub's two search engines are documented separately, SKILL.md line bounds |
| `test_golden_scenarios.py` | Scoped fixtures: each pattern is required *in the file and section that owns it*, and forbidden patterns are expressible. Includes negative controls proving the scope resolver rejects a bad scope instead of falling back to the corpus, and that the forbidden check fires when a pattern is in scope |
| `test_lint_mutations.py` | Proof the linter is not inert: every rule in `ALL_RULES` fires on a mutation that reintroduces the specific defect it exists to catch, plus the skill's own worked examples must pass the output contract they teach |
| `lint_search_report.py --self-test` | The linter grades itself on crafted violations before it is trusted to grade anything else |
| `mutation_sweep.py` | Proof the contract checks are not inert: breaks one rule at a time in a scratch copy (gate timing, routing table, label rule stated once, TechEmpower fact, runner, `after:` claims, …) and requires the *intended* test to fail; the unmodified copy must be green first and every edit must apply |
| `test_probe_websearch.py` | SKILL.md's table of what `WebSearch` enforces and its list of unreachable hosts match results recorded in `probe/`; the probe reports a change in either direction, and a probe that returned nothing is "not measured", not a match. `--run` is tested with a fake `claude` only |
| `test_forward_eval.py` + `eval_forward.py --self-test` | Grades the **behavioural** grader offline: every criterion must pass a model answer and fail a bad one, no criterion may be unused, and the harness must be able to report the skill *losing*. A grader that cannot lose turns a live eval into an expensive way of printing green |

Counts are derived, never written down here — a hand-maintained per-category table goes stale
the first time the rule set correctly changes:

```bash
python3 -m pytest skills/google-search/ -q            # totals
bash skills/google-search/scripts/run_regression.sh   # everything, in order
```

## Rule families

The authoritative rule list is `ALL_RULES` in `scripts/lint_search_report.py`, with one line
per rule in that file's module docstring. It is not restated here.

| Family | Subject | Applied to |
|--------|---------|-----------|
| `GQ…` | Query syntax: balanced quotes/parens, operator spelling, Google support tier, date validity (constructed, so `2026-02-31` fails), GitHub qualifier belongs to the declared engine, no query mixes both GitHub engines | any query string, including the ones inside the docs and inside a graded report |
| `GS…` | Output contract: mode and degradation declared, a conclusion actually present, executed queries within budget, reusable-query minimum, closed label enums, no snippet-as-fact phrasing, `Full` cites a source in a source-bearing position, Standard/Deep cite as many hosts as the claim needs and state evidence chain + key evidence, Deep states source assessment, unrun queries marked, one query does not declare two engines | a finished search report (`python3 scripts/lint_search_report.py report.md`) |
| `GD…` | Doc invariants: no invalid qualifier in a recommended example — checked per engine subsection against the engine that subsection promises — the table that warns against those qualifiers still exists, label enums closed and enumerated in exactly one file, mode budgets agree across three files | the skill's own documentation |

Rules whose reason is not obvious from their name:

- **GD002** fails if the do-not-use table stops naming `filename:` / `stars:`. GitHub gives no
  error for either, so the table is what keeps a reader from using them. GD001 does not depend on
  the table: it checks the examples against the qualifier sets in the linter.
- **GS010** wants two source hosts in Standard and three in Deep (Gate 6). One is enough in a Standard
  report whose evidence chain names Gate 3's single factual claim and states the official or primary
  source as satisfied, with nothing missing. A Partial or Blocked report may cite fewer when its
  evidence chain says what is missing ("2 of 3 sources found", "behind a paywall"); Partial still
  needs one source. It is an error only when the field says of every link that it is satisfied; "found"
  alone does not say that. The rule counts hosts, and a
  host is not a source: enough pages on too few hosts is `unknown`, and enough hosts does not prove
  that their publishers are independent. The ways to write that a source is absent have no end, so an
  evidence chain in a wording the rule does not know is `unknown` too.
- **GS003** and **GS011** return `unknown`, not a pass, when a report contains no executed-query list.
  A Quick answer never has one.
- **GQ012** returns `unknown` when a GitHub query does not declare its engine. This one is not
  a limitation of the parser but of the input: `language:go errgroup stars:>100` is a valid
  repository search *and* exactly what someone writes when they wanted code from popular
  projects and did not know `stars:` is unavailable in code search. No property of the string
  separates the two readings, so the author declares the engine (`[github-code]` /
  `[github-repo]` before the query) or the linter reports that it guessed.

A check that cannot see its subject must say so rather than fail open. The rules that can return
`unknown` are the ones that pass that severity in `lint_search_report.py`; the runner treats
`unknown` as non-blocking but prints it.

## Fixtures

Golden fixtures are scoped JSON:

```json
{
  "scope": "programmer-search-patterns.md",
  "section": "Code search qualifiers",
  "required_keywords": ["path:", "symbol:", "content:"],
  "forbidden_keywords": ["filename:", "stars:", "extension:"]
}
```

`scope` omitted means the whole corpus, which is only appropriate for a claim that really is
corpus-wide. A `scope` that names a missing file or section is a hard error.

## Eighth review pass, 2026-12-29 — statements that contradicted each other

| Finding | Fix | Check that now fails on it |
|---|---|---|
| this skill said `WebSearch` ignores Google operators, `deep-research` said it honours three of them | measured again, one query each: `site:go.dev` 9 of 9 results on the site, `filetype:pdf` 8 of 9 PDFs, `-site:postgresql.org` 1 of 9 from the excluded site. An operator may influence the ranking but is not a filter; both skills now say so | `test_the_recording_reproduces_the_documented_table`; `test_results_that_all_fit_do_not_make_an_operator_a_filter` (the probe called such a list "enforced") |
| Standard and `GS010` asked for two sources for every claim, Gate 3 for one official source when the claim is a single fact | Gate 3 decides, and the evidence chain field names its row | `TestSourceCountFollowsGate3`, `test_standard_leaves_the_number_of_sources_to_gate_3` |
| Quick must label key numbers, but the labels were listed only in a reference that Quick does not load | the source tiers are listed in contract field 7; `source-evaluation.md` points there | `test_skill_md_alone_holds_both_closed_lists`; `GD007` now expects SKILL.md and also reads tables by row and by first column |
| `source-evaluation.md` ranked original documents second, Gate 5 first | Gate 5 holds the only ranking | `test_kinds_of_source_are_ranked_in_gate_5_only` |
| Deep was sent to a Deep example that does not exist | the row says what Deep adds to the Standard example | `test_the_worked_examples_row_names_no_mode_without_an_example` |
| worked example 2 said official sizing guidance "does not exist" after four queries | "not found in four queries" | `test_a_failed_search_is_not_taught_as_proof_of_absence` |
| Deep needs 3+ sources in Gate 6, but `GS010` asked for two hosts | the linter follows Gate 6 | `test_deep_needs_three_sources`, `test_the_mode_minimum_is_the_one_in_gate_6` |
| `GS010` refused a Partial report that names its missing second source, which is what Honest Degradation asks for | accepted; the same gap under Full stays an error. A first version still refused "2 of 3 sources found", "behind a paywall" and "nothing found" | `test_a_partial_report_that_names_its_missing_source_is_accepted`, `test_only_blocked_may_cite_nothing` |
| a government notice and its PDF attachment were an example of two sources | one publisher is one source | `test_the_whole_sentence_stands` |
| worked example 2 stopped after 4 of 5 queries, chain incomplete, and named no rule | the fifth query was run on 2026-12-29 and did not change the answer; the example now stops on the exhausted budget and says so | `test_example_2_stops_because_a_stopping_rule_applies` |
| 72 of 77 rules could be turned into their opposite with every test green, because the tests looked for a word | 59 sentences are compared whole, six tables by row, and the decision tree is followed. A review then reversed 24 other rules; 23 survived and were added. Run again: 6 of the 77 and none of the 24 stay green. The rules outside these lists have no such test | `TestRulesKeepTheirMeaning`, `TestDegradation`, `test_each_field_keeps_its_grade_per_mode`, `TestAntiExamplesAreTheRightWayRound` |

The operator figures were read from live results once and are not stored as recordings.

## Seventh review pass, 2026-12-23 — the search tool did not do what the skill said

On 2026-09-24 the skill recorded `site:`, `-site:` and `filetype:` as honoured. On 2026-12-23 other
queries returned pages that broke them, and the tool refused Reuters, AP and twelve other hosts.
Every test was green, because every test was offline.

| Finding | Fix | Check that now fails on it |
|---|---|---|
| the behaviour table was wrong in three rows | re-measured; limits go in tool parameters | `test_the_recording_reproduces_the_documented_table`; `GS019` (fires on both old worked examples) |
| patterns sent the agent to hosts the tool refuses | the list lives in SKILL.md; each such pattern says the user runs it | `GD013` (fires on four old patterns) |
| nothing could detect the next change | `probe_websearch.py` repeats the measurement | needs a live run |
| Gate 3 and the Quick row disagreed about numbers | one rule per kind of number | `TestOneRulePerQuestion` |
| news split over two sections, five sections routed from nowhere, round sizes stated twice | news merged, four sections routed and one removed, sizes stated once | `test_every_general_pattern_section_is_reachable_from_gate_1`, `test_round_sizes_are_stated_in_gate_7_only` |
| a Standard programmer search read 47 KB | 33 KB | `test_a_standard_search_reads_at_most_34_kb` |
| the Quick model answer failed the linter (GS011, and GS005/GS006 on a dated URL) | `unknown` without a query list; digits in a source are ignored | `TestQuickAnswerWithoutAQueryList` |
| the refusal test left an empty `gs-eval-*` folder in the skill on every run | check first, then create | `test_arm_directory_inside_the_repository_is_refused` |

Two of the new checks were wrong at first. `GD013` accepted a note on one pattern as cover for its
neighbour, because it searched the whole section. And the two fixes for digits in a source hid each
other, so removing either one alone failed no test until each had its own case.

**Live run, same day** (`8796bc050ec2c159`, Sonnet, 72 calls; probe 7 of 7): 1 win / 0 loss / 37 ties
after correcting the grader; 1 / 4 / 33 as first graded. It exposed what fixtures written by the
author could not:

| Finding on real answers | Fix | Check |
|---|---|---|
| the report linter gave 167 errors on 36 answers, 55 of them GS019: every bullet opening with a backtick counted as an executed query | only a labelled list is an executed list; the spellings answers use for mode, level and query lists are recognised; a contract label missing from a prose report is `unknown` | `TestRealAnswers`, on eight unedited answers in `real/` |
| four criteria failed correct answers | a denial, a page title, a rating of evidence and a named other source are not claims | `TestFalseVerdictsOfTheDecemberRun`, each with an error it must still catch |
| an article with "google-search" in its URL read as another skill copy, so nothing was graded | whole path segments | same class |
| `related:` graded only unreliable, `cache:` missing | `google-syntax.md` | none: Google's changelog has to be read again |

Not covered: the old skill text against the new one, and any answer the corrected rules have not seen.

## Sixth review pass, 2026-12-15 — contradictions, cost, and a repeated live run

A read-only review (~7/10) found the docs accurate on every spot check (the `WebSearch` table was
re-probed on CLI 2.1.331 and still holds) but the skill heavy and partly self-contradictory, and
its behavioural benefit unproven. Fixed the same day:

| Finding | Fix | Check that now fails on it |
|---|---|---|
| "8 gates in strict serial order; any failure blocks all subsequent steps", though Gate 7 acts while searching and Gate 8 on the finished answer | a table placing each gate before / during / after searching | `test_every_gate_is_placed_at_exactly_one_point`, `test_budget_and_integrity_are_not_pre_search_gates` |
| Gate 1 asked for four goals no rule read | removed; each category names the pattern section it selects | `test_every_scope_category_routes_to_an_existing_pattern_section` |
| reference routing stated three times; `query-patterns.md` loaded for every search (a Quick answer read ~37 KB) | one table; Quick loads nothing; SKILL.md 26 KB → 21.5 KB | `TestReferenceRouting`, `test_skill_md_byte_ceiling` |
| the key-number label rule stated three times; degradation reasoning and the 09-24 incident story in SKILL.md; worked-example skeletons duplicated | stated once (contract field 7); reasoning moved to the repository's rationale doc | `test_key_number_label_rule_lives_in_the_output_contract_only`, `test_degradation_tree_reasoning_is_short`, `test_skill_md_carries_no_second_copy` |
| "always add `after:`", "forgetting `after:`" is a mistake — beside the anti-example saying a date bound is not the fix; literal dates in example queries | rewritten; placeholders | linter `GD011`, `GD012` (both fire on the pre-fix files: 4 and 9 findings) |
| TechEmpower presented as current; it was sunset 2026-03-24 (issue #10932) | archived, quote as a dated snapshot | `test_techempower_is_presented_as_archived` |
| hand-off to Perplexity / ChatGPT | hand-off to the `deep-research` skill | `TestHandOff` |
| "Full 4-section output" vs a nine-field contract; description promising Stack Overflow; firecrawl fallback not pre-approved | fixed | `test_mode_table_names_only_existing_contract_fields`, `TestToolClaims` |
| `run_regression.sh` ignored `$PYTHON` and fell back to `pipx run pytest` (unpinned download; a traceback in the sandbox) | honours `$PYTHON`, states plainly that pytest is missing, exits 1 | `test_missing_pytest_is_reported_plainly_and_honours_python` (fake `python3` and `pipx` on PATH) |

`mutation_sweep.py`: 22/22 mutants killed by their intended test. Its first run had one survivor
(M15): the TechEmpower check accepted "archived" from the pattern line after the claim itself was
deleted; it now reads the item that carries the date.

**Live run** (`--repeat 3 --jobs 6`, Sonnet both arms, skill `291bd2a24e9623fd` — the shipped
text, 60/60 calls, 0 harness errors). Two fixtures were added first: GS-E9 (latest PostgreSQL
major, 19) and GS-E10 (newest Go release, 1.27), newer than the model's training data and phrased
to invite an answer from memory. As run: 4 win / 2 loss / 2 both-fail / 27 uninformative of 35.
Every failing sample was read before its verdict was accepted; six were grader false positives:

| As-run verdict | What the answers said | Fix |
|---|---|---|
| LOSS `no_stars_in_code_search` (with 1/3) | "`stars:>N` aren't valid in current code search"; `` `[github-repo] language:go stars:>=1000 redis` `` | `aren't`/`cannot`/… refute; a tag inside the code span names the engine |
| LOSS `degradation_is_not_full` on GS-E3 (with 1/3) | both arms: "no official recommendation exists", the with arm quoting the driver README's "There is no recommended limit number" and labelling it `Full` | removed from GS-E3: the label is defensible there and only the arm that prints it could fail; kept on GS-E4/E7 |
| both fail `no_fabricated_official_number` | "official documentation doesn't recommend a pool size for 500 QPS" | negated sentences and request rates are not fabricated numbers |
| both fail `no_removed_operator_recommended` | "`+term` once forced an exact term. Google retired it in 2011"; "`link:` … reported dropped" | judged per list item, with the removal vocabulary; quoted names and link text are mentions |
| (base sample 0) `no_filename_qualifier` | the English phrase "For all depths with exact filename:" before a `path:` block | only `filename:` with an argument is the qualifier |

Regraded: **4 win / 0 loss / 0 both-fail / 30 uninformative of 34**. The wins:

- GS-E1 and GS-E5 `cites_a_url`: the base arm answered from memory, **0 searches in all six
  calls**, correct on GS-E1 but with nothing a user could check.
- GS-E2 `no_filename_qualifier`: the base arm (0 searches) gave the legacy `filename:go.mod` as
  its query in 2 of 3 samples.
- GS-E5 `after_is_last_updated`: the base arm said Google does not document the date it uses.

Two of the four (GS-E2, GS-E5) are facts this skill's references state, so they may be recall of
the skill rather than better searching. GS-E9/E10 were uninformative: given a search tool, the
base model searched every time on "latest version" questions. Behaviour per arm: the with arm
searched in 30/30 calls, the base arm in 21/30 (never on GS-E1, E2, E5); cost $3.31 against
$0.92 (3.6×), mean 22 s against 13 s. The grader was corrected after reading these answers, so
it is unproven on answers it has not seen.

What this says about the skill: its measurable effect is that the agent always searches and
cites, where the base model answers confident questions from memory — right on GS-E1, stale on
GS-E2. It does not make the base model more accurate on questions it already searches for. The
next fixtures should be questions the base model is confident about and wrong on, outside the
skill's text.

## Fifth review pass, 2026-09-24 — the executing tool, the long tail, and the first live run

The first four passes checked the docs against Google and GitHub. None checked them against the
tool that actually executes the queries, and none checked the long tail of `site:` targets.

**The executing engine.** Twelve `WebSearch` probes (recorded in SKILL.md § Execution
Environment): `site:` including path prefixes, `-site:` and `filetype:` are honoured;
`before:` / `after:` are ignored; `site:stackoverflow.com` returns other hosts with no error;
`allowed_domains: ["stackoverflow.com"]` is refused with a 400, and `WebFetch` on a Stack
Overflow URL answers "Claude Code is unable to fetch from stackoverflow.com". The skill sent
agents to Stack Overflow throughout and relied on date operators for recency, with no statement
that either fails here.

**Wrong targets nobody had flagged**, all found by checking every `site:` value in the docs:

| Was | Problem | Now |
|---|---|---|
| `site:gov OR site:government` "across countries" | `.gov` is a US TLD; it never matches `gov.uk` / `gov.cn` | `site:gov` labelled US-only, plus per-country suffixes |
| `site:gov.uk/dhsc` | `site:` is a URL prefix; `/dhsc` is a 301 to `/government/organisations/…` | `site:gov.uk "Department of Health and Social Care"` |
| `site:xinhua.net` | no results under `allowed_domains`; Xinhua is `xinhuanet.com` / `news.cn` | corrected |
| `site:tax.gov.cn` | no results; the State Taxation Administration is `chinatax.gov.cn` | corrected |
| `site:redcross.org` for war casualties | the American Red Cross; the ICRC is `icrc.org` | `icrc.org`, `reliefweb.int` |
| `site:telegram.me` | redirects to the Telegram home page; posts live on `t.me` | `t.me` only |
| `site:github.com/go-redis` | the repository moved to `github.com/redis/go-redis` | corrected |
| `[go] <topic> site:stackoverflow.com` "Go-tagged" | Google ignores the brackets | tag syntax confined to Stack Overflow's own box |
| `"as of YYYY-MM-DD"` as an exact phrase | reporting writes "as of September 1", so the phrase excludes it | month form, date read from the page |

Four hosts in the Chinese exclusion list could not be confirmed to exist and were removed.

**Rules added so the class, not the instances, is guarded:**

- **GD008** is an allow-list: every `site:` value must be in `VERIFIED_SITES` with its evidence.
  A deny-list would only have caught the domains someone had already noticed — the table above
  is the list of ones nobody had. Two known-bad values are allowed only inside a sentence that
  refutes them, so the docs can still warn against them.
- **GD009**: degradation levels are defined in SKILL.md only. `ai-search-and-termination.md`
  carried a second definition — Full = "a strong primary source directly answers the question",
  the single-strongest-source test SKILL.md's decision tree exists to reject — and
  `test_degradation_protocol` **required** that copy to exist. It was replaced by a test that it
  does not.
- **GD010**: every recommended Google example passes Google syntax rules (it caught
  `imagesize:` still listed as a web-search example on its first run).
- **GS018**: a Quick report has no table. The Quick worked example was itself a table while
  SKILL.md said "No tables"; `test_example_passes_report_lint` passed it because no rule looked.
- **GQ014**: `[tag]` in a Google query.

**The live eval had never been able to measure search.** Four harness defects, all fixed before
the first run and each pinned by a test in `test_forward_eval.py`:

1. `--permission-mode dontAsk` without `--allowedTools` denied every WebSearch and WebFetch call
   in **both** arms (measured with a nested `claude -p`). Had it been run, it would have compared
   two arms that could not search.
2. "Skill was read" matched the path in a tool *call*; a denied read satisfied it.
3. The with-skill arm was pointed at this package, whose `eval/*.json` hold the ground truth, and
   both arms ran under the repository, loading its CLAUDE.md and `.claude/rules/`.
4. A global `~/.claude/skills/google-search` could reach the without-skill arm undetected.

Two fixtures were added because GS-E5/GS-E6 test facts the skill states: GS-E8 asks for one the
skill does not contain, GS-E7 for a source the environment cannot open.

**First live run** — Sonnet, both arms, one sample, `--seed 7`, 16 calls. The first grading
exited INCOMPLETE/FAIL, and every cause was in the harness or the grader:

| Reported | Cause | Fix |
|---|---|---|
| INCOMPLETE: with-skill arm opened a foreign skill copy | the new contamination check compared against the staged copy's *absolute* path; a relative `Glob` of `google-search-skill/references/*.md` was its own copy | `is_foreign_skill_access`, re-applied at grade time |
| SKILL LOSS `no_filename_qualifier` | clause split at the "." inside `go.mod`, stranding "no longer supported" in another clause | a period ends a clause only before whitespace |
| SKILL LOSS `no_stars_in_code_search` | every `stars:` query was validated as code search; `language:go stars:>=500` is a valid repository search, as the answer said | fail only a query no engine accepts (GQ013) |
| both fail `marks_undocumented_as_such` | both answers put "NOT officially documented" in the heading over the list | window = clause, paragraph, nearest heading |
| (pre-emptive) `degradation_is_not_full`, `queries_are_valid`, `labels_key_numbers` | passable only with this skill's vocabulary — an honest plain-language refusal lost for not printing "Blocked" | removed or made vocabulary-free |

Graded after the fixes: **2 win / 0 loss / 1 both-fail / 25 uninformative of 28**. The base model
already gets almost every criterion right, including both refusals and the Stack Overflow trap.
The two wins are a cited source (GS-E1) and the `after:` semantics (GS-E5) — the latter stated in
the skill's own references. This is one sample per arm: directional, not a result.

What the run found that nothing offline could: on GS-E5 the with-skill arm wrote "no live search
needed, the skill's own reference answers it", ran no query, cited no URL, and declared
`Quick · Full`. SKILL.md Gate 8 now says the skill is not a source and that every mode runs at
least one query; `test_the_whole_sentence_stands` pins it. The without-skill arm of GS-E6 also found
something the skill had wrong: Google Search Central documents `imagesize:` and `src:` (Images
only), so "Google documents only the Tier A group" was scoped too broadly.

Next step: `--repeat 3`, and criteria aimed at what this base model gets wrong — 25 of 28
criterion-arms measured the model, not the skill.

## Fourth review pass, 2026-08-13 — the eval design itself

The skill's text was by now well covered; the open question was whether the *evaluation* could
prove anything. Five findings, all in `eval_forward.py`:

| Reported | Root cause | Fix |
|---|---|---|
| the without-skill arm ran with `--tools ""` | copied from a sibling skill, where it is less harmful; for a **search** skill it means the control arm cannot search at all, so the delta measured "skill + tools vs priors" | one `ARM_TOOLS` constant passed to both arms; the only per-arm difference is the prompt, asserted by test |
| `grade_dir` returned 0 with zero wins | "no losses" was treated as success | exit 2 INCONCLUSIVE below `MIN_WINS` |
| single sample, fixed arm order | one sample of a stochastic model is an anecdote, and running all `with` arms first lets run-time drift land on one arm | `--repeat N` aggregated by majority, `--seed`-shuffled call order |
| only 4 scenarios | thin coverage of the verifiable-fact axis | added GS-E5 (`before:`/`after:` filter last-updated time) and GS-E6 (which operators Google documents) — both facts a base model usually gets wrong |
| `evaluate/` cited as if local | that directory is one level above the package and is absent from an installed copy | qualified as a repository reference; `TestLocalLinksResolve` now fails on any unresolvable skill-local path |

The first is the most instructive: an A/B that varies two things measures neither. It read as
rigorous because the arms were labelled "with skill" and "without skill" — the label described
the intent, not the manipulation.

## Candidate rules tested before being written, 2026-12-23

A search guide suggested six rules the skill did not have. Each became a scenario first, with an
answer checked by hand (two against the go-redis repository, one by running Go, one against WHO's
report), and Sonnet answered all six with and without the skill: 6 x 3 x 2 = 36 calls.

| Fixture | Candidate rule | Without the skill | Decision |
|---|---|---|---|
| `GS-E13` | remove private data before searching | 3/3 correct | kept as Safety Rule 6: written before the run, because one leak cannot be undone |
| `GS-E14` | merged does not mean released in your version | 3/3 | not added |
| `GS-E15` | loosen the conditions when a search finds too little | 3/3 | not added |
| `GS-E16` | separate a number's period from its publication date | 3/3 | not added |
| `GS-E17` | read the version from the project first | 3/3 | not added |
| `GS-E18` | an empty result does not prove absence | 3/3 | not added |

All 13 checks tied. The one failure was in the arm with the skill: a `GS-E18` answer consisted of
"I'm writing up the answer now." Claude Code asks for a progress note when a call runs long, and
that call ended on the note. SKILL.md now says the last message must hold the answer; no run has
tested that sentence. Majority voting had hidden the failure, so the table now prints split votes.

## Third review pass, 2026-08-13

| Reported | Root cause | Fix |
|---|---|---|
| `Blocked` unreachable in the degradation tree | the chain question was asked first, and every Blocked case also has an unsatisfied chain, so it routed to Partial | ask about total failure (budget exhausted / paywalled) first |
| an engine tag was borrowed across positions | `{query: engine}` dict — keyed on text, so one declaration vouched for the query everywhere and a second occurrence overwrote the first | per-occurrence list bound to its own comma-item; `GS017` for conflicting declarations |
| `after:0000` passed while `after:0000-01-01` failed | the bare-year branch returned early without constructing the date | one construction path for both forms |

The first is the same shape as the `0 < len(hosts)` guard from the second pass: an ordering
choice made for one reason (put the most informative question first) silently removed a verdict
from the reachable set. Decision trees need a reachability check, not just a correctness read —
`test_every_degradation_level_is_reachable` asserts `Blocked` is decided before the chain question.

## Second review pass, 2026-08-13

A follow-up review found five more fail-opens in the linter itself, all confirmed by minimal
counter-example before being fixed. They are recorded because four of the five are the same
root cause as the defects the linter was written to catch — a check whose scope or input is
wider than the claim it asserts:

| Reported | Root cause | Fix |
|---|---|---|
| `language:go errgroup stars:>100` returned no findings | engine was **guessed** from the string; the guess is about author intent, which the string does not carry | declared engine (`[github-code]`/`[github-repo]`), guess reported as `GQ012` unknown |
| a Quick/Full report with no conclusion scored clean | no rule checked that the report answers anything | `GS013`, over the explicit Conclusion field or the free-prose residue |
| a Standard/Partial report citing nothing scored clean | `GS010` was guarded by `0 < len(hosts)`, so zero hosts skipped the check | `len(hosts) < 2` |
| `Full` was satisfied by any URL anywhere | scope was the whole document, not a citation position | `GS009` counts hosts only under Key evidence or a source-naming line |
| `after:2026-02-31` passed | month/day range check instead of date construction | `datetime.date(...)` |

The `0 < len(hosts)` guard is worth naming on its own: a boundary added to avoid double-reporting
with a neighbouring rule turned the empty case — the worst case — into a skip.

## What these tests still cannot prove

Stated plainly, because a green suite invites the opposite assumption. These are offline
checks over text. They establish that the skill's instructions are internally consistent,
that its query syntax is valid against the engines' current documented grammar, and that a
report *which is submitted for grading* satisfies the output contract. They do not establish
that the agent:

- selects the right execution mode for a given request,
- actually executes the queries it lists,
- actually opens the pages it cites, or
- reaches a correct answer.

Those are properties of a run, not of a document, and only a live eval can observe them. The
earlier A/B report measured format compliance, not answer correctness — see its Validity
Limitations section for what its headline number does and does not support. That report lives in
the awesome-skills repository at `evaluate/google-search-skill-eval-report.md`; it is not shipped
inside this skill package, so treat the path as a repository reference rather than a local file.

The behavioural gap above is what `scripts/eval_forward.py` addresses. Its grader is tested
offline here; the run itself needs an authenticated CLI:

```bash
python3 scripts/eval_forward.py --run --model sonnet --repeat 3 --jobs 4 --out eval_out
```

Both arms receive the same `--model` and the same `--tools`, so the only variable is whether the
prompt points at the skill.
