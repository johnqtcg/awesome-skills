---
title: deep-research skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# deep-research Skill Design Rationale

`deep-research` is a source-backed research framework for factual and analytical research tasks. Its core idea is: **research quality depends on defining scope, evidence requirements, retrieval budget, verification rigor, and delivery structure before retrieval, synthesis, and conclusion writing begin.** That is why the skill turns Scope Classification, Ambiguity Resolution, Evidence Requirements, Research Mode, Hallucination Awareness, Budget Control, Content Extraction, and Execution Integrity into a strict serial workflow. It also keeps two questions apart: whether a quotation was really read, and whether it supports the claim built on it.

## 1. Definition

`deep-research` is meant for technical surveys, option comparison, claim verification, settling documents that contradict each other, trend analysis, codebase research, and hybrid research tasks. Its output is not just a set of findings. It also includes:

- the normalized research scope,
- evidence-chain requirements and confidence expectations,
- the excerpt, file line, or test behind each finding,
- the actual retrieval and extraction method used,
- a separation between consensus and debate,
- source-quality notes and explicit research gaps.

From a design perspective, it is much closer to a gated research execution framework than to a free-form web-search prompt.

It is meant for questions whose answer will be challenged, or where being confidently wrong is costly. That includes questions whose answer already seems known, because recalled facts are exactly what it checks. For a quick lookup that needs only a link or reusable search strings, `google-search` is enough.

## 2. Background and Problems

The core problem this skill addresses is that research tasks without explicit constraints tend to fail in four ways at once: conclusions arrive too early, evidence tiers are too weak, citations are hard to verify, and output structure varies too much to reuse.

Without a clear framework, failures usually cluster into nine categories:

| Problem | Typical consequence |
|---------|---------------------|
| Scope is never narrowed first | The topic drifts and the final result stops answering the original question |
| Comparison dimensions or time boundaries are unclear | Technology comparisons and trend analysis mix data with different timeframes or meanings |
| No evidence chain is defined up front | Recommendation-style conclusions are supported by only one or two weak sources |
| Conclusions are formed from snippets | Search previews are treated as evidence, leading to distorted reading |
| A real quotation is used for a claim it does not support | The citation checks out, but the claim says more than the source, or even the opposite |
| Model output has no anti-hallucination guardrail | URLs, paper titles, version facts, or benchmark numbers are stated too confidently |
| Retrieval budget is unlimited | Query rounds keep expanding while information gain keeps shrinking |
| Output structure changes from task to task | Reports are hard to compare, review, or reuse |
| Gaps are hidden instead of exposed | Missing evidence is covered over with overly confident prose |

The design logic of `deep-research` is to turn research from a situational behavior into a workflow that is verifiable, auditable, and reusable.

## 3. Comparison with Common Alternatives

Before looking at the details, it helps to compare the skill with a few common alternatives:

| Dimension | `deep-research` skill | Asking a model to "research this" | Doing web search and hand-writing a summary |
|-----------|-----------------------|-----------------------------------|--------------------------------------------|
| Scope narrowing | Strong | Weak | Medium |
| Ambiguity handling | Strong | Weak | Weak |
| Evidence-chain requirements | Strong | Weak | Weak |
| Anti-hallucination verification | Strong | Weak | Weak |
| Snippet vs. full-content distinction | Strong | Weak | Weak |
| Content extraction discipline | Strong | Weak | Medium |
| Budget control | Strong | Weak | Weak |
| Structured delivery | Strong | Medium | Weak |
| Gap exposure | Strong | Weak | Weak |

The ratings describe what each approach enforces, not how good its answers turn out. In the September 2026 evaluation, a baseline model with the same prompt, tools, and live Web access passed 21 of 22 assertions, and the skill passed 20. What differed was the evidence each left behind: the skill's reports tied numbered citations and confidence labels to individual claims, while the baseline gave readers more of its sources' own words (see 6.6).

Its value does not come from replacing model reasoning. It comes from adding **boundary control, evidence discipline, and delivery discipline** to the research process.

Within this repository, the closest alternative is `google-search`. It suits quick searches for sources and reusable queries, but it stops at "a page I opened says so". When every claim has to be traceable to a quoted excerpt, a file line, or a test, use `deep-research`.

