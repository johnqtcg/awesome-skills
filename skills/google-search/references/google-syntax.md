# Google Search Syntax

For the queries you hand back to the user. None of this applies to a query you run: `WebSearch`
ignores these operators (SKILL.md § Execution Environment).

Operators are graded by support level. Google documents operators on two official pages: the
Search Help page "Refine web searches" (support.google.com/websearch/answer/2466433) lists the
seven Tier A rows below, and Search Central's "Debugging with Google Search Operators"
(developers.google.com/search/docs/monitor-debug/search-operators) adds two that work in Google
**Images** only — `imagesize:` and `src:`. Everything else is community knowledge that Google may
change or drop without notice — the `+` operator was removed outright. Build the evidence chain on Tier A operators; treat Tier B as convenience and
Tier C as expendable.

## Tier A — documented in Google's own help page

| Syntax | Effect | Example |
|--------|--------|---------|
| `"phrase"` | Exact match | `"fatal error: concurrent map writes"` |
| `site:` | Restrict to domain | `site:go.dev context.WithTimeout` |
| `-keyword` | Exclude results with keyword | `苹果 -水果 -食谱` |
| `-site:` | Exclude a domain | `Go教程 -site:csdn.net` |
| `filetype:` | Restrict to file format | `Go最佳实践 filetype:pdf` |
| `before:YYYY-MM-DD` | Document last updated before date | `<topic> before:YYYY-MM-DD` |
| `after:YYYY-MM-DD` | Document last updated after date | `Go release notes after:YYYY-MM-DD` |

**`before:` / `after:` filter on when the document was last updated, not when the event
happened.** A 2019 tutorial re-published today passes an `after:` bound set to the first of this
year; a correct 2024 spec page that has not been touched since fails it. Use them to cut stale pages out of a noisy
result set — never as proof that a claim is current. To date the *claim*, read the date printed
on the page itself. Both `2026-01-01` and `2026/01/01` are accepted, as is a bare year.

## Tier B — undocumented but generally working

| Syntax | Effect | Example |
|--------|--------|---------|
| `OR` | Logical OR (must be uppercase) | `(Redis OR Memcached) 缓存方案` |
| `intitle:` | Title must contain keyword | `intitle:性能优化 Go` |
| `allintitle:` | Title must contain all keywords | `allintitle:Redis 持久化 RDB` |
| `intext:` | Body must contain keyword | `intext:"连接池调优"` |
| `inurl:` | URL must contain keyword | `inurl:issues site:github.com` |
| `*` | Wildcard for unknown words | `"best * for Go"` |

If a Tier B operator returns obviously unfiltered results, it is being ignored — fall back to a
quoted phrase plus `site:` rather than assuming the filter applied.

## Documented for Google Images only

| Syntax | Effect | Note |
|--------|--------|------|
| `imagesize:WxH` | Images of exactly that size | Ignored in web search; the Images Tools → Size filter overrides it |
| `src:` | Pages whose `src` attribute references an image URL | Images only; matches pages on any domain |

## Tier C — unreliable, verify before relying on it

| Syntax | Status |
|--------|--------|
| `define:` | Redirects into the dictionary panel, not a document search |
| `related:` | Google ended support in July 2023; anything it still returns is no basis for a source list |
| `cache:` | Removed by Google in September 2024 — use web.archive.org |
| `link:` | Removed by Google — always empty |
| `+keyword` | Removed by Google — use `"keyword"` |

## Combination Examples

- Official docs on time-limited topic: `Go context 最佳实践 site:go.dev after:YYYY-MM-DD`
- Exclude noise, target community: `Redis集群 踩坑 site:zhihu.com -广告 -培训`
- Error in specific project: `"connection reset by peer" site:github.com/redis/go-redis` — the
  repository moved from the `go-redis` org to `redis`; a stale prefix silently misses its issues
- Multiple frameworks comparison: `(Gin OR Echo OR Fiber) benchmark Go after:YYYY-MM-DD`
