# Deep Research Rule-to-Behavior Coverage

The suite separates normative text checks from executable behavior. A fixture value is never accepted as proof that the implementation made the same decision.

## Executable Integrity Tests

`test_evidence_integrity.py` drives public functions and the real parser.

| Behavior | Verification |
|---|---|
| Single fact → Quick | Call `plan_research` and assert mode/budget |
| Security-sensitive decision → Deep | Call `plan_research` |
| Explicit mode wins | Call `plan_research(..., explicit_mode=...)` |
| Pure codebase suppresses web | Assert `research_kind=codebase` and no content requirement |
| 51 queries rejected | Parse real `retrieve --mode deep` arguments |
| Per-mode query ceiling | Parse 11 Quick queries and expect failure |
| Web content is mandatory | Parse real `report` arguments without `--content` |
| Serialized excerpt supports a bounded claim | Validate URL, extraction success, exact excerpt, and Medium ceiling |
| Failed/missing extraction blocks High | Validate failed and absent content artifacts |
| Mixed valid/invalid references cannot be Full | Validate one supported and one unresolved evidence reference |
| Legacy citation is unverified | Validate a URL-only finding |
| Caller-authored T1/live fields cannot be High | Load hostile results/content JSON and require validator-derived T4 + Medium |
| Current live T1 fact may be High | Use a validator-controlled capture and run full confidence assessment |
| Effective final URL controls authority | Redirect a requested T1 URL to a T4 final URL and require downgrade |
| Live verification replaces serialized content | Mock the current safe capture and assert the caller artifact is not reused |
| Unpinned code cannot be High | Validate code evidence with `commit=unknown` |
| Working-tree labels are not commit pins | Validate `working-tree-unpinned` against the real confidence assessor |
| Single-fact T1 exception is web-only | Pass code evidence to `single_fact` and require downgrade |
| Runtime behavior needs bound host receipt | Validate pass state, one-receipt complete `covers`, relevance, all tested paths, and matching clean commit/tree |
| Code, commit, test are first-class | Validate repository evidence IDs without URLs |
| Hybrid uses both evidence families | Validate missing web/repository support as Partial |
| Extraction ceiling propagates | Run the real report command with a content artifact marked budget-exhausted |
| Empty findings cannot be Full | Run degradation assessment |
| Exact nine-section report | Compare the ordered top-level heading list |
| Actual counts and T1–T5 notes | Inspect generated report fields |
| Codebase source quality is explicit | Inspect commit-pinning and passing-test counts in a generated report |

`test_web_security.py` exercises the Web trust and egress boundary without
making real network requests.

| Behavior | Verification |
|---|---|
| HTTP(S) only | Reject `file:`, FTP, gopher, and URL credentials |
| Non-public literals rejected | Cover IPv4/IPv6 loopback, private, link-local, metadata, unspecified, reserved, and multicast |
| Mixed DNS fails closed | Return one public and one private answer; reject the hostname |
| Redirect targets are revalidated | Public first hop redirects to metadata; assert no second request |
| DNS rebinding window is closed | Assert the connection uses the IP returned by the validated resolution |

`test_repository_integrity.py` uses temporary real Git repositories rather
than trusting fixture labels.

| Behavior | Verification |
|---|---|
| Dirty content is not attributed to HEAD | Change a tracked file, run code search, assert `working-tree-unpinned` |
| Pinned code is real | Resolve commit with `cat-file`, read blob, and match declared line/excerpt |
| Commit subject is real | Compare evidence subject with `git show` |
| Forged path/commit/line/excerpt is rejected | Mutate one field at a time and assert a typed issue |
| Working-tree path is bounded | Reject paths outside the declared repository root |
| Legacy handwritten pass state is untrusted | Reject receipts outside the versioned host schema |
| Generic command proxy is absent | Assert `run-test`, replay flags, and `run_test_command` are absent |
| Receipt import is non-executing | Import an attested receipt whose audit argv is not executable |
| Semantic coverage is explicit | Negative-test missing claim/code IDs and relevance approval |
| Code/test snapshots are bound | Negative-test dirty, mismatched commit/tree, and omitted tested path |
| Complete cited-code set is atomic | Reject unresolved references, pinned + unpinned mixtures, split receipt coverage, and multiple code commits |
| Snapshot metadata is read-only | Assert clean/dirty HEAD/tree identity; fail closed outside Git and when output would dirty the repository |

