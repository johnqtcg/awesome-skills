---
title: google-search skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# google-search Skill Design Rationale

`google-search` is a search-and-verification framework that turns "help me look this up" into a disciplined retrieval workflow. Its core idea is: **the goal of search is to first determine what the user is actually trying to know, what level of evidence the conclusion requires, which language and source path are appropriate, and how far the search should go before stopping, and then deliver the result with confidence labels, degradation status, and reusable queries.** That is why the skill turns Scope, Ambiguity, Evidence, Language, Source Path, Mode, Budget, and Execution Integrity into one explicit flow: the first six are settled before the first query, Budget applies while searching, and Execution Integrity applies when the answer is written.

## 1. Definition

`google-search` is used for:

- factual lookups and current-status verification,
- official docs, standards, and release-note retrieval,
- programmer search such as error debugging, API docs, GitHub code search, and RFC lookup (Stack Overflow queries are handed to the user, because the search tool cannot reach that site),
- technical comparisons, tool selection, materials discovery, and public-information gathering,
- any search task where source support and uncertainty handling matter, unless every claim must be traceable to a quoted excerpt, file line, or test; that is the job of `deep-research` (see section 7).

Its output is not only the answer. It also includes:

- the active execution mode,
- the degradation level,
- a conclusion summary,
- evidence-chain status (Standard / Deep mode),
- key evidence and source assessment (Standard / Deep mode),
- confidence and source-tier labels for key numbers,
- reusable queries,
- and, in Standard / Deep mode, often a gate-execution summary.

From a design perspective, it is closer to a search-operations discipline framework than to a prompt that simply knows how to use Google.

Despite the name, the agent's own searches do not run in Google. They go through Claude Code's `WebSearch`, which is a different engine. The Google queries are what the skill hands back, so that the user can continue in Google (see 4.22).

## 2. Background and Problems

The main problem this skill addresses is not that models cannot search. It is that search tasks often fail structurally in a few predictable ways:

- the model can find sources, but does not define the evidence standard first,
- it can synthesize information, but does not label uncertainty or source tier,
- it can answer the question, but leaves no reusable or reviewable search trail.

The failures the skill is built to prevent fall into nine categories:

| Problem | Typical consequence |
|---------|---------------------|
| Search scope is not classified first | Fact lookup, tutorial search, debugging, and technology comparison all get handled with the same strategy |
| No evidence chain is defined | Secondary summaries get presented as if they support primary conclusions |
| Mode and budget are not distinguished | Simple tasks are over-searched, complex ones are under-searched |
| Ambiguity is not resolved | Queries go down the wrong path from the start |
| Official, primary, and third-party sources are mixed without ranking | Vendor docs, competitor blogs, and SEO pages get treated as equivalent |
| Honest degradation is missing | Evidence gaps get hidden behind fully confident language |
| Reusable queries are omitted | The user cannot continue or audit the search path |
| Snippets are mistaken for verification | Search previews get treated as confirmed source content |
| No search is run and the answer comes from memory | The answer may be right, but the user has no source to check, and outdated facts go unnoticed |

The design logic of `google-search` is to make "what level of conclusion does this search need?" explicit before deciding "how should the search be executed and when should it stop?"

## 3. Comparison with Common Alternatives

It helps to compare the skill with a few common alternatives:

| Dimension | `google-search` skill | Asking a model to "search this for me" | Doing a few ad hoc searches manually |
|-----------|-----------------------|----------------------------------------|-------------------------------------|
| Task classification | Strong | Weak | Weak |
| Evidence-chain discipline | Strong | Weak | Weak |
| Mode and budget control | Strong | Weak | Weak |
| Source-path ranking | Strong | Medium | Weak |
| Confidence and source-tier labeling | Strong | Weak | Weak |
| Honest degradation | Strong | Medium | Weak |
| Reusable queries | Strong | Weak | Weak |
| Auditability of the search process | Strong | Weak | Weak |

Its value is not only that the answer looks more research-like. Its value is that it turns search from one-off link gathering into a workflow that can be reviewed, reused, and continued.

The table compares how the work is done, not how accurate the answers are. In the live comparisons so far, the same model without the skill passed most of the checks just as well (see 6.6). The closest relative in this repository is `deep-research`: it keeps a citation for every claim and checks the quoted text, while `google-search` stops at "a page I opened says so" (see section 7).

## 4. Core Design Rationale

### 4.1 It Classifies Scope Before Writing Queries

The first gate in `google-search` is Scope Classification. It requires the request to be mapped first into one primary category:

- Information,
- Knowledge,
- Documents,
- Materials,
- Tools,
- Public-information lookup,
- Government,
- Health,
- Finance,
- Programmer search.

Each category names the pattern section it selects (`query-patterns.md` § Tools and Software, and so on), so the classification is consumed rather than logged. Until 2026-12-15 the gate also asked for one of four goals (Know / Learn / Create / Complete a task); no rule downstream read the goal, so it was removed.

