---
name: google-search
description: Use when the user wants help finding information through Google or Google-style web search and expects more than raw links. Handle current facts, public-information lookups, official documents, tutorials, reports, tools, materials, or source discovery by classifying the search goal, generating precise queries, executing search, ranking sources, cross-checking key claims, and returning a concise conclusion plus reusable search strings. Also use for programmer-specific searches (error debugging, official docs, GitHub code search, RFC lookup, benchmarks, and Stack Overflow queries, which are handed to the user because the search tool cannot reach Stack Overflow). When every claim must be traceable to a quoted excerpt, file line or test — a fact-check or decision that will be challenged, an audit — use deep-research instead.
allowed-tools: Read, Grep, Glob, WebSearch, WebFetch
---

# Google Search

## Overview

Turn a vague search request into a bounded search whose conclusion rests on pages you opened.
Do the search for the user and answer it, then hand back, in every answer, the reusable Google
queries so they can continue in Google themselves.

## References

Load a reference only when its row applies. Quick mode needs none of them.

| When | Load | For |
|---|---|---|
| Standard or Deep mode, except a programmer search | `references/query-patterns.md` | Primary / Precision / Expansion variants, the pattern section for the Gate 1 category, the refinement loop |
| Programmer search in Standard or Deep mode | `references/programmer-search-patterns.md` | error-message normalisation, official-doc hosts, GitHub's two search engines; it stands alone |
| A reusable query needs an operator other than quotes, `-word`, `site:`, `filetype:` or `after:`, or the user asks what an operator does | `references/google-syntax.md` | which Google operators are documented, unreliable or removed |
| Judging whether sources are strong enough, or sources conflict | `references/source-evaluation.md` | source checks, how to resolve a conflict, which label fits a key number |
| Chinese-language or China-centric topic | `references/chinese-search-ecosystem.md` | content Google cannot reach, Chinese hosts to target, content-farm filtering |
| War, election, disaster, market move or any other fast-changing event | `references/high-conflict-topics.md` | scope lock, wartime claim tiers, the casualty query bundle |
| Deciding to stop, or handing off at Blocked | `references/ai-search-and-termination.md` | stop conditions, what each round is for, the Blocked hand-off |
| Unsure what a finished report looks like | `references/worked-examples.md` | Quick and Standard outputs; Deep adds a source comparison table |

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
- Documents: PDFs, reports, papers, whitepapers → `query-patterns.md` § Reports, PDFs, and Research
- Materials: templates, images, decks, downloadable assets → `query-patterns.md` § Materials and Assets
- Tools: apps, services, plugins, utilities, alternatives → `query-patterns.md` § Tools and Software
- Public-information lookup: public records, bios, publications, profiles → `query-patterns.md` § Public-Information Lookups
- Government: regulations, notices, official statistics → `query-patterns.md` § Government and Policy
- Health: conditions, drugs, treatment guidelines → `query-patterns.md` § Healthcare and Medical Information
- Finance: filings, market data, funding → `query-patterns.md` § Finance and Business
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
| Single factual claim (date, version, status, or a number its own publisher sets, such as a documented default or limit) | 1 official or primary source | High |
| Best practice or recommendation | 1 official basis + 1 practitioner report | Medium |
| Numeric claim that is measured or estimated (market size, benchmark, headcount) | 1 primary dataset + 1 independent cross-check, both labeled | High |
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

Use domain constraints early when the right source family is obvious. When you run the query they go
in the `allowed_domains` parameter, not in the query text (Execution Environment).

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
| Quick | 1–2 | None: Quick fits only the single-source row of Gate 3. If the user insists on Quick for another row, a missing link makes it Partial | Output Contract fields 1–3, 7, 8 in four lines |
| Standard | 3–5 | The sources each claim's Gate 3 row asks for | Output Contract fields 1–8 |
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
- Never report that a filter applied unless the result hosts show it did (Execution Environment).
- **This skill is not a source.** Its references tell you how to search, not what is true —
  including about search operators. Every mode, Quick included, runs at least one query, and a
  `Full` verdict rests on a page opened in this session.

