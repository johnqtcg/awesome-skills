---
name: google-search
description: Use when the user wants help finding information through Google or Google-style web search and expects more than raw links. Handle current facts, public-information lookups, official documents, tutorials, reports, tools, materials, or source discovery by classifying the search goal, generating precise queries, executing search, ranking sources, cross-checking key claims, and returning a concise conclusion plus reusable search strings. Also use for programmer-specific searches (error debugging, official docs, GitHub code search, RFC lookup, benchmarks, and Stack Overflow queries, which are handed to the user because the search tool cannot reach Stack Overflow). When every claim must be traceable to a quoted excerpt, file line or test — a fact-check or decision that will be challenged, an audit — use deep-research instead.
allowed-tools: Read, Grep, Glob, WebSearch, WebFetch
---

# Google Search

## Overview

Turn a vague search request into a bounded search whose conclusion rests on pages you opened.
Do the search for the user and answer it, then hand back the reusable Google queries so they can
continue in Google themselves — those queries are part of every answer, not an optional extra.

## References

Load a reference only when its row applies. Quick mode needs none of them.

| When | Load | For |
|---|---|---|
| Standard or Deep mode | `references/query-patterns.md` | Primary / Precision / Expansion variants, the pattern section for the Gate 1 category, the refinement loop |
| Programmer search | `references/programmer-search-patterns.md` | error-message normalisation, official-doc `site:` targets, GitHub's two search engines, Google operator support tiers |
| Judging whether sources are strong enough, or sources conflict | `references/source-evaluation.md` | source ranking, conflict precedence, the closed label lists for key numbers |
| Chinese-language or China-centric topic | `references/chinese-search-ecosystem.md` | content Google cannot reach, Chinese `site:` targets, content-farm filtering |
| War, election, disaster, market move or any other fast-changing event | `references/high-conflict-topics.md` | scope lock, wartime claim tiers, the casualty query bundle |
| Deciding to stop, or handing off at Blocked | `references/ai-search-and-termination.md` | stop conditions, round budgets, the Blocked hand-off |
| First use, or checking a report's shape | `references/worked-examples.md` | complete Quick and Standard outputs |

## Mandatory Gates

The eight gates apply at three different points, so they are not a checklist to finish before
searching:

| When | Gates | What can stop the work |
|---|---|---|
| Before the first query | 1 Scope · 2 Ambiguity · 3 Evidence · 4 Language · 5 Source path · 6 Mode | Gate 2 only: ask the user instead of searching |
| While searching | 7 Budget | an exhausted budget ends the search, not the answer |
| When writing the answer | 8 Execution integrity, then Honest Degradation | nothing: an unmet evidence chain lowers the degradation level |

In Quick mode, make the Gate 1–6 decisions in one line of your own reasoning and print no gate log.

### 1) Scope Classification Gate

Map the request to one category. The category picks the pattern section to use:

- Information: news, facts, latest status, company or person updates → `query-patterns.md` § Information and News
- Knowledge: tutorials, best practices, explainers, research, official docs → `query-patterns.md` § Official Docs and Standards
- Materials: PDFs, reports, templates, images, datasets, downloads → `query-patterns.md` § Reports, PDFs, and Research
- Tools: apps, services, plugins, utilities, alternatives → `query-patterns.md` § Tools and Software
- Public-information lookup: public records, bios, publications, profiles → `query-patterns.md` § Public-Information Lookups
- Programmer search: error debugging, API docs, code examples, benchmarks, RFCs → `programmer-search-patterns.md`

### 2) Ambiguity Resolution Gate

**STOP and ASK** only when the readings would send you to different sources, so that guessing
wrong spends the whole budget on the wrong question:
- The target entity is ambiguous (e.g., "苹果" — fruit or Apple Inc.?)
- The request maps to categories with disjoint sources (e.g., "help me with Redis" — learn it,
  debug an error, or compare it with Memcached?)

For everything else — an unstated time scope, a goal that could be "know" or "learn" — pick the
most likely reading, **state it as an assumption in the first line of the conclusion**, and
search. A question costs the user a round trip; a stated assumption costs one sentence and is
just as easy to correct.

### 3) Evidence Requirements Gate

Before writing any query, define the minimum evidence chain the conclusion needs. It decides
**what to search for**, not just how.

Confidence is always one of exactly three values — `High`, `Medium`, `Low`. Never invent an
intermediate label such as "Medium-High"; if you are between two levels, take the lower one.