## 4. Core Design Rationale

### 4.1 Scope Classification and Ambiguity Resolution Come First

`deep-research` places Scope Classification and Ambiguity Resolution at the very front. The first gate settles the research kind (`web`, `codebase`, or `hybrid`), the category, and the goal. The second gate stops to ask the user only when the scope, comparison dimensions, time window, or success criteria are unclear and would materially change the research, and it does not ask again for constraints the user has already given.

The reason is straightforward: many research failures do not come from lack of sources. They come from never clearly defining the object of research. For example:

- a request like "research microservices" is too broad and must be narrowed;
- trend analysis without a time window will mix stale and current information;
- technology comparison without explicit dimensions such as performance, cost, ecosystem, or operational complexity will drift.

These gates force the workflow to answer "what exactly are we researching?" before it starts searching.

The agent chooses the research kind and the mode from the rule and table in `SKILL.md` and passes both to `plan`, which records them and opens the budget ledger. Without them, `plan` falls back to keyword rules and says on stderr that it guessed, because a keyword rule always returns an answer, right or wrong. In a December 2026 test on 20 requests written by an agent that had never seen those rules, the keyword guess matched the tables on 7, and a model applying the tables matched on all 20. The expected labels came from the same tables, so this shows agreement, not accuracy.

### 4.2 Evidence Requirements Must Be Defined Before Retrieval

The third Mandatory Gate is Evidence Requirements. It requires the workflow to define the minimum acceptable evidence chain before retrieval begins.

This is critical because not all conclusions are the same kind of claim:

- a single factual claim may need an official or primary source;
- a statement about code calls for the exact line reread from a pinned commit, and a statement about runtime behavior also needs a test receipt for that same commit;
- a best-practice recommendation may need an official basis plus practitioner experience;
- a technology comparison may require multiple independent benchmarks or reviews;
- a trend judgment may require cross-time data from multiple sources;
- a disputed or fast-moving topic may require several source tiers plus conflict handling.

Without an explicit evidence threshold, the model is likely to stop as soon as it finds something that resembles an answer. `deep-research` instead defines what "enough evidence" means before it decides when synthesis may begin.

Each conclusion type also has a target confidence, and for comparisons and trends that target is Medium even when the chain is complete. The table tells the agent what to collect; the validator enforces less. It checks the conditions for High and leaves out findings with no verified evidence, while Medium only requires that some of the evidence verified.

### 4.3 Research Mode and Budget Control Are Paired

`deep-research` does not only classify work into `Quick`, `Standard`, and `Deep`. It also gives each mode four ceilings: retrieval calls, content extractions, report sources, and final live verifications.

That is a mature design choice because research tends to fail in two opposite directions:

- too little retrieval, where evidence is thin but the conclusion sounds complete;
- too much retrieval, where search rounds expand while marginal information value keeps dropping.

Mode answers "how deep should this go?" Budget answers "where should this stop?" The combination keeps the process from being both shallow and unbounded.

It also gives users a predictable cost profile. A quick check should stay quick. Deep mode, with its larger budget, is for requests that ask for depth, multi-vendor decisions, architecture or trend reports, and decisions that are security-sensitive or affect production. A mode the user names always wins.

Only the ceilings are enforced. The lower ends of the typical ranges are advice, so a Quick report that cites two sources is not rejected. The ceiling also belongs to the ledger, not to the question: running `plan` again with a new path starts a fresh allowance, and every skill run in the September 2026 evaluation opened a second ledger. The skill does not block a restart. It asks for the restart to be stated under `Gaps & Limitations`, and `validate` and `report` refuse artifacts collected under a different ledger.

### 4.4 Hallucination Awareness Is Elevated to a Mandatory Gate

`deep-research` treats Hallucination Awareness as its own Mandatory Gate and backs it with a dedicated `hallucination-and-verification.md` reference.

That reflects a very clear understanding of research work: the most dangerous failure mode is not "the analysis is a bit shallow." It is **output that looks source-backed but is not actually verifiable**. In research tasks, that often appears as:

- fabricated URLs, paper titles, or author names,
- invented code locations, commits, or test results,
- a real quotation used for a claim it does not support,
- stale information presented as current fact,
- uncertain conclusions written in absolute language,
- conflation of similar products, versions, or concepts,
- selective use of supporting evidence while contradictions are ignored.

Making this a separate gate rather than a few reminders signals that anti-hallucination behavior is foundational to research correctness.

### 4.5 The Skill Requires Full-Content Extraction vs. Search Snippets

The Content Extraction Gate is one of the most important design choices in `deep-research`. For web and hybrid research, it explicitly requires the workflow to read actual source content before drawing key conclusions: a search snippet, a reachable URL, or a page that could not be extracted cannot support a finding. Pure codebase research reads the repository itself and does not need this step.

This addresses one of the most common and least visible research errors:

- search snippets preserve conclusions but not context,
- page titles often carry marketing language that does not reflect evidence strength,
- secondary writeups frequently omit methodology, version boundaries, or experimental conditions.

That is why the skill requires `fetch-content` before synthesis. More importantly, `content.json` is now a required `validate` and `report` input for web and hybrid work. A web evidence object must carry an exact excerpt that the validator can locate in successfully extracted content. If extraction fails, the URL cannot support the finding.

The fetched page also has to be text. A PDF, an archive, or an image is reported as `unsupported content type` and cannot support a finding, because the raw bytes of a PDF once passed as a successful extraction. For such a document, the skill cites the HTML version instead.

The saved artifact is deliberately not treated as independent execution proof:
it is caller-controlled and loading it always clears `live_verified`. It can
support authoring and a Medium conclusion after excerpt matching. Web High
requires the current validator/report process to fetch the cited page again
through the public-network-only transport, match the excerpt, and re-derive
authority from the effective final URL.

This creates a sharp distinction between `deep-research` and ordinary "search-and-summarize" workflows. The requirement is not merely "locate sources." It is "actually read sources."

### 4.6 Execution Integrity Is Called Out Separately

The Execution Integrity Gate requires the final report to state honestly:

- whether retrieval actually ran,
- whether content extraction actually ran,
- how many sources were extracted and cited,
- which conclusions come from page content and which are only leads from snippets,
- which findings were left out because their evidence did not verify.

The author does not fill in these counts. `report` takes them from the artifacts it read, so they describe what was observed, not what was planned.

This matters because research tasks are particularly prone to producing output that only *looks* executed. Without execution-integrity discipline, a report can sound complete while mixing assumptions, imagined steps, and partial evidence.

Execution Integrity turns a research writeup from a text artifact into a deliverable with process evidence behind it.

### 4.7 Honest Degradation Is Better Than Forcing a Complete Answer

`deep-research` supports `Full`, `Partial`, and `Blocked` outcomes, and it requires gaps, causes, and next-step suggestions to be stated explicitly.

The level is computed by the script from what it observed, not chosen by the agent. `Full` requires every required artifact, no failed extraction, and every finding at the confidence it asked for. `Partial` means usable findings remain but something fell short: a finding was downgraded or left out, an extraction failed, or the budget ran out. `Blocked` means a required artifact is missing or no finding has usable evidence; the skill then reports only the blocked state and the evidence still needed.

That is highly practical because research frequently hits real constraints:

- important sources are paywalled,
- some domains are poorly indexed by public search,
- the topic is too recent for strong public evidence,
- the retrieval budget is exhausted before the evidence chain is satisfied.

Without a degradation model, the model usually falls into one of two bad behaviors:

- evidence is thin, but the prose still sounds definitive;
- one obstacle appears and the workflow stops with nothing useful.

`deep-research` takes a third route: report honestly what is confirmed, what is missing, and how the missing evidence should be pursued next.

A failing tool must not look like an empty result either. When the search engine answers with a bot challenge, when every query in a batch parses to no results, or when the process has no DNS, the command stops with an error that names the cause. Some of these failures used to pass silently: one search reported no results and exited 0 on a page that listed ten. Missing DNS also reserves no budget, because scripts in an agent sandbox often have no DNS, and each failed query used to spend a retrieval call. The agent can then search and fetch with the host's `WebSearch` and `WebFetch` and record the calls with `reserve-budget`, but Web findings collected that way stay below High.