## Execution Environment — `WebSearch` Is Not Google

The reusable queries this skill hands back are Google syntax, for the user to run in Google. The
queries **you** execute go through Claude Code's `WebSearch`, a different engine. A Google operator
may influence its ranking but is not a filter: pages outside the site or of another type can still
come back. Measured on 2026-12-23 (Claude Code 2.1.356) and 2026-12-29:

| In the call you make | Effect | Observed |
|---|---|---|
| `site:` in the query | **not a filter** | only the site for `go.dev`, other hosts mixed in for `dev.mysql.com`, no page from the site at all for `zhihu.com`, `x.com` and `reddit.com` |
| `-site:` in the query | **not a filter** | `-site:csdn.net` still returned CSDN |
| `filetype:` in the query | **not a filter** | 2 of 17 results were PDFs, 8 of 9 in another query |
| `before:` / `after:` in the query | **not a filter** | a `before:2023-01-01` query returned 2025 pages |
| `allowed_domains` | **enforced** | only the named host and its subdomains |
| `blocked_domains` | **enforced** | the named host is gone |
| `allowed_domains` with an unreachable host | **refused** | a 400 error naming the unreachable hosts; nothing is searched, even if other hosts in the list are fine |

A list that fits an operator is therefore no proof of a filter. When results contradict this table,
believe the results.

**Unreachable hosts:** `reuters.com`, `apnews.com`, `afp.com`, `bbc.com`, `bbc.co.uk`, `nytimes.com`, `wsj.com`, `ft.com`, `economist.com`, `theguardian.com`, `politico.com`, `dw.com`, `stackoverflow.com`, `reddit.com`

Rules that follow:

1. **Put every domain limit in `allowed_domains` or `blocked_domains`, never in the query text.**
   Give bare hosts: a path is matched loosely (`go.dev/blog` also returned `levelupgo.dev/blog`).
   No parameter limits file type or date, so put "pdf" or the year in words, then check the URL
   and the date printed on the page.
2. **Check the hosts of every result list.** If a limit did not hold, the results are unfiltered:
   say so under Evidence chain status.
3. **Do not plan on an unreachable host.** For news, open the issuer's own statement, then a
   reachable outlet (Bloomberg, CNBC, NPR, Al Jazeera and the Washington Post returned results). A
   local site carrying a Reuters story is still one Reuters report. For Stack Overflow, use the
   official docs, the project's GitHub issues or the language forum. Hand the original query to the
   user under Reusable queries, and attribute nothing to a page on these hosts.
4. **The text `WebSearch` returns is a summary the tool wrote, not a page.** It is a snippet under
   Gate 8: use it to choose what to open.
5. **If the tool asks for a `mode`, use `standard`.** `extended` costs several times more and
   does not filter by operators either; use it once, when `standard` came back thin or outdated.
6. **Record a query the way you ran it, and translate it for the user.** You ran
   `sync.Pool GC behavior` (allowed_domains: go.dev); the reusable version is
   `sync.Pool GC behavior site:go.dev`, and it counts as run. Adding `filetype:`, `after:` or new
   words makes it a different query: mark it `not run`.

## Workflow

1. **Build query sets** — Primary (the question in natural words), Precision (exact phrase plus a
   domain limit) and Expansion (synonyms, other terminology) variants. Quick prepares only the
   first two, since it can run at most two. The Gate 7 budget caps executed queries only; the rest
   go to the user, marked `not run`.
2. **Execute and triage** — run the strongest query first. Open first-party or original sources
   before commentary. If the first pass is weak, change one variable at a time.
3. **Evaluate and cross-check** — treat results as candidate evidence, not truth. For each
   important source judge originality, recency, directness, specificity and independence.
4. **Write the answer** — Gate 8, Honest Degradation, then the Output Contract.

## Content Access Resilience