This is critical because different search categories require different query patterns and different source hosts. "Latest company update" needs recency and official statements. "Go error debugging" needs the exact error string, the official docs, and the project's GitHub issues, while the Stack Overflow query goes to the user. "Framework comparison" needs benchmarks with disclosed methodology. If the classification is wrong at the start, the rest of the search can be directionally wrong even if the queries look competent.

### 4.2 The Ambiguity Gate Stops Only When the Readings Lead to Different Sources

The skill says **STOP and ASK** only when the possible readings would send the search to different sources — an ambiguous entity, or a request that maps to categories with disjoint sources. Anything else (an unstated time scope, "know" versus "learn") becomes a stated assumption in the first line of the answer, because a question costs the user a round trip and an assumption costs one sentence.

This is a strong design choice because one of the biggest wastes in search is not failure to find results, but searching the wrong thing efficiently. Examples include:

- "Apple" meaning the fruit or the company,
- "Redis" meaning concepts, tuning, troubleshooting, or product selection.

"Latest" is different. It may mean today, this quarter, or the newest major version, but that is only an unstated time scope, so the skill picks the most likely reading, states it as an assumption, and searches.

So the skill does not treat clarification as politeness. It treats it as a cost-control gate that prevents misframed search from propagating downstream.

### 4.3 The Evidence Requirements Gate Is the Skill's Central Axis

One of the most distinctive parts of `google-search` is that it requires a minimum evidence chain to be defined before query construction.

Depending on the conclusion type, it first decides what must exist, for example:

- a single fact, including a number its own publisher sets (such as a documented default), needs at least one official or primary source,
- a best-practice recommendation needs one official basis plus one practitioner report,
- a number that is measured or estimated (such as a market size or a benchmark) needs one primary dataset plus one independent cross-check,
- a technology comparison needs at least two independent benchmarks with methodology,
- identifying a person or entity needs at least two independent public records that match,
- a disputed or fast-moving topic needs 3+ sources from different tiers plus conflict resolution.

This design matters because it defines "what kind of evidence is worthy of supporting this conclusion" before deciding "what should I search for?" That keeps the skill from stopping early just because several results appear relevant. The later steps use the same chain: the search may stop once it is satisfied, the degradation level is judged against it (see 4.9), and Quick mode fits only its single-source row (see 4.23).

### 4.4 The Language Gate Exists vs. Defaulting to English

Many search workflows silently default to English, but `google-search` makes Language Detection a separate gate and requires an EN / CN / Both decision.

This is a strong design choice because:

- global technology, RFCs, vendor docs, and standards usually belong to English-first search,
- China-specific policy, domestic company information, and Chinese community experience require Chinese-first search,
- many engineering questions need both English official docs and Chinese production experience reports.

This is also why the skill conditionally loads `chinese-search-ecosystem.md`. That reference is not just a bundle of Chinese query examples. It encodes an important operational fact: Google is not the whole Chinese content world, and some WeChat, Xiaohongshu, Douyin, and Baidu-native content should not be forced through Google at all.

### 4.5 The Source Path Gate Prioritizes the Source Over Commentary

`google-search` defines a clear source ranking:

1. official site, official account, original publisher, original document,
2. primary data, paper, PDF, filing, release notes, standards body,
3. reputable media or institutions that cite original material correctly,
4. high-quality specialist communities or vertical sites,
5. aggregators, reposts, SEO pages, and summaries.

The ranking is written only in this gate. `source-evaluation.md` refers to it, and the same order decides which source to follow when two of them conflict.

This solves a common search illusion: highly ranked search results are not necessarily strong evidence. The core preference of the skill is "go to the source first, then read commentary if needed." That makes it especially effective for:

- official documentation retrieval,
- version, release, and status verification,
- policy, statistics, or number-heavy conclusions that require traceable origins.

A domain that looks authoritative is not enough either. The tier belongs to the publisher, not to the domain suffix, because compromised `.gov` subdomains host spam PDFs. When the right source family is obvious, the skill limits the search to its hosts from the start.

### 4.6 It Explicitly Separates Quick, Standard, and Deep Modes

`google-search` does not treat every search task as the same type of work. It auto-selects, or accepts from the user, one of three modes:

- Quick,
- Standard,
- Deep.

Each mode carries a different search budget and output requirement.

This is a mature design because search tasks genuinely differ in cost and rigor:

- Quick fits simple factual questions with likely definitive answers,
- Standard fits most default search tasks,
- Deep fits high-conflict, multi-source comparison, and research-style work.

Quick is short, but it drops no mandatory field. Its four lines hold the mode and degradation level, the answer, the key numbers with their labels and source, and the reusable queries. SKILL.md spells this out because an earlier version only said to cut the metadata when it was longer than the answer. In a trial run, the agent then gave a correct answer with no labels, no source URL, and no reusable queries.

In the March 2026 evaluation, all three answers with the skill stated a mode and a degradation level, and none of the three without it did. That shows the format is followed, not that the search was better: these fields are defined by the skill, and the answers were equally correct in both arms. The skill's increment here is not "searching better" in raw content terms; it is making the search state explicit and reviewable.