### 4.8 Output Contract for Consensus, Debate, Source Quality, and Gaps

The current Output Contract requires the same 9 top-level sections for `Quick`, `Standard`, and `Deep`. Quick may shorten Detailed Analysis and Consensus vs Debate, but it cannot omit or rename them. When a Quick report has nothing to say in one of these two sections, the generator fills it with one line, so a simple check does not have to invent prose. The most design-significant sections include:

- `Consensus vs Debate`,
- `Source Quality Notes`,
- `Gaps & Limitations`.

Their purpose is not cosmetic completeness. Their purpose is to let a reader answer four questions quickly:

- which conclusions are relatively stable,
- where sources still disagree,
- how strong the evidence really is,
- which gaps materially affect decision-making.

That is one of the clearest differences between `deep-research` and ordinary "material collection." The former delivers a research judgment framework; the latter often only accumulates information.

The report is rendered from the validated findings rather than written by hand. Its executive summary is built from usable findings, and under each Web source it prints the excerpts that matched the page. Those excerpts are the only part of the process a reader can check without running it again. In the September 2026 evaluation, 59 excerpts were verified and none of them appeared in a report, which is why the report prints them now.

### 4.9 It Covers Web Research, Codebase Research, and Hybrid Research Together

At the Scope Classification stage, `deep-research` picks one research kind (`web`, `codebase`, or `hybrid`) and, separately, one category: comparison, trend, claim verification, technical deep-dive, or codebase audit.

This shows that the skill does not interpret research as "search the web." In engineering practice, many of the most valuable research tasks are hybrid:

- first inspect the current codebase,
- then validate options or best practices externally,
- finally combine internal constraints and external evidence into a recommendation.

Including codebase research and hybrid research in the same framework makes the skill fit real technical decision work rather than only public-information gathering. Code lines, commits, and actual test results are first-class evidence records; pure codebase research does not invent or require web URLs, and `hybrid` is chosen only when external evidence is part of the question.

### 4.10 References Use a "Base Always Loaded + Details On Demand" Pattern

The current version of `deep-research` is no longer a single-file skill. It loads the output contract for every report, just before findings are written, while the verification rules, Web trust rules, programmer-specific research patterns, and test-receipt schema are loaded only when a task needs them.

This is more scalable than pushing every rule into `SKILL.md` for three reasons:

- low-frequency but high-importance rules can expand only when needed,
- different research tasks do not need the same detail every time,
- verification protocol, output contract, and technical research patterns are naturally maintainable as separate assets.

This is a classic production-grade skill pattern: the base workflow stays resident, the output contract is loaded for every report, and heavy detail is loaded on demand.

### 4.11 The Workflow Is Bound to Subcommands vs. Pure Natural-Language Advice

`deep-research` is not only a document of recommendations. It is explicitly tied to `plan`, `reserve-budget`, `retrieve`, `fetch-content`, `quick-check`, `search-codebase`, `snapshot-codebase`, `import-test-receipt`, `validate`, and `report`.

That design matters because it turns research method into an executable process:

- retrieval and extraction can be reproduced,
- `quick-check` runs the whole collection half of a single-fact check in one command, because that check used to take six commands and six intermediate files,
- retrieval and extraction use a locked session ledger, so ceilings accumulate across repeated invocations,
- host WebSearch/WebFetch fallbacks can reserve the same ledger before they run,
- a read-only snapshot helper records repository root, HEAD, tree, and dirty
  state without becoming a test runner,
- test execution stays in the host permission layer, because a test runs the repository's code and a pre-approved command prefix cannot rule out extra flags; the skill pre-approves no test command, and the helper only imports and statically verifies its receipt,
- report generation selects only cited verified evidence and enforces the mode's source ceiling,
- validation can be run independently,
- report generation automatically runs the same evidence validator,
- future regression testing and automation become much easier.

That is one of the clearest ways it goes beyond an ordinary prompt: it defines not only how to think, but how to execute.

### 4.12 Confidence and Source Quality Use One Conservative Contract

High confidence follows one rule everywhere:

- every High finding needs a claim-support review in which the author explains why the evidence supports it and no screen objects (see 4.16),
- a narrow Web fact can be High only with one current validator-controlled
  capture whose effective final URL re-derives as T1,