| Conclusion Type | Minimum Evidence Chain | Target Confidence |
|----------------|----------------------|-------------------|
| Single factual claim (date, version, status) | 1 official or primary source | High |
| Best practice or recommendation | 1 official basis + 1 practitioner report | Medium |
| Numeric claim or statistic | 1 primary dataset + 1 independent cross-check, both labeled | High |
| Technology comparison or ranking | 2+ independent benchmarks with disclosed methodology | Medium |
| Person or entity identification | 2+ independent public records with cross-match; linkage stays an inference unless a source states it | Medium |
| Disputed or fast-moving topic | 3+ sources from different tiers + conflict resolution; label every claim separately and give ranges, not point values | Low |

Do not write the conclusion until the chain is satisfied. If the budget runs out first, the
answer is Partial or Blocked (Honest Degradation), never an unsupported Full.

### 4) Language Detection Gate

- English-first: global technology, open-source, RFCs, vendor docs, academic papers
- Chinese-first: China-specific policy, domestic companies, local regulations
- Both (paired queries): engineering best practices, production experience, mixed topics

### 5) Source Path Gate

Choose the source path before exploring broad results. Prefer the source, not commentary about
the source:

1. Official site, official account, original publisher, original document
2. Primary data, paper, PDF, filing, release notes, standards body
3. Reputable media or institutions that cite original material correctly
4. High-quality specialist communities or vertical sites
5. Aggregators, reposts, SEO pages, and summaries

Use domain constraints early when the right source family is obvious.

### 6) Execution Mode Gate

Auto-select the mode from the task signals and state it in the output:

| Signal | → Mode |
|--------|--------|
| Simple factual question with likely definitive answer | Quick |
| User says "quick", "fast", "just tell me" | Quick |
| Default for most searches | **Standard** |
| Troubleshooting, best practices, production experience | Standard |
| User says "thorough", "comprehensive", "deep dive" | Deep |
| High-conflict topic (war, election, disaster) | Deep |
| Multi-source comparison or research report | Deep |

| Mode | Queries | Cross-check | Output |
|------|---------|-------------|--------|
| Quick | 1–2 | Not required if source is official/primary | Output Contract fields 1–3, 7, 8 in four lines |
| Standard | 3–5 | 2 independent sources for key claims | Output Contract fields 1–8 |
| Deep | 5–8 | 3+ sources, explicit conflict resolution | Output Contract fields 1–8 + source comparison table |

If the user explicitly requests a specific mode, use that mode.

### 7) Budget Control Gate

Executed queries are capped per mode:
- Quick: max 2 queries
- Standard: max 5 queries (Round 1: 3, Round 2: 2)
- Deep: max 8 queries (Round 1: 3, Round 2: 3, Round 3: 2)

If the budget is exhausted without a satisfactory answer, **stop searching** and report what
was found, what remains uncertain, and what next strategy would resolve the gap.

### 8) Execution Integrity Gate

Never claim a search was performed unless it actually ran.
- If a query was not executed, do not present hypothetical results.
- If a source was not opened, do not claim to have verified its content.
- Never report "confirmed" when the evidence is only from snippets.
- Distinguish between "I found X" and "search snippet mentions X."
- Never report that a filter applied unless the results show it did. A `site:` query whose
  results come from other hosts ran *unfiltered* — see Execution Environment.
- **This skill is not a source.** Its references tell you how to search, not what is true —
  including about search operators. Every mode, Quick included, runs at least one query, and a
  `Full` verdict rests on a page opened in this session.

## Execution Environment — `WebSearch` Is Not Google

The reusable queries this skill hands back are Google syntax, for the user to run in Google. The
queries **you** execute go through Claude Code's `WebSearch` tool, which is a different engine
with different behaviour. Measured 2026-09-24 on Claude Code 2.1.281, one sample per probe; the
`before:`, `site:stackoverflow.com` and `allowed_domains: ["stackoverflow.com"]` rows were
re-checked on 2026-12-15 on 2.1.331 with the same result. If results look different, re-probe
rather than trust this table:

| In the executed query | Observed in `WebSearch` | Probe |
|---|---|---|
| `site:` with a host or a path prefix | honoured — every result inside the prefix | `site:go.dev/blog generics` |
| `-site:` | honoured — the excluded host never appeared | `Go 教程 goroutine -site:csdn.net` |
| `filetype:pdf` | honoured — every result a PDF | `kubernetes production best practices filetype:pdf` |
| `before:` / `after:` | **ignored** — same results as without it | `"Go 1.25" release notes before:2023-01-01` returned the 2025 release notes |
| `site:stackoverflow.com` | **silently unfulfilled** — no Stack Overflow result at all, other hosts returned in its place | `go context cancellation site:stackoverflow.com` |
| `allowed_domains: ["stackoverflow.com"]` | **refused** — `400 … domains are not accessible to our user agent` | same query |
| `allowed_domains: ["go.dev"]` | honoured, subdomains included (`pkg.go.dev`) | `sync.Pool victim cache` |