### 4.7 The Budget Control Gate Forces Search to Stop

Many searches fail not because too few queries were run, but because the search continued too long without admitting that the framing was wrong. `google-search` sets bounded budgets:

- Quick: 2,
- Standard: 5,
- Deep: 8.

The budget is an upper limit: the search may stop as soon as the evidence chain is satisfied. SKILL.md's mode table also gives a usual range for each mode, 1–2, 3–5, and 5–8 queries. Whatever the mode, the agent must run at least one (see 4.8).

If the budget is exhausted without sufficient evidence, the workflow must stop and report:

- what was found,
- what is still missing,
- what next strategy is most likely to close the gap.

This is especially important because it turns "stopping the search" into a governed decision rather than an arbitrary interruption. The reference `ai-search-and-termination.md` reinforces the same principle: after 8 queries, the problem is often framing, not insufficient clicking.

### 4.8 The Execution Integrity Gate Distinguishes Snippets from Verification

The skill is very strict about execution integrity:

- unexecuted queries must not be presented as executed,
- unopened pages must not be presented as verified,
- snippets must not be treated as full-page confirmation,
- a filter must not be reported as applied unless the hosts in the results show that it was,
- the skill's own files must not be used as a source.

This is important because search tools create a strong illusion of completion. A preview snippet can feel like source verification even when the underlying page was never opened. The text that `WebSearch` returns is a summary written by the tool, so it counts as a snippet too.

That is why the skill insists on distinguishing:

- "I found X"
- from "the search snippet mentions X."

What it protects here is not wording nuance. It is evidentiary discipline.

The rule against using the skill as a source comes from a real run. In the first valid live run, on 2026-09-24, the agent answered a question about `after:` from the skill's own reference file, ran no query, cited no URL, and still declared `Full`. The skill now requires at least one query in every mode, and a `Full` verdict must rest on a page opened in the same session.

### 4.9 Honest Degradation Is One of the Skill's Core Abilities

`google-search` does not allow evidence gaps to be hidden behind confident language. Instead it requires explicit degradation into:

- **Full**: every link of the evidence chain is satisfied, and the sources directly answer the question that was asked.
- **Partial**: a link is missing, or the sources answer a neighbouring question. The answer is qualified and names the gap.
- **Blocked**: the budget ran out without any relevant evidence, or the content is behind a paywall or inside a closed platform such as WeChat. The answer says what was not found and where to look next.

This is a very high-value design choice. In many search tasks, the highest-quality outcome is not "the most complete-looking answer," but "a clear statement of which parts are confirmed, which are only partially supported, and which could not be verified."

In the March 2026 evaluation, the Deep-mode comparison of Gin / Echo / Fiber is a good example. With the skill, the answer was marked `Partial` and named two gaps: the TechEmpower figures came from a third-party reading, and no production cases from named companies were found. Without the skill, the comparison was still strong and also lacked such cases, but it did not say so.

Later live runs narrow this claim. With the same model in both arms, the model without the skill also declined honestly when a question had no findable answer. What the skill adds is an explicit level and the name of the missing link.

The decision tree asks its questions in a fixed order, and the order is the design (this reasoning lived in SKILL.md until 2026-12-15; SKILL.md now keeps the rule and a two-sentence summary):

- **Total failure first.** Every Blocked case is also a case of an unsatisfied evidence chain, so testing the chain first would route "budget exhausted, nothing found" to Partial and leave Blocked unreachable — and a Partial promises a qualified answer, which is exactly what does not exist.
- **The chain before the sources.** A strong source answering an *adjacent* question is the most common way a Partial gets mislabelled Full: Gate 3 asked for an official basis plus a practitioner report, one of the two is missing, and the official page that does exist is about something else. Standard and Deep chains usually have two or three links, so judging only the strongest source cannot show the chain is complete.
- **The final branch** matters for rows whose chain is not official-tier at all: a technology comparison is Full on two independent benchmarks with disclosed methodology, at target confidence `Medium`.

### 4.10 It Requires Dual Labels for Key Numbers

`google-search` requires each key number to carry its date and both:

- a confidence label,
- and a source-tier label.

This is a strong discipline because numeric claims are often where search results become most misleading. A statement like "735,000 RPS" is not enough unless the answer also says:

- whether the number comes from an official source, primary dataset, or third-party interpretation,
- and whether the confidence should be High, Medium, or Low.

This lets the user distinguish immediately between:

- "a number clearly provided by an official or primary source,"
- and "a number interpreted secondhand from a benchmark page."

In the March 2026 evaluation, all three answers with the skill gave their key numbers both labels, and none of the three without it did. As in 4.6, that shows the format is followed, not that the numbers are more accurate.

### 4.11 Reusable Queries Are Part of the Deliverable

The skill does not treat the answer as the end of the search. Every answer hands back copyable queries in Google syntax: at least two in Quick mode, three in Standard, and five in Deep. A query the agent did not run is marked `not run`.

This is practical because search answers are rarely one-time consumables. The user often still needs to:

- continue verifying,
- rerun the search with a different date window,
- hand the search path to a teammate,
- run a query that the agent could not, because the search tool cannot reach sites such as Stack Overflow or Reuters (see 4.22).

Reusable queries are what make the result operational rather than disposable. In the March 2026 evaluation, none of the three answers without the skill included them.

### 4.12 References Are Strongly Conditional

The references in `google-search` are clearly layered:

- `query-patterns.md` loads for Standard and Deep (until 2026-12-15 it loaded "for every search task", so a four-line Quick answer read about 37 KB of instructions; Quick now loads no reference), except for a programmer search,
- `programmer-search-patterns.md` loads only for programmer search, and since 2026-12-23 on its own: it used to be read together with `query-patterns.md`, 47 KB in total with SKILL.md, a third of it unused; the pair is now about 33 KB,
- `google-syntax.md` loads only when a reusable query needs an unusual operator, or when the user asks what an operator does,
- `source-evaluation.md` loads for source assessment or conflict handling,
- `ai-search-and-termination.md` loads when deciding whether to stop or escalate,
- `high-conflict-topics.md` loads only for high-conflict or fast-changing events, such as wars, elections, disasters, and market moves,
- `chinese-search-ecosystem.md` loads only for Chinese or China-centric tasks,
- `worked-examples.md` loads only when the agent is unsure what a finished report looks like.

The routing is stated once, in the References table at the top of SKILL.md. It used to be stated three times — a table at the top, "Read `references/...`" lines in three of the eight gates and in the Workflow section, and a "Load References Selectively" list at the end — and the copies had started to disagree about what loads when.

This shows that the skill is deliberate about token-cost control. Not every search needs war-reporting rules or Chinese ecosystem guidance, but when the scenario requires them, those rules become important. This "core rules always present, heavy context only on demand" structure is a key part of the skill's scalability. A test caps the size of SKILL.md and of what a Standard search reads, so that neither grows back unnoticed.

### 4.13 Content Access Resilience Is a Necessary Design Layer

The skill also handles a practical limitation: `WebFetch` does not always work against Cloudflare, WAF-protected, or JS-heavy sites.

So it defines a fallback chain:

1. Firecrawl, if the `firecrawl-scrape` skill is available,
2. snippet-only mode,
3. telling the user which platform to search directly.

Firecrawl sends the URL to an outside service, so the user is asked first; a non-interactive run goes straight to snippet-only mode.

In snippet-only mode the skill requires:

- degrading to `Partial`,
- naming which pages could not be fully accessed,
- lowering confidence accordingly,
- and providing the direct URL.

This is mature design because it treats tool limitations as part of the workflow rather than as an exceptional afterthought.

### 4.14 Operator Vocabularies Are Perishable, So They Are Graded Rather Than Listed

The most perishable content in a search skill is the operator vocabulary it teaches, and two forms of decay showed up at once.

GitHub's searches have different qualifier sets, and two of them matter here: code search and repository search. A merged list produced `filename:go.mod` and `stars:>100` as code-search examples; neither qualifier exists in code search, and neither raises an error — GitHub reinterprets an unknown qualifier as ordinary search text, so the query silently returns junk instead of failing. The two are now documented separately, with a do-not-use table naming the invalid qualifiers and the substitution for each. A separate lint rule fails if the table stops naming `filename:` or `stars:`.

Google documents only a few operators. Presenting `allintitle:`, `intext:`, and `define:` next to `site:` implies they are equally dependable, and they are not. `+`, `link:`, `related:`, and `cache:` are no longer supported, and `imagesize:` works only in Google Images. Operators are therefore graded Tier A (documented), Tier B (undocumented but generally working), Tier C (unreliable or removed). The grades apply only to the queries handed to the user. They do not apply to a query the agent runs, because in `WebSearch` these operators are not a filter (see 4.22).

`google-syntax.md` also records what `before:` and `after:` actually filter: the document's last-updated time, not the date of the event. A 2019 tutorial re-published today passes `after:2026-01-01`, while a correct 2024 specification page that nobody has touched fails it. Using those operators as proof of currency rather than as noise reduction is how a stale answer acquires a confident date. The date therefore has to come from the page itself.

The domains in example queries can be wrong too. A check of every `site:` value on 2026-09-24 found several mistakes. For war casualties, for example, the skill had named `redcross.org`, which is the American Red Cross; the international committee is at `icrc.org`. The skill's linter (see 4.17) now accepts only domains on a list that records how each one was verified. A list of known-bad domains would catch only the mistakes that someone had already noticed.

### 4.15 Prepared Queries and Executed Queries Are Separate Budgets

Quick mode allowed two queries while the workflow demanded "at least three variants". Both rules were right about different things; stating them in the same units made them contradictory. The budget now governs *executed* queries only. Variant preparation is separate. Standard and Deep prepare all three variants: Primary (the question in natural words), Precision (an exact phrase plus a domain limit), and Expansion (synonyms and other terminology). Quick prepares only the first two, since it can run at most two. A prepared-but-unrun variant is delivered as a reusable query marked `not run`. That keeps the value of the extra variant without letting an unexecuted query pose as evidence, which is exactly what the Execution Integrity gate exists to prevent.