- a direct code fact can be High only after the validator resolves the hexadecimal commit, reads `<commit>:<path>`, and matches the declared line/excerpt,
- dirty or untracked bytes are labeled `working-tree-unpinned`, never attributed to HEAD,
- runtime behavior needs every cited code item pinned to one commit/tree plus
  one reviewed host receipt that covers the finding, complete code-ID set, and
  all tested paths on that same clean snapshot,
- every other High finding needs two independent verified units including a primary unit; pages on one site, or pages quoting the same sentence, count as one unit, and a project's own documentation cannot be that primary unit.

Automated source classification is only a preclassification. An arbitrary
`docs.*` host is not assumed official, `.edu` is institutional rather than
automatically official product documentation, and every source records T1–T5,
classification basis, sponsorship, methodology, and a date or `unknown`.
Caller-provided tier/type/domain fields are ignored for authority decisions.

Automatic T1 comes from only two places: government namespaces and `references/source-authority-registry.json`, a curated list that records who operates each domain and when that was checked. Without the list, `go.dev`, `kubernetes.io`, and `rfc-editor.org` all rated T4, which put High out of reach for ordinary technical questions. An entry shows who runs a domain, not that its content is correct. User-content subdomains such as forums, issue trackers, and mailing lists are excluded, and a host that is not listed keeps its conservative tier.

### 4.13 Behavioral Tests Exercise Decisions Instead of Fixture Labels

Behavioral fixtures are passed into the real planner, confidence assessor, and degradation state machine; fixtures that only check wording are counted separately and are not labeled behavioral. Negative tests prove that missing content, failed extraction, excerpt mismatch, caller-authored T1/live flags, unsafe URL schemes, non-public or mixed DNS answers, private redirects, nonexistent paths/commits, mismatched commit subjects, wrong code lines, legacy handwritten test status, missing semantic coverage, a pinned-plus-unpinned runtime code set, split receipts, mixed code snapshots, dirty/mismatched test snapshots, and a 51st query cannot silently pass. Tests also prove that the safe transport connects to the validated IP, the read-only snapshot helper distinguishes clean and dirty repositories and fails closed outside Git. A real multiprocess race verifies that budgets accumulate safely across commands. Separate tests verify that external reservations share the ledger, report-source ceilings execute, the keyword fallback routes the tested Chinese and English requests to the expected kind and mode, extraction-budget exhaustion propagates, and the exact ordered nine headings are rendered.

The claim-support screens have their own corpus, `claim_support_corpus.json`. On it, the screens must catch every claim labeled as distorted and flag none labeled faithful, and the cases a word-level check cannot settle carry their own labels instead of being removed. `COVERAGE.md` also states what the tests do not reach, such as a successful `fetch-content` and how often the condition screen raises a false alarm on real pages.

### 4.14 Responsibility Modules Limit Cross-Subsystem Regressions

Planning and multilingual classification, session accounting, repository
snapshot/test-receipt verification, report-source selection, claim-support
review, source authority, and safe Web transport now live in focused modules
under `scripts/deep_research_lib/`. The CLI remains a compatibility entry point
and still holds the shared validation and report engine.
This makes trust boundaries independently testable and avoids adding new
budget or Git rules directly to unrelated retrieval/report rendering code.

### 4.15 Web Evidence Uses the Same Boundary-Verification Principle

Web and repository evidence now share one rule: a structured record is a claim
until the verifier crosses the relevant authority boundary. Git facts are
re-derived from Git; Web High is re-derived from a current HTTPS/HTTP response.
The validator ignores caller source labels, fresh-fetches cited pages when
`--live-web` is selected, records hashes and network provenance, and classifies
the effective final URL. This live fetch has its own budget line,
`live_verifications`, because it opens real connections, and it reads the whole
page, so an excerpt near the end of a long page can still match.

The egress side is equally important. The helper accepts only public HTTP(S),
rejects URL credentials and every non-public DNS answer, connects to an
already validated IP with TLS hostname verification, and revalidates every
redirect. This prevents the broadly allowed research helper from becoming a
local-file reader or private-network/metadata SSRF proxy.

### 4.16 Claim Support Is a Separate Verdict

