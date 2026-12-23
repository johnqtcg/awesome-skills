**Standard · Partial.** The documented list and most removals are confirmed from pages I opened. I couldn't test live Google, so I can't tell you which undocumented operators still work today.

## Officially documented

**[Search Help, "Refine Google searches"](https://support.google.com/websearch/answer/2466433?hl=en)**

| Operator | What it does |
|---|---|
| `"phrase"` | Exact match |
| `site:` | Limits results to a site or domain |
| `-word` | Excludes a word (`-site:` is the common way to apply it to a domain) |
| `filetype:` | Limits results to a file type |
| `before:` / `after:` | Filters by when a page was **last updated**, not when the event happened; the two can be combined into a range |

**[Search Central, search operators](https://developers.google.com/search/docs/monitor-debug/search-operators)** covers `site:` and `filetype:` again and adds `imagesize:` and `src:`, which work only in Google Images. Google also [warns](https://developers.google.com/search/docs/monitor-debug/search-operators/all-search-site) that `site:` doesn't necessarily return every indexed URL.

## Removed (don't use)

| Operator | Status | Evidence |
|---|---|---|
| `cache:` | No longer works | [Google's docs changelog](https://developers.google.com/search/updates), Sept 24, 2024 |
| `related:` | No longer supported | Same changelog, July 18, 2023 |
| `link:` | Removed | Gary Illyes of Google, July 30, 2018: "completely removed", as [quoted by Search Engine Roundtable](https://www.seroundtable.com/google-link-operator-no-longer-supported-26122.html) |
| `~word` (synonyms) | Removed in 2013 | Google's Dan Russell, [quoted by Search Engine Roundtable](https://www.seroundtable.com/tilde-google-search-feature-gone-16977.html): too few people used it |
| `+word` | Removed in 2011; use quotes instead | **Search summary only.** The pages I tried didn't give me the details |

## Commonly cited but undocumented
None of these appear on the two main operator pages above:

- **Often reported to work:** `OR`, `intitle:`, `allintitle:`, `inurl:`, `intext:`, `*`
- **Less dependable or unclear:** `define:`, `info:`, `AROUND(n)`, `..` (number range)

"Undocumented" doesn't mean broken, only that Google could change it without notice. The grouping above is background knowledge and the skill's guidance, not something I tested. I found nothing that settles the current status of `info:`, `AROUND(n)` or `..`.

## Evidence and limits
- **Documented list:** complete for the two operator pages I opened (high confidence, official).
- **Removals:** `cache:` and `related:` are official. `link:` and `~` are Google staff quoted by a trade site. `+` is the weakest.
- **Gaps:** I didn't read the whole changelog, and some Search Engine Land pages returned 403. The Register redirected to a bot-access gateway, which I didn't follow.

| Key date | Confidence | Source tier |
|---|---|---|
| `cache:` docs removed, 2024-09-24 | `High` | `Official` |
| `related:` docs removed, 2023-07-18 | `High` | `Official` |
| `link:` confirmed removed, 2018-07-30 | `Medium` | `Reputable third-party` |
| `~` removal reported, 2013-06-25 | `Medium` | `Reputable third-party` |
| `+` removed, 2011 | `Low` | `Reputable third-party` |

## Reusable Google queries
- `Google refine searches operators before after filetype site:support.google.com`
- `search operator documentation removed site:developers.google.com/search/updates` (not run)
- `"link operator" Google "no longer supported" site:seroundtable.com` (not run)
- `"AROUND" OR "intitle:" Google operator still works after:2026-01-01` (not run)

To check an undocumented operator, run the same search with and without it and see whether every top result obeys it.

**Gate log:** documentation lookup; no clarification needed; official sources first; English; Standard mode; 5 of 5 searches used; `WebSearch` is not Google, so no operator was behavior-tested.