### 4.16 Label Sets Are Closed and Defined in Exactly One Place

The dual-label rule in 4.10 only works if the label values are fixed, and they had drifted into three versions: the Output Contract enumerated one tier list, `source-evaluation.md` enumerated a different one ending in "or another clearly named tier", and a worked example used `Medium-High` and `Mixed official + practitioner` — values on neither list. An open enum is not a label system, it is a naming convention.

Both lists are now closed: `High` / `Medium` / `Low`, and six source tiers including `Practitioner report`. Both are defined in SKILL.md, the confidence values in Gate 3 and the source tiers in the Key numbers row of the Output Contract, because a Quick answer must label its numbers and loads no reference file. `source-evaluation.md` explains which label fits a number and refers to those lists instead of restating them. A lint rule fails if the tier list appears in a second file. A number that fits none of the labels is not presented as settled. When a number rests on two tiers, the rule is to label the weaker one. That rule is what forced the second worked example to be rewritten: pairing a genuine vendor page about connection-pool knob semantics with a blog's sizing formula does not make the formula official. The honest verdict is `Partial`, with the missing evidence link named and the formula labeled `Practitioner report` / `Low`.

### 4.17 Tests Must Distinguish a Recommendation from a Warning

The regression suite matched keywords against one concatenated blob of `SKILL.md` plus every reference file. That shape cannot observe correctness: `assert "filename:" in ALL_CONTENT` passed while the docs recommended the qualifier, and passed again after it moved into a do-not-use table. Two such assertions made the error load-bearing — correcting the syntax would have broken the tests.

Checks are now bound to the smallest scope that contains the claim (file, then section), can forbid patterns as well as require them, and are backed by a semantic linter whose every rule is proved to fire on a mutation that reintroduces the specific defect it targets. One rule fails if the do-not-use table stops naming `filename:` or `stars:`. Others return `unknown` instead of passing when the input does not let them decide, for example when there is no executed-query list to compare against, when a GitHub query has not declared its engine, or when a Standard report with one source does not say what type of claim it settles. A check that cannot see its subject must say so.

A keyword in the right section still cannot tell a rule from its reverse: "never X" and "X is allowed" both contain X. On 2026-12-29, 77 rules were reversed one at a time, and 72 of them left every test green. Now 59 sentences are compared whole and six tables row by row. That is a selection, not every rule: a review then reversed 24 rules outside the first selection, and 23 of them went unnoticed. They were added, but a rule that has no such test can still be reversed without a failure.

All of these checks are offline and read only text. The agent does not run the linter when it answers: SKILL.md never asks for it. It is a maintenance tool for the skill's own files and for recorded answers. The checks can show that the instructions agree with each other and that a submitted report follows the output contract. They cannot show that the agent chose the right mode, ran the queries it lists, opened the pages it cites, or gave a correct answer. Only a live run can show that, which is what the evaluation in 4.19 is for. Real answers have also corrected the linter: on the answers from a December 2026 run, it reported errors for queries that were only being handed to the user. It now counts a query as executed only when it appears in a list labelled as executed, and some of those answers are now test data.

### 4.18 When Intent Is Undecidable, Require a Declaration Instead of Guessing

A second review pass found the linter itself failing open in the same shape it was built to catch. The clearest case: `language:go errgroup stars:>100` produced no findings. The engine had been *guessed* from the qualifiers, and `stars:` made repository search the obvious guess — a reading under which the query is entirely valid. But that string is also exactly what someone writes when they wanted code from popular projects and did not know `stars:` is unavailable in code search. Both readings are consistent with every character of the input.

Widening or narrowing the detector cannot fix this, because the missing information is not in the query — it is the author's intent. So the skill now requires GitHub queries to carry `[github-code]` or `[github-repo]`, and an undeclared one is reported `unknown` with the guess named. Declared as code search, the same query correctly fails on `stars:`; declared as repository search, it correctly passes.

The general rule: when two readings of an input are equally valid and lead to different verdicts, a checker must not pick one. Either the format carries the disambiguator, or the verdict is `unknown`. Silently choosing is how a checker reports green on the case it was written for.

### 4.19 An A/B That Varies Two Things Measures Neither

The forward eval harness written for 4.17's behavioural gap shipped with the defect it was built to expose. Its control arm ran with `--tools ""`:

- with-skill: skill loaded, search tools available
- without-skill: no skill, **and no way to search**

So the delta measured "skill plus a search tool" against "model priors" — for a *search* skill, close to meaningless. The control arm could not cite a URL or check a qualifier against a live source however good its instructions would have been, which guarantees a delta on exactly the criteria that look most like evidence. It read as rigorous because the arms were labelled `with_skill` and `without_skill`; the labels described the intent, not the manipulation.