`test_session_budget.py` exercises the state machine and source selector.

| Behavior | Verification |
|---|---|
| Retrieval is cumulative | Two reservations share one locked session ledger |
| Extraction is cumulative | Repeated commands can use only the remaining allowance |
| Session mode cannot drift | **Not currently exercised.** `session.py` rejects a conflicting `expected_mode`, but no test passes one; the branch is live in `cmd_*` and untested |
| Concurrent writes are serialized | Race 20 processes for 10 slots and assert exactly 10 reservations |
| External tools share the ledger | Exercise `reserve-budget` through the CLI |
| Ledger reset is refused | Attempt to initialize an existing session path |
| Report-source ceiling executes | Quick blocks the ninth cited evidence unit |
| Uncited candidates are omitted | Source index is derived from usable finding references |
| Multilingual planning | Chinese repository request → codebase; deep cloud-security comparison → Deep |

## Fixture-Driven Decisions

`test_golden_scenarios.py` loads user requests from fixtures and passes them into executable functions.

| Fixture | Executed decision |
|---|---|
| `behavior_mode_quick` | Quick mode |
| `behavior_mode_deep_security` | Deep mode |
| `behavior_mode_user_override` | Explicit Standard override |
| `fp_quick_prevents_over_research` | Quick instead of Deep |
| `fp_codebase_no_web_retrieval` | Codebase kind without web |
| `behavior_degradation_blocked` | Budget/extraction state → Blocked |
| `behavior_confidence_high` | T1 primary content → High |
| `behavior_confidence_medium` | Three-method comparison → Medium |

The remaining eight keyword fixtures check reference discoverability for debugging, comparison, hallucination, codebase, benchmark, security, evidence-chain, and artifact-based tool-selection guidance. They are not labeled behavioral tests.

## Contract Bridges

`test_skill_contract.py` checks both text structure and the documentation-to-code seam:

- eight gates appear in order;
- the reference contains exactly one ordered nine-section heading set;
- `report` calls `validate_research_bundle`;
- `validate` and `report` document `--content` and `--code-evidence`;
- script constants implement Quick/Standard/Deep budgets;
- the single-T1 High exception is present and the old universal-two-domain wording is absent;
- serialized Web authority is explicitly untrusted and `--live-web` bridges
  documentation to the executable validator;
- the public-network-only transport and Web trust reference exist;
- code, commit, and test evidence kinds exist;
- named AI-product rankings are absent;
- SKILL.md stays within 500 lines.

## CLI Smoke Coverage

`test_subcommand_smoke.py` executes every output-writing subcommand offline:

- `plan`
- `validate`
- `report`
- `fetch-content`
- `search-codebase`
- `snapshot-codebase`
- `import-test-receipt`
- `reserve-budget`

It also rejects file/loopback URLs before budget reservation and introspects
the parser so documented flags cannot drift from accepted flags.

**Known gap, stated rather than implied:** `retrieve`, `snapshot-codebase` and
`import-test-receipt` appear here only as parse-only argv, and no successful
`fetch-content` is executed. A guaranteed `AttributeError` in `cmd_retrieve`'s
persist step was confirmed to ship with the whole suite green. The list above
describes which subcommands are *covered by a smoke test*, not which are
executed end to end.

## Current Summary

| Metric | Count |
|---|---:|
| Total tests | 492 |
| Golden fixtures | 16 |
| Claim-support corpus cases | 44 |
| Behavioral fixtures executed through code | 8 |
| Keyword fixtures | 8 |
| Canonical top-level report sections | 9 |
| Evidence kinds | 4 (`web`, `code`, `commit`, `test`) |

These counts are not prose. `test_skill_contract.py` reads this table and
compares each number with what discovery actually finds, so a stale figure
fails the regression instead of quietly misreporting coverage.

## Claim Support

`test_claim_support.py` answers a question the rest of the suite does not: it
checks whether a claim is supported by the excerpt it cites, not merely whether
the excerpt exists on the page.