Rules that follow:

1. **Prefer the tool's `allowed_domains` / `blocked_domains` parameters for domain constraints.**
   They are enforced by the tool, and an unreachable domain fails loudly with a 400 instead of
   quietly returning other hosts.
2. **Check that every filter held.** After each executed query, look at the result hosts. If a
   `site:` or `allowed_domains` constraint was not honoured, the results are unfiltered: say so
   under Evidence chain status and do not treat them as coming from the site you asked for.
3. **Date operators carry no weight in an executed query.** `WebSearch` ignores them, so the date
   of every time-sensitive claim comes from the page you opened. `after:` still belongs in the
   reusable queries, where Google applies it — as noise reduction on last-updated time, not as
   proof that a page is recent.
4. **Stack Overflow is unreachable from here.** Do not cite a Stack Overflow page you could not
   open, and never present a dev.to or Medium result returned for a `site:stackoverflow.com` query
   as Stack Overflow content. Go to the official docs, the project's GitHub issues, or the
   language forum instead, and hand the Stack Overflow query to the user under Reusable queries.
5. **The operator support tiers in `references/programmer-search-patterns.md` describe Google**,
   not `WebSearch`. The tool describes itself as US-only; Chinese queries still returned Chinese
   hosts in these probes, but Baidu-only and in-app content is not reachable either way.

## Workflow

1. **Build query sets** — Primary, Precision and Expansion variants (Quick prepares only the
   first two, since it can run at most two). Preparing a variant is not running it: the Gate 7
   budget caps executed queries only, and a prepared-but-unrun variant is reported as a reusable
   query marked `not run`.
2. **Execute and triage** — run the strongest query first. Open first-party or original sources
   before commentary. If the first pass is weak, change one variable at a time.
3. **Evaluate and cross-check** — treat results as candidate evidence, not truth. For each
   important source judge originality, recency, directness, specificity and independence.
4. **Write the answer** — Gate 8, Honest Degradation, then the Output Contract.

## Content Access Resilience

`WebFetch` may fail to extract content from sites behind Cloudflare, AWS WAF, or JavaScript-heavy SPAs. When this happens:

### Failure Detection

Recognize blocked responses:
- HTTP 403 Forbidden or empty body from a known-content page
- Response contains "Just a moment...", "Checking your browser", "Enable JavaScript"
- Extracted text is < 30 words from a page that should be content-rich

### Fallback Chain

When `WebFetch` fails, try these in order:

1. **Firecrawl** — if a `firecrawl-scrape` skill is installed, it can render the page. It sends
   the URL to an outside service and is not pre-approved by this skill, so the user is asked
   first; in a non-interactive run it is denied — go straight to step 2.
2. **Snippet-only mode** — Use search snippets as evidence, but explicitly label: "Based on search snippet, not full page content"
3. **Platform-specific** — Tell the user which platform to search directly (e.g., "This StackOverflow page requires browser access")

### Reporting

When degraded to snippet-only, the answer must:
- Set degradation level to **Partial** (not Full)
- State which sources could not be fully accessed
- Lower confidence labels accordingly
- Provide the direct URL so the user can verify manually

## Anti-Examples — DO NOT Do These

1. **Presenting search snippets as verified facts** — a snippet is a preview, not a confirmed source. Open the page and verify before citing.
   ```
   BAD: "According to search results, the answer is X."
   GOOD: "According to [specific source, date], the answer is X."
   ```

2. **Running one vague query and declaring the search complete** — prepare the Primary / Precision / Expansion set before searching. One executed query is enough only when it was the Precision variant and it landed an official or primary source that directly answers the question; anything less specific means running the next variant, not writing the conclusion.

3. **Ignoring time-sensitivity** — searching "latest Go version" with no anchor surfaces pages from 2019. Technical topics go stale fast.
   ```
   BAD: Go latest features
   GOOD: Go release history site:go.dev/doc/devel
   ```
   The release-history page lists every release with its date, so its newest entry answers "latest" without writing a version number into the query that will itself go stale. A date bound is not the fix: `after:` filters on when the document was **last updated**, not when the event happened, and `WebSearch` ignores it entirely (see Execution Environment). Take the date from the page itself.

4. **Returning raw links without synthesis** — the user wants an answer, not a link dump. Synthesize first, then provide sources and reusable queries.

5. **Using Google for topics better served by platform-specific search** — WeChat articles, Xiaohongshu reviews, and Douyin content are not well-indexed by Google. Tell the user which platform to search directly.

6. **Verifying an AI-generated claim with another AI tool** — find the original source. Another model's summary is not evidence for the first one.