The fix is one shared tool grant passed to both arms, with the prompt as the only difference, asserted by a test that fails if any branch varies the command by arm. Three smaller corrections came with it: a run with zero wins now exits INCONCLUSIVE rather than success (no losses is not evidence of benefit), repeats are aggregated by majority instead of trusting one sample of a stochastic model, and call order is shuffled so run-time drift cannot land on one arm systematically.

Sharing the tool grant was still not enough. The harness ran in a permission mode that denies every tool not approved in advance, so each search in both arms was refused, and a run would have compared two arms that could not search. The harness now checks its conditions instead of assuming them. It reports a run as incomplete, and does not grade it, when a tool was denied, when the arm with the skill never opened SKILL.md, or when either arm opened another copy of the skill.

The first valid run, on 2026-09-24, is worth recording because it is not flattering. It covered eight scenarios, with Sonnet in both arms and only one sample per arm, so it shows a direction, not a result. Of 28 checks, the skill won two and lost none. One failed in both arms, and the other 25 passed in both, including the questions with no findable answer, which the model without the skill declined just as honestly. The harness calls such checks **uninformative**: with search capability held constant, the skill adds nothing measurable to what a capable model can already do. Where the two arms do differ is described in 4.21 and 6.6. Building a fixture set that makes the skill win would have been easy and worthless.

### 4.20 Gates Are Placed in Time, Not Run as One Serial Checklist

SKILL.md used to say the eight gates "execute in strict serial order; any gate failure blocks all subsequent steps", followed by a Workflow that began "after passing all gates". Two of the gates cannot pass before searching starts: Gate 7 caps queries *while* searching and Gate 8 checks the finished answer. Gates 4–6 have no failure state at all, and Quick mode collapsed the whole sequence into one line anyway. A rule that cannot be followed as written teaches the model to treat the rest of the section loosely too.

The replacement is a table that places each gate at the point where it acts — before the first query (1–6), while searching (7), when writing the answer (8, then Honest Degradation) — and says what can stop the work at each point: only Gate 2, by asking; an exhausted budget ends the search, not the answer; an unmet chain lowers the degradation level. A contract test parses the table and requires every gate to appear exactly once, and neither 7 nor 8 before the first query.

### 4.21 Measure Where the Base Model Can Fail

4.19 warned that building fixtures to make the skill win would be easy and worthless. The opposite failure is a fixture set the base model already passes everywhere: the 2026-09-24 run came back with 25 of 28 checks uninformative, and those 25 measured the model, not the skill. The 2026-12-15 round added two fixtures chosen by a failure mode the skill claims to prevent — answering a "what is the latest version" question from memory, which Gate 8 forbids ("Every mode, Quick included, runs at least one query") — with ground truth outside the skill's text (PostgreSQL 19 and Go 1.27, both newer than the model's training data). The arms still get the same tools, so the fixture can only show a difference if the base model, given a search tool, still answers from memory or hedges toward the stale version.

It did neither: given a search tool, the base model searched every time, so these two fixtures did not separate the arms. The same round did show where the base model relies on memory. On the `database/sql` defaults, the GitHub code-search syntax, and the meaning of `after:`, it ran no search in any of the nine calls. Its defaults were right but came without a source, and in two of three samples its GitHub syntax was the outdated `filename:go.mod`.

The harness now also records, per call, whether the arm searched at all and what it cost, and refuses to grade a run whose skill text changed mid-run. Those numbers belong next to the criteria: a skill whose only measurable effect is a higher bill is a regression, and saying so is the result.

### 4.22 The Executing Tool Is Measured, Not Assumed

The queries the skill hands back are for Google. The queries the agent runs go through `WebSearch`, which is a different engine, so SKILL.md carries a table of what that tool actually does. The first version of the table (2026-09-24) said `site:`, `-site:` and `filetype:` were honoured, and the skill's precision queries and worked examples relied on `site:`. On 2026-12-23 a `site:zhihu.com` query returned no Zhihu page; the `allowed_domains` parameter returned ten. On 2026-12-29 all nine results of a `site:go.dev` query were on that site, but one of nine results of a query with `-site:postgresql.org` came from the site it excluded. What fits all of these measurements is that an operator may influence the ranking but is not a filter, so a result list that happens to fit proves nothing. The news advice had relied on the tool without testing it too: it named Reuters and AP as the first stop, and the tool refuses both.

Two decisions follow. First, the two kinds of query are now written differently. An executed query records its domain limit as a parameter, `query` (allowed_domains: host), and the reusable version uses `site:`. The linter treats the two spellings as one query, rejects an executed query that contains `site:`, `filetype:`, `before:`, or `after:`, and requires every pattern that names an unreachable host to say the user runs it.

Second, a table of tool behaviour will go stale again, so it comes with a way to measure it. `scripts/probe_websearch.py` makes one call per row and compares the result with SKILL.md. When every result of an operator query fits, it reports the row as not measured, because the ranking alone can produce such a list. It reads the expected effects and the list of unreachable hosts from SKILL.md itself, because a second copy would be one more thing to forget. Results recorded on 2026-12-23 are kept as test data, so the offline tests fail when someone changes an effect in the table, or the list of unreachable hosts, without a new measurement. They cannot notice that the tool has changed; only a new run can.