| Behavior | Verification |
|---|---|
| A claim that inverts its own excerpt cannot ship | Run the real bundle validator and assert not-Full, not-usable, and the typed issue |
| A faithful but unreviewed claim is capped below High | Same validator, assert Medium and `partially-reviewed` |
| A faithful, attested claim reaches High | Same validator, assert Full and High |
| Correct findings are not flagged | Screen every `supported` corpus case; the allowed false-conflict count is 0 |
| Real contradictions are flagged | Screen every `conflict` corpus case against a recall floor stored in the corpus |
| Overstated claims are flagged | Every `overstated` case must trip each class its `expect` lists (universal, causal, comparative, qualifier-dropped); recall floor and the zero false-overstatement ceiling on `supported` live in the corpus |
| Each overstatement class is load-bearing | Empty each class in turn; at least one overstated case must go unflagged |
| An attested overstatement cannot reach High | The real `review_claim_support` returns `qualified`, publishable, not High-eligible, with the reason; a faithful claim on the same excerpt stays `attested` |
| The method's boundary stays visible | `lexically-opposed` cases must keep tripping the screen; if one stops, reclassify it deliberately |
| Each screen mechanism is load-bearing | Remove negators, clause scoping, hyphen joining, and multi-length anchor search in turn and assert each removal regresses |
| The report never lets one verdict imply the other | Assert the rendered report names citation integrity and claim support separately |
| A malformed or bare attestation cannot approve | Feed non-dict, unknown-stance, and too-short-rationale blocks |
| The authority registry fails closed | Point the loader at a missing file and assert no entries |
| Vendor-self docs are not an independent primary | Assert a two-unit vendor-only High request downgrades |

## Guards Added After the 2026-09-16 Audit

Each row names the defect that was reproduced by execution first, then the test
that now fires the guard. Every one was mutation-checked: deleting the guard
turns the named test red.

| Guard | Defect it closes | Test |
|---|---|---|
| `primary` tracks `pinned` | Two `.txt` files in a non-Git directory reached `Full`+`high` for a subjective comparison | `test_unpinned_code_is_never_an_independent_primary_unit` (+ pinned positive control) |
| Receipt `dirty` recomputed | A receipt declaring `dirty: false` over an edited tree yielded `snapshot_clean`+`primary`, while `repository_snapshot()` sat unused in the same module | `test_receipt_claiming_clean_over_dirty_tracked_content_is_rejected`, plus honest-dirty and untracked-artifact controls |
| Relevance floor on Web excerpts | The excerpt `"the"` satisfied containment; an unrelated excerpt scored as "no objection" | `RelevanceFloorOnWebExcerpts` (4 cases + corpus threshold) |
| Claim must exist | Empty `title`+`analysis` was `usable` and `attested`, rendering as "**Untitled finding**" | `FindingsMustStateAClaim` |
| Registry user-content exclusion | `discuss.python.org`, `issues.apache.org`, `lore.kernel.org` classified T1 `official` | `TestRegistryUserContentExclusion` (+ docs-host positive control) |
| Artifacts bound to their ledger | A report printed one ledger's "Budget consumed" for evidence collected under another | `ArtifactsAreBoundToTheirLedger` |
| `--check-live` is budgeted | It opened one HEAD per URL, with retries and redirects, against no ledger | `LiveReachabilityIsBudgeted` |
| WAF marker qualified | `"ray id"` matched "array identifier" and silently destroyed every excerpt from the page | `TestAntiBotMarkerPrecision` |
| Untested `web.py` guards | 14 of 18 raises never executed | `TestPreviouslyUncoveredGuards` |
| Report carries its excerpt | The verified quote was validated then discarded before rendering | `ReportCarriesItsOwnEvidence` |
| Bundled-asset inventory | The hand-maintained list had drifted by five files | `TestBundledAssetInventory` (both directions) |
| `allowed-tools` anchoring | Ten leading-`*` rules constrained neither the command nor the file | `test_allowed_tools_scope_helper_script_by_safe_subcommand` (allow-list shape) |
| Skips fail the gate | `run_regression.sh` exited 0 with `OK (skipped=7)` when `rg` was absent | `run_regression.sh` declares its dependencies and fails on any skip |

### Unmasking, not just adding

Four tests in `TestCodebaseEvidence` built findings with no `support_review`,
so `unreviewed` forced `medium` before any repository gate was consulted. Their
assertions could not discriminate: mutating `passed = status == "passed" and
exit_code == 0` to `passed = True` — a failed test receipt accepted as runtime
proof — left the entire suite green. Adding the attestation those fixtures were
missing makes that mutation fail `test_failed_test_does_not_verify_runtime_behavior`.

The lesson generalises past this file: a suite can prove every guard rejects
malformed input and still never ask what the cheapest *well-formed* input
reaching the top grade is.