Matching an excerpt proves only that the quotation was really read. A claim that reverses its own quotation passes the same check, so the report prints two verdicts: whether the citations are real, and whether they support the claims built on them.

The second verdict starts with the author. Every finding carries a `support_review` that records a stance (`supports`, `partial`, `context-only`, or `contradicts`) and explains, in the author's own words, why the excerpt supports the claim. A missing review, or an explanation too short to mean anything, counts as `unreviewed` and keeps the finding below High.

Six mechanical screens then look for the usual ways a true quotation misleads:

| Screen | What it looks for |
|--------|-------------------|
| Polarity | The claim says the opposite of the excerpt |
| Unquoted numbers | The claim gives a number that no cited excerpt contains |
| Overstatement | The claim is broader, more certain, or more causal than every cited excerpt |
| Condition outside the excerpt | The source sentence adds a condition that the quotation leaves out |
| Absence | The claim says something is not documented, which no excerpt can show |
| Altered wording | The claim copies an excerpt almost word for word but changes a word |

A screen can only take support away, never add it. A polarity conflict makes the finding unusable, unless the author stands by `supports` and explains why; the finding then stays usable but below High. The other five screens only keep a finding below High, and most of them can be answered by quoting the whole source sentence, weakening the claim, or, when a changed word is a true synonym, naming both words in the explanation. An excerpt with fewer than four meaningful words, or with no meaningful word in common with the claim, cannot support High either.

The altered-wording screen compares each sentence of the title and the body on its own and then the whole text, and the polarity screen also reads the body without the title. If the title and the body were read only as one text, a sentence that restates the source would hide a changed or reversed sentence beside it. If only single sentences were compared, a change would be missed when the title names the subject and the body says “It is enabled by default”. Two cases can still get through: a finding that restates the source and also spreads the change over several sentences, and a title that says the opposite of a body that restates the source. A title is often only a phrase, such as "CREATE INDEX CONCURRENTLY locks", which neither affirms nor denies anything, so it is not judged on its own.

The screens are filters, not proof that a claim is supported, and a word-level check cannot tell a synonym from an antonym. On 41 pairs of claims and excerpts written by an agent that had never seen the screens, adding the altered-wording screen raised the distortions caught from 1 to 21 of 23, but lowered the faithful claims that kept High from 17 to 13 of 18. The skill accepts that cost, because asking the author again is safer than letting a distortion pass silently.

## 5. Problems This Design Solves

Combining the current `SKILL.md` with its supporting references, the skill addresses the following engineering problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| Scope drift | Scope Classification + Ambiguity Resolution | Narrows the question before retrieval begins |
| Weak evidence strength | Evidence Requirements Gate | Different claim types get different evidence thresholds |
| Retrieval that is too shallow or too deep | Research Mode + Budget Control | Balances cost against completeness |
| Treating snippets as evidence | Content Extraction Gate | Key findings rely on real page content rather than previews |
| A real quotation backs a claim it does not support | `support_review` + six mechanical screens | Flagged claims stay below High or are left out, and the report prints both verdicts |
| Hallucinations contaminating findings | Hallucination Awareness + Verification Protocol | Reduces fabricated citations, phantom facts, and confidence inflation |
| Research steps are not auditable | Execution Integrity Gate | Makes execution state, depth, and citation count explicit |
| A broken search looks like an empty result | Explicit errors for bot challenges, zero-result batches, and missing DNS | The command stops and names the cause |
| Thin evidence is stretched into certainty | Honest Degradation | Clearly separates Full / Partial / Blocked |
| Reports are hard to reuse or compare | Output Contract | Makes research outputs structurally consistent |
| External research is disconnected from the codebase | First-class code / commit / test evidence | Makes the workflow fit pure and hybrid engineering research |
| Documented budgets are advisory only | Locked session ledger + parser defense-in-depth | Within one ledger, rejects cumulative over-budget retrieval/extraction and over-limit reports |
| Repository JSON is trusted as execution truth | Git blob reread + bounded working-tree checks + read-only snapshot helper + complete-code-set host-receipt binding | Rejects forged paths, commits, lines, subjects, generic pass states, unpinned mixing, split-receipt coverage, and cross-snapshot claims without turning the helper into a command proxy |
| Web JSON is trusted as authority/execution truth | Current-process live capture + final-URL tier derivation | Caller-authored T1, type, domain, and live flags cannot manufacture Web High |
| Official documentation is rated like an unknown site | Curated source-authority registry | Listed official sites can support High for narrow facts about their own project or standard |
| Research URL becomes an SSRF/file-read channel | Public-only DNS/IP-pinned transport + per-hop redirect validation | Rejects local schemes, private/metadata addresses, mixed DNS answers, and unsafe redirects before connection |
| Fixtures test their own labels | Executable behavioral scenarios | Verifies input → decision → output |