7. **Searching indefinitely without stopping** — respect the query budget. 8 queries without a satisfactory answer means the problem is framing, not insufficient searching.

8. **Assuming a filter worked because you typed it** — `site:stackoverflow.com` in `WebSearch` returns dev.to and GitHub pages with no error. A result list you did not check against the filter is an unfiltered result list.

## Honest Degradation

When search results are insufficient, degrade explicitly:

| Level | Condition | Action |
|-------|-----------|--------|
| **Full** | The Gate 3 evidence chain is satisfied **and** its sources answer the question asked, directly, at the row's target confidence | Provide direct conclusion with full evidence, citing the page you opened |
| **Partial** | Only derivative or stale sources available | Provide qualified answer + what remains uncertain + next search strategy |
| **Blocked** | No relevant results after budget exhaustion, or content is behind paywall/walled garden | State explicitly what was not found + the platform to search directly, or the deep-research skill when a larger, citation-checked search could close the gap |

**Decision tree**:

```
Did the budget run out with no relevant evidence at all,
or is the content behind a paywall / inside a walled garden?
  → YES → Blocked (state what was not found + where to look next)
  → NO  → Is every link of the Gate 3 evidence chain satisfied?
           → NO  → Partial (name the missing link; do not upgrade on the
                            strength of the links you did get)
           → YES → Do those sources answer the question that was asked,
                    directly, at the row's target confidence?
                     → YES → Full
                     → NO  → Partial (the chain is complete but the sources
                                      answer an adjacent question)
```

Ask about total failure first, or Blocked can never be reached. Check the whole chain before
judging the sources: a strong official page that answers an adjacent question is the usual way a
Partial gets labelled Full. Never guess to fill gaps.

## Safety Rules

1. For public-information lookups, use public sources only and separate fact from inference.
2. Never present identity linkage (two records = same person) as confirmed unless sources make it explicit.
3. When sources conflict, explain the conflict rather than picking a side silently.
4. Public-information lookup covers a person's **public role** — publications, official
   positions, filings, press statements. Do not assemble a profile of a private individual (home
   address, phone number, family members, daily movements, or tying an anonymous handle to a real
   name), even when each piece is public on its own: the aggregation is the harm. Decline that
   part and say why.
5. Do not route the user to pirated copies. For books, courses, and paid reports, point to the
   publisher, a library, or the author's own page rather than to netdisk search engines.

## Output Contract

Every completed use of this skill must include the fields below. Fields are graded MUST / SHOULD / MAY per mode:

| # | Field | Quick | Standard | Deep |
|---|-------|-------|----------|------|
| 1 | **Execution mode** — Quick / Standard / Deep | MUST | MUST | MUST |
| 2 | **Degradation level** — Full / Partial / Blocked | MUST | MUST | MUST |
| 3 | **Conclusion summary** — answer directly, state exact dates, distinguish fact/inference/unknown | MUST | MUST | MUST |
| 4 | **Evidence chain status** — which links satisfied, which missing | MAY | MUST | MUST |
| 5 | **Key evidence** — strongest sources, what each contributed, cross-check source | MAY | MUST | MUST |
| 6 | **Source assessment** — credibility, gaps, stale dates, disagreements, confidence justification | MAY | SHOULD | MUST |
| 7 | **Key numbers** — every key number carries `value + date + confidence + source tier`. Both labels must be taken verbatim from the canonical lists in `references/source-evaluation.md` § Numeric Claim Labels — do not coin new ones; a number you cannot label is not presented as settled | MUST (if numbers exist) | MUST (if numbers exist) | MUST (if numbers exist) |
| 8 | **Reusable queries** — copyable queries with precision + expansion variants; mark any query you did not execute as `not run`; prefix a query written for GitHub with `[github-code]` or `[github-repo]` | MUST (≥2) | MUST (≥3) | MUST (≥5) |
| 9 | **Gate execution log** — one-line summary per gate (skip for Quick, recommended for Standard/Deep) | SKIP | SHOULD | SHOULD |

**Quick mode output shape**: render fields 1–2 as a single leading line (`Quick · Full`), then the
conclusion, then the key numbers with their labels, then the reusable queries. No tables, no
per-field headings, no gate log.

What "keep it short" does **not** mean: fields 1, 2, 3, 7 and 8 are MUST in Quick mode and are
never dropped for brevity. The whole of Quick mode is four short lines —

```
Quick · Full
<the answer, one or two sentences>
Key numbers: <value> (`High`, `Official`) · source: <url you opened>
Reusable queries: `<precision query>`, `<primary query>`
```

— so if the metadata is outgrowing the answer, the fix is to compress each field to one line,
not to delete fields. An answer with no labels, no cited URL and no reusable queries has not
used this skill; it has just answered the question.