## Guards Added After the 2026-09-24 Review

| Guard | Defect it pins |
|---|---|
| `TestDescriptionTriggers` (8) | the description listed capabilities and measured recall 40% on 2026-09-09; the four gaps that eval named — verification framing, local-investigation framing, stakes, a push clause — plus Chinese terms, the google-search hand-off and the 1,536-character listing cap |
| `TestNoGenericCommandPreapproval` (2) | `Bash(go test*)` pre-approved `go test -exec <any program>` and `Bash(git log*)` pre-approved `git log --output=<any file>` (both reproduced); every rule must now be a bundled subcommand |
| `TestSandboxWritablePaths` (2) | every example wrote to `/tmp/`, which the Claude Code sandbox refuses (`Operation not permitted`) |
| `TestSearchEngineFacts` (3) | `after:`/`before:` described as publication dates; Google-only queries routed to `WebSearch`, which ignores them; a template targeting Stack Overflow, which returns 403 to `fetch-content` and is refused by `WebSearch` and `WebFetch` |
| `TestParseDuckduckgoLite` bot-challenge + self-link (2) | DDG Lite answered every query with a CAPTCHA page on 2026-09-24; the parser returned its "here" link as a T4 result pointing at https://duckduckgo.com/ and `retrieve` printed `retrieved=1`. It now raises `SearchBlockedError`, so `retrieve` exits 2 with the reason |
| `TestTargetConfidenceIsTheEnum` (1) | Gate 3 offered `Medium–High` and `Tiered`, which are not confidence values |

**Why wording alone may not fix recall.** With 102 skills installed, `--debug` logs
`Skill listing over budget: 102 skills, 44715 chars > 8000 budget — descriptions will
be truncated`, and Claude Code drops descriptions from the least-invoked skills first.
A rarely used skill can therefore reach the model as a bare name. The trigger eval has
to be run twice — at the default budget (the real path) and with
`SLASH_COMMAND_TOOL_CHAR_BUDGET` raised (wording only) — or a description change and a
listing-budget effect are indistinguishable.

**Measured 2026-09-24** (`outputexample/deep-research/trigger-2026-09-24/`): old description
11/30 should-trigger runs (37%, 4/10 queries); new description 14/28 (50%, 5/10) at the default
budget and 16/29 (55%, 5/10) with the budget raised; 0/30 false triggers. The budget explains
little of the gap, and at ~30 runs per cell (±18 points) the gain is directional. Audit and
vendor-claim queries stay at 0/3: recall is still far below 90%.

## Guards Added After the 2026-12-10 Review

Each defect below was reproduced before it was fixed. Each guard was then
mutation-checked: the fix reverted, or the check disabled, on a temp copy, with
the edit applied exactly once. 16 of 16 were killed by the test named here, and
the unmodified copy (163 tests) was green first.