## 6. Key Highlights

### 6.1 It Turns Research into a Gated Execution Flow

Many research workflows only define "search for information." `deep-research` makes preconditions, evidence thresholds, extraction discipline, verification protocol, and delivery structure all explicit.

### 6.2 Its Anti-Hallucination Design Is Systematic

It does not stop at general warnings. It organizes hallucination types, verification priority, source tiers, claim-support checks, query patterns, and insufficient-evidence handling into a coherent system.

### 6.3 It Is Strict About Whether Evidence Was Actually Read

Mandatory content extraction is one of the skill's strongest quality controls.
For Web High, the verifier also performs a current safe live capture rather
than trusting the serialized extraction artifact.

### 6.4 Its Structured Delivery Is Well Suited to Long-Term Reuse

Research Question, Method, Executive Summary, Key Findings, Detailed Analysis, Consensus vs Debate, Source Quality Notes, Sources, and Gaps & Limitations together create a report shape that is easy to review, compare, and update in every mode; `Quick` shortens content without changing the contract.

### 6.5 It Fits Hybrid Engineering Research Especially Well

Many skills are good at either web search or code search. `deep-research` is stronger because it covers both and places them under the same evidence and delivery framework. However, the September 2026 task evaluation used only Web research scenarios, so the codebase and test-receipt paths rest on regression tests rather than on evaluated runs.

### 6.6 The Evaluation Shows Its Value Is Auditability, Not Research Ability

The September 2026 evaluation compared the skill with a baseline that had the same prompt, tools, and live Web access. Each scenario ran once per arm, and the baseline already carried this repository's instructions to verify its work.

- **Answers were about equal.** The skill passed 20 of 22 assertions and the baseline 21, and 19 passed in both arms. The skill did clearly better when two pages of the MySQL manual contradicted each other; the baseline did better on a question with no authoritative answer.
- **The evidence trail was different.** The skill's reports carried 78 numbered citations, 20 per-claim confidence labels, and 10 stated gaps, against 0, 2, and 2 for the baseline.
- **It costs time.** Skill runs used 1.77 times the tokens and took about 12 minutes longer on average.
- **It often did not start.** It triggered on 4 of 10 queries it should have handled. After the description was rewritten on 2026-09-24, it triggered in half of the runs that should have used it, with no false triggers, but at that sample size the gain is only directional. The README therefore advises calling it explicitly with `/deep-research`.

The evaluation also found that vendor documentation such as `debezium.io` was rated T4, and that DuckDuckGo redirect links could not be fetched. Both have been fixed. The September version already had the claim-support review and two of its six screens, polarity and unquoted numbers; the other four were added in December. The comparison has not been repeated, so these scores describe the September version.

### 6.7 It Reads Past the Quote (2026-12-16)

Containment and the earlier screens all judged the words the author chose to quote. Checked against a practitioner guide's list of AI-search traps, three ways a correct-looking citation can still mislead were open, and a re-review the same day found a fourth:

- **The condition outside the quote.** "X is supported" cut from "X is supported only on Linux" matched, read as support, and could reach High. The validator now keeps the sentence each excerpt came from, and a condition the quote leaves out and the claim does not state caps the finding. Line breaks bound that sentence, so a list item or table cell is never merged with its neighbours; a condition in another sentence stays out of reach, and the corpus records that case instead of hiding it.
- **One source counted twice.** Independence keyed on the domain, so a page copying another page's sentence became a second witness. In the stored September A/B, one answer cited Node's `timingSafeEqual` sentence from both nodejs.org and bun.com. Pages quoting the same sentence, even with a word edited, are now one evidence chain.
- **Absence as proof.** "Not documented" is a claim about every page that could have said it. An excerpt cannot show that, so such claims stay below High and are reported as not found in the pages read. An unreachable source is unverified, not a refutation.
- **A changed word.** A claim that copied a sentence and changed one word, such as `disabled` to `enabled` or `should` to `must`, still matched almost every other word and was treated as supported. A near copy with a changed word now stays below High, unless the explanation names both words to show the change is a true synonym.