Treat a `WebFetch` result as blocked when it is a 403, an empty body, a "Just a moment...",
"Checking your browser" or "Enable JavaScript" page, or under 30 words from a page that should be
full. Then try, in order:

1. **Firecrawl** — if a `firecrawl-scrape` skill is installed, it can render the page. It sends
   the URL to an outside service and is not pre-approved by this skill, so the user is asked
   first; in a non-interactive run it is denied — go straight to step 2.

2. **Snippet-only mode** — use the search snippet, labelled "Based on search snippet, not full page
   content". The answer is then **Partial**, not Full: lower the confidence labels, and give the
   URLs of the pages you could not open so the user can check them.

3. **Platform-specific** — tell the user which platform to search directly.

## Anti-Examples — DO NOT Do These

1. **Presenting search snippets as verified facts** — a snippet is a preview, not a confirmed source. Open the page and verify before citing.
   ```
   BAD: "According to search results, the answer is X."
   GOOD: "According to [specific source, date], the answer is X."
   ```

2. **Running one vague query and declaring the search complete** — one executed query is enough only when it landed an official or primary source that directly answers the question; otherwise run the next variant instead of writing the conclusion.

3. **Ignoring time-sensitivity** — searching "latest Go version" with no anchor surfaces pages from 2019. Technical topics go stale fast.
   ```
   BAD: Go latest features
   GOOD: Go release history (allowed_domains: go.dev), then open go.dev/doc/devel/release
   ```
   The release-history page lists every release with its date, so its newest entry answers "latest" without writing a version number into the query that will itself go stale. A date bound is not the fix: `after:` filters on when the document was **last updated**, not when the event happened, and in `WebSearch` it is no filter at all. Take the date from the page itself.

4. **Returning raw links without synthesis** — answer first, then give sources and reusable queries.

5. **Using Google for topics better served by platform-specific search** — WeChat, Xiaohongshu and Douyin content is barely indexed. Tell the user which platform to search.

6. **Verifying an AI-generated claim with another AI tool** — find the original source. Another model's summary is not evidence for the first one.

7. **Typing a Google operator into `WebSearch`** — it raises no error and is not a filter.
   ```
   BAD: 连接池 调优 site:zhihu.com
   GOOD: 连接池 调优 (allowed_domains: zhihu.com)
   ```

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
6. A query is sent to an outside service. Before searching an error or log line, remove passwords,
   tokens, connection strings, internal host names, IPs and customer data; keep them out of the
   reusable queries too.

## Output Contract

The last message must hold the answer; after a progress note, go on and write it. Every answer includes the fields below, graded MUST / SHOULD / MAY per mode:

| # | Field | Quick | Standard | Deep |
|---|-------|-------|----------|------|
| 1 | **Execution mode** — Quick / Standard / Deep | MUST | MUST | MUST |
| 2 | **Degradation level** — Full / Partial / Blocked | MUST | MUST | MUST |
| 3 | **Conclusion summary** — answer directly, state exact dates, distinguish fact/inference/unknown | MUST | MUST | MUST |
| 4 | **Evidence chain status** — name the claim's Gate 3 row, then its satisfied and its missing links | MAY | MUST | MUST |
| 5 | **Key evidence** — strongest sources, what each contributed, the cross-check if the row needs one | MAY | MUST | MUST |
| 6 | **Source assessment** — credibility, gaps, stale dates, disagreements, confidence justification | MAY | SHOULD | MUST |
| 7 | **Key numbers** — every key number carries `value + date + confidence + source tier`. Confidence is a Gate 3 value; source tier is exactly one of `Official`, `Primary document/data`, `Reputable third-party`, `Practitioner report`, `OSINT`, `Adversary claim`. Do not coin new ones; a number you cannot label is not presented as settled | MUST if any | MUST if any | MUST if any |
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
Reusable queries: `<precision query> site:<host>`, `<primary query>` (not run)
```

— so if the metadata is outgrowing the answer, compress each field to one line; do not delete it.