| Guard | Defect it pins |
|---|---|
| `TestCapturedDuckDuckGoPages` (4) | `decode_duck_link` returned DDG Lite's protocol-relative wrapper `//duckduckgo.com/l/?uddg=…` as a DuckDuckGo link, so every real result was filtered as page chrome. `retrieve` printed `retrieved=0`, exit 0, no error, on a page holding ten results. The hand-written fixtures used only `/l/?uddg=` and `https://duckduckgo.com/l/?uddg=`. The new fixtures are pages captured from lite.duckduckgo.com (hidden form values redacted), and a test shows the old decoder finds nothing in them |
| `TestNetworkAvailability` (8) | Under Claude Code's sandbox, scripts get no DNS. `retrieve` spent a retrieval call per query on "unable to resolve", `fetch-content` reported it as "unsafe Web target", and `--live-web` would spend `live_verifications` on failures. `WebTargetUnresolvedError` now names the cause. When no host resolves, nothing is reserved. One dead host in a batch costs only its own entry. An unsafe target still refuses the whole batch, and a cited private URL is still judged per URL. Every query parsing to zero results is now an error |
| `TestFetchPageContent` content-type cases (4) | `rfc9110.pdf` passed as a 1,940-word, live-verified extraction of raw `%PDF-` bytes. Leading bytes are checked before the header, so a PDF labelled `text/html` is still refused. Text, XHTML and unlabelled bodies are still read |
| `OverstatementScreenCorpus` (6) + 14 corpus cases | With `stance: supports`, 5 of 7 distortions were `attested` and High-eligible: widened scope, dropped hedge, causal leap, default stated as fixed, invented comparison. Tuning record: the first word-list, sentence-level draft flagged 34 of 106 claim sentences from the 2026-09-08 A/B answers, mostly false (`all` as a config value, "rather than", RFC 9110's `likely` on 202). The shipped form flags 7: five causal explanations the authors added, and two quotations the measuring harness split. |
| `TestExecutableModeStateMachine.test_routing_follows_the_skill_md_mode_table` (12 rows) | 6 of 12 probes routed against SKILL.md's own mode table: single claims ("Is it true…", "核实", "verify:") went to Standard, a board-memo three-vendor choice and a production-safety question to Standard, and a repo-vs-docs question to codebase |
| `test_common_vendor_doc_hosts_are_registered` | 9 of 28 common documentation hosts read T4. Seven were added after checking ownership on their live pages; `github.com`, `gist.github.com` and `stackoverflow.com` stay unlisted |

**Measured end to end on 2026-12-10, outside the sandbox:**
- `retrieve` returned 16 results for two queries, where it had returned 0.
- `fetch-content` refused `rfc9110.pdf` as `unsupported content type application/pdf` and read `rfc9110.html` at 2,203 words.
- DDG Lite still sometimes serves a bot challenge (it did for `quick-check` in the same run), and it is reported as such.

**Inside the sandbox:** both commands exit 2 with the no-DNS explanation, and every budget line stays at 0.

## Guards Added After the 2026-12-16 AI-Search Traps Review

Checked against chapter 5 of a search-practice guide (hallucination, citations
that do not support their claim, sycophancy, cross-validation, prompt
injection). Each gap was confirmed in code first; the two marked *real* were
also found in the stored 2026-09-08 A/B citations. Mutation check: 21 mutants,
each applied once on a temp copy, 21 killed by the test named for it, the
unmodified copy green on all 16 targets first. Two mutants survived the first
draft — the absence test passed through the relevance floor, and a quoted-phrase
case never matched a pattern — and both tests were rebuilt.

| Guard | Defect it pins |
|---|---|
| `ContextOutsideExcerptCorpus` (5) + 10 `context_cases` | Every screen read only the quoted words, so "X is supported" cut from "X is supported only on Linux" was `attested` and High-eligible. The validator now records the source sentence (`_source_sentence`: line breaks are boundaries, 300 characters each side at most) and a condition outside the quote caps the finding. *Real*: 16 of 55 verified A/B excerpts were not whole sentences, among them the RFC 9110 DELETE list item without its "If a DELETE method is successfully applied" lead — a case this screen cannot reach, recorded as `context-rfc-list-item` |
| `AbsenceScreenCorpus` (3) + 10 `absence_cases` | "X is not documented" could reach High on a page that merely did not mention X. On the 192 A/B answer sentences the screen fired 5 times, all real absence claims |
| `SourceSentenceAndEvidenceChains` (5) | One sentence copied onto two sites counted as two independent units. *Real*: one A/B answer cited Node's `timingSafeEqual` sentence from both nodejs.org and bun.com. Units quoting the same sentence (equal, or one containing the other at 8+ words) are now one chain, with a `same_text_counted_once` warning |
| `TestOutboundQueryHygiene` (5) | `retrieve` and `quick-check` sent any query text to DuckDuckGo, including a pasted log line's password or token. Credential shapes are refused before budget is reserved; ordinary questions about credentials pass |
| `TestSearchTrapRules` (4) | No rule covered instructions inside fetched content, query leakage, an unreachable source read as refutation, or a finding withdrawn because the user pushed back |

Not measured: the context screen's false-positive rate on real page text. The
47 pages behind the A/B citations could not be refetched from the sandbox, so
the screen is tuned on the corpus and the excerpt-only measurement above.

## Guards Added After the 2026-12-16 Re-review

A read-only re-review measured each gap first. Lesson behind this round: the
two earlier rounds fixed the examples a review named, and the next review found
the same class again with different words. Each guard below therefore keys on
a class, and the claim-support and routing changes were also run on a set
written by a separate agent that never saw the code (41 claim pairs, 20
requests), once, before anything was tuned on it. Mutation check: 30 mutants,
each applied once to a fresh copy, all 30 killed by the test named for it, the
unmodified copy green on all 16 targets first. Two guards that no realistic
input could reach (a passive-voice exception and a quantifier class already
covered by the stopword list) were deleted rather than tested.

| Guard | Defect it pins |
|---|---|
| `SupportRationaleIsRequired` (3) + `TestDocumentedRationalesAreSlots` | `stance: supports` with an empty rationale, or the template's own placeholder, was `attested`; the documented examples were long enough to pass if copied |
| `QuickCheckOneShotTests` (+2) | The quick-check skeleton pre-filled `stance: supports`; its printed `report` command used a bare script name and Python `repr` quoting, which bash rejects when a question holds both quote kinds |
| `AlteredWordingCorpus` (9) + 65 `alteration_cases` | 10 of 10 one-word changes outside the corpus were `attested` (subject, antonym, unit, modal, status, scope, role). Held-out first run: 21 of 23 caught (1 before), 13 of 18 faithful kept High (17 before). Real A/B answers: 3 of 124 sentences flagged |
| `NumberForms` (5) | "1,000" read as 1 and 000, and a page's "thirty" backed no claim's 30. "v3.0" and "go1.22" were read as no number: an honest "Kafka 3.0" lost High, and "v3.1" cited to 3.0 kept it. They back only a version in the claim: the first fix let the 3 of "v3 client" back an altered "retries 3 times" |
| `SourceSentenceAndEvidenceChains` (+1) | Chains compared the author's excerpts, so two halves of one copied sentence, or a copy with a word edited, counted as two independent units |
| `TestExecutableModeStateMachine` (+5 routing rows), `PlanRoutingNotice` (2), `test_plan_example_passes_the_callers_choice` | Keyword routing matched the mode table on 9 of 14 review probes and 5 of 20 held-out requests; after class fixes 14 of 14 and 7 of 20, while a model applying the table matched 20 of 20 (agreement with labels also written from the table, not ground truth). SKILL.md now has the caller choose and pass both flags, and `plan` announces every keyword guess |
| `TestNoGenericCommandPreapproval` (scope widened) | `test-receipt-schema.md` still said the skill pre-approves Go, pytest and unittest commands three months after that stopped; the guard read SKILL.md only |

Not measured: the altered-wording screen on real page text beyond the stored
A/B excerpts, for the same reason as the context screen above.

## Guards Added 2026-12-29

A finding has a title and a body, and the claim-support screens read both as one
text. The corpus put every claim alone in the title, so nothing showed that a
sentence restating the source hides a changed sentence beside it. The pairs below
are the corpus pairs, laid out as findings. Mutation check: 10 mutants of the new
code, each applied once to a temp copy, 10 killed, the unmodified copy green first.

| Guard | Defect it pins |
|---|---|
| `AlteredWordingCorpus` layouts (+3) | The aligner settles on the sentence closest to the excerpt. With the source restated in the title, the body, the same paragraph or the same list, 0 of 33 altered claims were flagged; with a heading as the title, 21. Comparing sentence by sentence flags 31 in each of these layouts; the other two only drop `can`, which the finding states elsewhere. Faithful pairs flagged: 0 of 49 before and after. Recorded A/B answers flagged: 1 of 36 before, 2 after; the second is the restructured sentence already among the 3 of 124 above |
| `PolarityScreenCorpus` title case (+1) | A title has no full stop, so its `not` covered the first clause of the body: with the source as the title, 0 of 9 reversed bodies were flagged, now 9. One faithful pair of 49 loses High in that layout, one that also loses it when the claim stands alone. Still open: a title that reverses a body restating the source is flagged in 1 of 9 |
| `QuickCheckOneShotTests` fields (+1) | The findings skeleton offered `executive_summary`, which the output contract forbids and `report` ignores |
| `TestSearchEngineFacts` operators (+1) | `research-patterns.md` said `WebSearch` honours `site:`, `-site:` and `filetype:`, while one of nine results for a query with `-site:postgresql.org` was on that site |

## Adding Coverage

1. Add a fixture only when it contains a reusable user request or source artifact.
2. Call the executable decision/validator/renderer in the test.
3. Assert the observed result, not the fixture's own expected field.
4. Add a negative case for every new integrity rule.
5. Update this matrix after the regression passes.
6. Mutation-check the guard: delete it, confirm the new test fails, restore.
   A test that passes either way documents an intention, not a constraint.
7. Add a positive control. A guard satisfied by rejecting everything is not a
   guard, and every negative test in this suite should have something that
   proves the accepting path still works.