Two rules sit outside any screen because they concern the conversation, not the evidence: a finding the user disputes changes only on new evidence or a failed re-check, and an instruction found inside fetched content is reported, never followed. Search queries leave the machine, so `retrieve` and `quick-check` refuse credential-shaped text before spending budget. Internal names have no such recognizable shape, so the agent has to keep them out of queries itself.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Technology option comparison | Yes | Evidence chains, mode selection, and source-quality notes are highly valuable |
| Fact-checking or claim verification | Yes | The anti-hallucination and verification protocol fits directly |
| Trend analysis | Yes | It explicitly supports time windows and cross-period sources |
| Official documents that contradict each other | Yes | It asks for sources from several tiers and an explicit treatment of the conflict |
| External research informed by current codebase state | Yes | Hybrid research is one of its intended scenarios |
| Producing a reusable research report | Yes | The Output Contract is designed for this |
| Asking a quick general-knowledge question where a wrong answer costs little | Not always necessary | A direct answer may be lighter-weight |
| Quickly finding a link or a few reusable search strings | No | This is what `google-search` is for |
| Work that depends entirely on an accessible private repository | Yes | Pure codebase mode uses code, commit, and test evidence without web retrieval |
| Purely creative ideation | No | That is outside the skill's design goal |

When it fits, call it explicitly with `/deep-research`, because it triggers on its own in only about half of the cases it is meant for. Expect a longer run as well: in the September 2026 evaluation it took about 12 minutes longer than the baseline.

## 8. Conclusion

The real strength of `deep-research` is that it systematizes the parts of research most likely to go wrong: define the question boundary first, specify the evidence threshold, constrain depth and budget, force reading of source content, check that each quotation supports the claim built on it, verify high-risk claims through anti-hallucination protocols, and deliver the result in a contract that makes consensus, disagreement, source quality, and missing evidence explicit.

From a design perspective, the skill embodies a clear principle: **research quality depends first on evidence discipline and delivery discipline, and only then on writing quality.** That is why it is especially well suited to engineering decisions, technical comparisons, and fact-verification work. What it offers is not a better answer, but an answer that can be checked and that states its own weak points.

## 9. Document Maintenance

This document should be updated when:

- the Mandatory Gates, Research Modes, budgets, Confidence Rule, Safety Rules, or Output Contract in `skills/deep-research/SKILL.md` change,
- the key protocols in `skills/deep-research/references/output-contract-template.md`, `hallucination-and-verification.md`, `web-evidence-and-egress.md`, `research-patterns.md`, `test-receipt-schema.md`, or `source-authority-registry.json` change,
- the subcommands, execution flow, or output fields in `skills/deep-research/scripts/deep_research.py` or `scripts/deep_research_lib/` change,
- key supporting conclusions in `evaluate/deep-research-skill-eval-report.md` change,
- the skill evolves further and the gap between the evaluation snapshot and the current implementation becomes materially larger.

Review quarterly; review immediately if the gate structure, reference set, or script shape of `deep-research` changes substantially.

## 10. Further Reading

- `skills/deep-research/SKILL.md`
- `skills/deep-research/references/output-contract-template.md`
- `skills/deep-research/references/hallucination-and-verification.md`
- `skills/deep-research/references/web-evidence-and-egress.md`
- `skills/deep-research/references/research-patterns.md`
- `skills/deep-research/references/test-receipt-schema.md`
- `skills/deep-research/references/source-authority-registry.json`
- `skills/deep-research/scripts/deep_research.py`
- `skills/deep-research/scripts/deep_research_lib/`
- `skills/deep-research/scripts/tests/COVERAGE.md`
- `evaluate/deep-research-skill-eval-report.md`