The agent must not rely on the table alone. It checks the hosts of every result list, and if a limit did not hold, the answer says so. For news on a host that the tool refuses, SKILL.md says what to open instead: the issuer's own statement first, then an outlet the tool can reach. For Stack Overflow, it names the official docs, the project's GitHub issues, or the language forum. A site that republishes a Reuters story does not count as a second source for it.

### 4.23 The Mode Sets the Budget and Cannot Waive the Evidence Chain

Gate 3 asked for a primary source and an independent cross-check for every number, while the Quick row waived the cross-check for an official source. The same answer was Partial under one table and Full under the other. The conflict came from treating all numbers alike. A documented default is whatever its publisher says it is, so one official source settles it; a market size or a benchmark is an estimate, and a second source tells you something. Gate 3 now separates the two, and Quick is defined as the mode for its single-source row instead of an exception to the others. If the user insists on Quick for another row, a missing link makes the answer `Partial`. Standard follows the same table: one official or primary source settles a single fact, and every other type of claim needs at least two sources. Deep always compares three or more. The report names the claim's Gate 3 row, so that a reader and the linter can see how many sources it needed.

### 4.24 A Rule Must Fix Something the Model Gets Wrong

A search guide offered six sensible rules the skill lacked, such as checking that a merged fix is in the version the user runs. Adding them would have been easy, and every added line is read on every use. So each rule became an evaluation scenario first. In a run on 2026-12-23 with three samples per scenario, Sonnet without the skill answered all six correctly every time, and five of the rules were left out. A weaker model may still need them. The sixth, removing private data before searching, was already written and stays, because a leaked password cannot be recalled; the run gives no evidence that it changes behaviour.

The run did show one failure, and the skill caused it. Calls with the skill take about twice as long, Claude Code asks for a progress note when a call runs long, and one call ended on that note without an answer. SKILL.md now says that the last message must hold the answer. That is the only rule this round added after measuring, and no run has tested it yet.

### 4.25 Safety Rules Cover People, Pirated Copies, and Private Data

Most of the rules above are about evidence. The Safety Rules in SKILL.md limit a search for other reasons:

- **People.** A public-information lookup covers a person's public role, such as publications, official positions, and filings. The skill does not put together a private individual's address, phone number, family, or movements, even when each piece is public, because the harm lies in combining them. It does not present two records as confirmed to be the same person unless a source says so.
- **Pirated copies.** For books, courses, and paid reports, the skill points to the publisher, a library, or the author's own page, not to netdisk search engines.
- **Private data.** A query is sent to an outside service. Before searching an error or log line, the agent therefore removes passwords, tokens, internal host names, IP addresses, and customer data. The reusable queries must not contain them either.

## 5. Problems This Design Solves

Combining the current `SKILL.md`, key references, and the evaluation report, the skill solves the following problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| Search goals are underspecified | Scope + Ambiguity Gates | Defines the task before generating queries |
| Evidence standards are fuzzy | Evidence Requirements Gate | Sets the minimum support needed for a conclusion |
| Query language is chosen poorly | Language Detection Gate | Selects EN / CN / Both deliberately |
| Source quality is mixed up | Source Path + Source Evaluation | Prioritizes original sources and explains conflicts |
| Search effort becomes uncontrolled | Mode + Budget Control | Binds search depth to bounded budgets |
| Snippets are mistaken for verification | Execution Integrity Gate | Distinguishes preview, page open, and real verification |
| Weak evidence gets presented as settled | Honest Degradation | Uses Full / Partial / Blocked to express evidence state |
| Users cannot continue searching | Reusable Queries | Preserves the search path as executable follow-up |
| Numeric conclusions are misleading | Confidence + Source-tier labels | Makes numeric credibility immediately visible |
| Questions are answered from memory | At least one query in every mode + an opened page for `Full` | Gives the user a source to check |
| The search tool does not filter by a limit typed into the query, and gives no error | Execution Environment table + host check + probe script | Moves domain limits to parameters that the tool enforces |

## 6. Key Highlights

### 6.1 It Elevates Search from "Finding Links" to "Finding Evidence"

This is the deepest upgrade in the skill. It is not centered on search-engine mechanics; it is centered on what evidence a conclusion deserves.

### 6.2 The Evidence Chain Decides the Degradation Level

Many search workflows can find content, but they do not tell you why the result should still be treated as `Partial`. `google-search` makes that explicit: the chain is defined before the search, and the answer names the link that is missing.

### 6.3 Its Dual-Label Rule for Numbers Is Exceptionally Strong

The combination of confidence and source tier turns number-heavy answers from "specific-looking" into "credibility-transparent."

### 6.4 It Imposes Real Discipline on Search Budgets and Stop Conditions

That keeps it from spiraling into endless refinement. When the budget runs out, the answer says what was found, what is still missing, and what to try next.

### 6.5 Reusable Queries Give the Result Long-Term Value

The output is not only this answer. It is also the starting point for the next search iteration.

### 6.6 The Current Version Is Closer to a Search Methodology Than to a Retrieval Trick

The evaluations show that the base model is not weak on content quality. In other words, the skill's real increment is search governance rather than search ability itself. Each evaluation tested the skill as it was at the time:

- **March 2026, three scenarios.** The answers with the skill passed all 27 checks, and those without it passed 7. All 20 failures were about search discipline and report format, not wrong answers. Most of the checks look for fields that the skill itself defines, and the two arms ran on different models, so the result shows that the format is followed, not that the answers improved.
- **September and December 2026, three live runs with the same model and the same tools in both arms.** Both arms used Sonnet, with one sample per scenario in September and three in December. After errors in the grader were corrected, the skill won 2 of 28 checks, then 4 of 34, then 1 of 38, and lost none; almost all the others were ties. The grader was corrected after the answers had been read, so these counts are provisional. A fourth run, which tested candidate rules, is described in 4.24.
- **The two December runs in that list did find a difference in behaviour.** With the skill, every call searched at least once. Without it, 9 of 30 calls and 8 of 36 calls did not search and answered from memory. The calls with the skill cost about 3.6 and 2.8 times as much as those without it.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Official docs, standards, versions, and status checks | Very suitable | Source-path ranking and evidence chain are highly valuable |
| Programmer troubleshooting and technical lookup | Very suitable | Programmer search has its own patterns; Stack Overflow queries are left to the user |
| Technology comparisons and benchmarks | Suitable | Deep mode and source assessment are important here |
| Public-information gathering | Suitable | But fact and inference must stay separate, and the skill does not build profiles of private individuals |
| Chinese or China-centric searches | Suitable | But platform-aware fallback matters |
| High-conflict or fast-changing topics | Suitable | But requires stricter source-tier and degradation discipline, and the search tool cannot reach Reuters or AP |
| Fact-checks, audits, and decisions that will be challenged | Not suitable | Use `deep-research`, which ties every claim to a quoted excerpt, file line, or test |
| Deep synthesis research reports | Not always optimal | `deep-research` is a better fit when 10 or more sources must be compared side by side |
| Login-walled or JS-heavy full-page retrieval | Not always optimal | Firecrawl or platform-native search may be necessary |

## 8. Conclusion

The real strength of `google-search` is not that it can help find an answer. It is that it systematizes the engineering judgments most often skipped in search work: classify the task first, define the evidence chain, choose language and source path deliberately, control search cost through mode and budget, rest the conclusion on pages that were actually opened, and then deliver the result with confidence labels, degradation status, and reusable queries.

From a design perspective, the skill embodies a clear principle: **high-quality search is not about searching more; it is about knowing what to search for, what evidence the conclusion requires, when to stop, and how to speak honestly when the evidence is incomplete.** That is why it is especially well suited to fact lookup, technical debugging lookup, framework comparison, and source-backed retrieval tasks.

## 9. Document Maintenance

This document should be updated when:

- the References table, Mandatory Gates, mode definitions, Budget Control, Execution Integrity, Execution Environment, Honest Degradation, Safety Rules, Output Contract, or Content Access Resilience sections in `skills/google-search/SKILL.md` change,
- key rules in `skills/google-search/references/query-patterns.md`, `programmer-search-patterns.md`, `source-evaluation.md`, `ai-search-and-termination.md`, `high-conflict-topics.md`, `chinese-search-ecosystem.md`, `google-syntax.md`, or `worked-examples.md` change,
- the rules in `scripts/lint_search_report.py`, or the run conditions and criteria in `scripts/eval_forward.py`, change,
- `scripts/probe_websearch.py` reports a difference after a Claude Code upgrade,
- the skill's handling of confidence / source tier, snippet-only fallback, or platform-specific fallback changes materially,
- key supporting conclusions in `evaluate/google-search-skill-eval-report.md` or `evaluate/google-search-skill-eval-report.zh-CN.md` change.

Review quarterly; review immediately if the gates, Output Contract, or source-evaluation logic of `google-search` changes substantially.

## 10. Further Reading

- `skills/google-search/SKILL.md`
- `skills/google-search/references/query-patterns.md`
- `skills/google-search/references/programmer-search-patterns.md`
- `skills/google-search/references/source-evaluation.md`
- `skills/google-search/references/ai-search-and-termination.md`
- `skills/google-search/references/high-conflict-topics.md`
- `skills/google-search/references/chinese-search-ecosystem.md`
- `skills/google-search/references/google-syntax.md`
- `skills/google-search/references/worked-examples.md`
- `skills/google-search/scripts/lint_search_report.py`
- `skills/google-search/scripts/probe_websearch.py`
- `skills/google-search/scripts/eval_forward.py`
- `skills/google-search/scripts/tests/COVERAGE.md`
- `evaluate/google-search-skill-eval-report.md`
- `evaluate/google-search-skill-eval-report.zh-CN.md`
