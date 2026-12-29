# Query Patterns

Use these patterns after classifying the search type. Change one variable at a time so you can tell what improved the results.

**The patterns are written in Google syntax, because that is what the user gets back.** When you run
one yourself, move `site:` and `-site:` hosts into `allowed_domains` / `blocked_domains` and drop
`filetype:`, `before:` and `after:`: `WebSearch` does not filter by them (SKILL.md § Execution
Environment).

## Core Pattern Set

Three variants per search:

1. Primary query — natural phrasing of the question
2. Precision query — exact phrase plus a domain limit
3. Expansion query — synonyms, `OR` alternatives, adjacent terminology

**Prepared is not the same as executed.** The mode budget in SKILL.md caps how many queries you
*run*; it does not cap how many you *draft*:

| Mode | Variants prepared | Queries executed |
|------|-------------------|------------------|
| Quick | ≥2 (run Precision first, Primary second) | ≤2 |
| Standard | ≥3 | ≤5 |
| Deep | ≥3 per round | ≤8 |

A variant you prepared but never ran is still useful output — hand it to the user as a reusable
query and mark it `not run`, so it can never be mistaken for evidence.

Example, as handed to the user:

- Primary: `OpenAI Responses API tool calling`
- Precision: `"Responses API" tool calling site:platform.openai.com`
- Expansion: `("Responses API" OR "Agents SDK") tool calling guide`

## Information and News

Use for latest facts, breaking news, incidents, company updates, policy changes, public figures, and event status.

Patterns:

- `<topic> latest`
- `<topic> site:official-domain.com`
- `"<event or exact phrase>" after:YYYY-MM-DD` — trims pages nobody has updated
- `"<event>" site:reuters.com OR site:apnews.com` — wire coverage, for the user to run: the search tool cannot reach either site
- `"<company>" "announces" OR "announced" after:YYYY-MM-DD` — official announcements
- `"<person name>" "<role>" OR "<organization>" after:YYYY-MM-DD` — personnel changes
- `"<policy name>" "enacted" OR "effective" YYYY` — policy/regulation changes
- `(<name variant 1> OR <name variant 2>) <topic>`

Tactics:

- Open the issuer first: the company newsroom, ministry, regulator, court or central bank whose act the news is about
- Then one reachable outlet for independent reporting (SKILL.md § Execution Environment lists what cannot be reached). Prefer reporting to opinion
- Two outlets carrying the same wire story are one source. If a local site republishes Reuters copy, credit it as "Reuters, via <site>"
- For China news: `site:caixin.com` or `site:yicai.com` for business, `site:xinhuanet.com` or `site:news.cn` for official state media (Xinhua)
- For personnel changes, cross-check with the organization's own press releases
- Date each claim from the page it came from. Aggregators repost old articles under today's date, and an `after:` bound does not catch that
- Search both the entity name and the exact product, event, or policy name

## Official Docs and Standards

Use for APIs, library docs, RFCs, policies, release notes, and vendor documentation.

Patterns:

- `<topic> site:vendor.com/docs`
- `site:vendor.com <product> <feature>`
- `site:ietf.org RFC <topic>`
- `site:github.com <repo> <feature> docs`
- `"<error text>" site:official-domain.com`

Tactics:

- Start with the vendor or standards body
- Use exact error strings in quotes
- Add version numbers when behavior changed across releases

## Reports, PDFs, and Research

Use for whitepapers, analyst reports, public filings, papers, and institutional summaries.

Patterns:

- `<topic> filetype:pdf`
- `"<exact report title>" filetype:pdf`
- `<topic> report filetype:pdf`
- `<topic> site:gov filetype:pdf`
- `<topic> site:edu filetype:pdf`
- `<paper title> site:publisher-domain.com`

Tactics:

- Combine `filetype:pdf` with official domains whenever possible. When you run the search, put "pdf" in words, limit it to the official host, and pick the results whose URL ends in `.pdf`
- Search the exact title in quotes if you already know the document name
- Compare publication dates and edition numbers
- A `.gov` or `.edu` host does not make a PDF official. A `filetype:pdf` probe on 2026-09-24
  returned keyword-stuffed spam PDFs hosted on `sbc.oksenate.gov`, `hgvalladolid.yucatan.gob.mx`
  and `climber.uml.edu.ni` — compromised subdomains. Check that the document belongs to the
  site's own publications before ranking it as `Official`

## Materials and Assets

Use for images, templates, media assets, decks, and downloadable resources.

Patterns:

- `<asset topic> filetype:pptx`
- `<asset topic> template filetype:pptx`
- `<asset topic> png` or `<asset topic> filetype:png`
- `<asset topic> site:official-domain.com media kit`
- Size: set it in Google **Images** → Tools → Size. The `imagesize:` operator works only there,
  is ignored in web search, and is overridden by the Tools filter — do not rely on it to prove a
  resolution was available.

Tactics:

- Add format constraints early; apply size constraints in Images with the Tools filter
- Prefer official media kits or vendor asset pages for brand materials
- If results are poor, switch to image search or a domain-specific asset source

## Tools and Software

Use for online tools, desktop software, plugins, and alternative-finding.

Patterns:

- `<task> online tool`
- `<task> mac app`
- `<task> chrome extension`
- `best <tool category> after:YYYY-MM-DD`
- `<tool name> alternatives`
- `"<tool name>" ("alternative to" OR "vs") -site:<tool-name>.com` — competitor discussion
  without the vendor's own comparison page. Prefer this over `related:`, which Google
  no longer supports

Tactics:

- Search by task first, product second
- Include platform constraints such as `mac`, `windows`, `ios`, `android`
- Look for official pricing, docs, changelogs, or marketplace listings

## Public-Information Lookups

Use for public facts about a person, company, institution, role, publication history, or public notice trail.

Patterns:

- `"<person or org name>"`
- `"<person or org name>" "<affiliation>"`
- `intext:"<person or org name>" "<affiliation or city>"`
- `"<person or org name>" site:gov.cn`
- `"<person or org name>" filetype:pdf`
- `"<person or org name>" OR "<alternate spelling>" "<organization>"`

Tactics:

- Use exact quotes for names
- Add organization, city, school, or role to disambiguate
- Compare multiple public records before treating two records as the same person
- Mark identity linkage as inference unless the sources make it explicit

## Government and Policy

Use for regulations, public notices, legislative changes, and government statistics.

Patterns:

- `"<policy topic>" site:gov` — US government only: `.gov` is a US top-level domain, so it
  never matches `gov.uk` or `gov.cn`. Name the country's own suffix instead: `site:gov.uk`,
  `site:gov.cn`, `site:gov.au`, `site:europa.eu`
- `"<regulation name>" "effective date" filetype:pdf` — regulatory PDF documents
- `"<统计数据关键词>" site:stats.gov.cn` — China National Bureau of Statistics
- `"<policy>" "Federal Register" site:federalregister.gov` — US federal regulations
- `"<topic>" "白皮书" OR "white paper" site:gov.cn filetype:pdf` — government white papers

Tactics:

- Government sites are the primary source for policy — do not rely on news summaries alone
- Check for PDF attachments — the actual regulation text is usually in a PDF, not the announcement page
- For healthcare policy: `site:nhsa.gov.cn` (China), `site:cms.gov` (US), `site:gov.uk "Department of Health and Social Care"` (UK) — not `site:gov.uk/dhsc`: `site:` is a URL prefix, and `/dhsc` is only a redirect, while the department's pages live under `/government/`
- For tax/finance: `site:chinatax.gov.cn` (State Taxation Administration), `site:irs.gov`, `site:mof.gov.cn`

## Healthcare and Medical Information

Use for medical conditions, drug information, treatment guidelines, and health statistics.

Patterns:

- `"<condition>" site:nih.gov OR site:who.int` — authoritative medical sources
- `"<drug name>" "prescribing information" site:fda.gov` — US drug labels
- `"<疾病名>" 诊疗指南 site:nhc.gov.cn` — China National Health Commission guidelines
- `"<condition>" "clinical guidelines" filetype:pdf` — clinical practice guidelines
- `"<treatment>" "meta-analysis" OR "systematic review" site:pubmed.ncbi.nlm.nih.gov` — evidence-based medicine

Tactics:

- NEVER rely on blog posts or social media for medical claims — use official health bodies (NIH, WHO, NHC)
- For drug information, go to the regulatory body's approved label, not a pharmacy website
- Treatment recommendations change — take the date from the guideline's own publication or review date. An `after:` bound in the reusable query trims pages nobody has updated; it does not date the recommendation
- Separate clinical evidence from patient experiences

## Finance and Business

Use for company financials, market data, funding rounds, and business analysis.

Patterns:

- `"<company>" "annual report" OR "10-K" filetype:pdf` — company filings
- `"<公司名>" 年报 site:cninfo.com.cn` — China listed company filings
- `"<company>" "funding" OR "Series" OR "valuation" after:YYYY-MM-DD` — startup funding
- `"<ticker>" site:finance.yahoo.com OR site:eastmoney.com` — stock data
- `"<industry>" "market size" OR "market share" filetype:pdf after:YYYY-MM-DD` — market reports

Tactics:

- Prefer regulatory filings (SEC, CSRC) over news articles for financial data
- For China-listed companies, `cninfo.com.cn` has official filings; for HK-listed, `hkexnews.hk`
- Market size claims require methodology disclosure — reject unsourced numbers
- Cross-check startup valuations across 2+ independent sources (e.g., Crunchbase, 36Kr, PitchBook)

## Chinese-Language Patterns

For all Chinese-language query patterns (technical, government, company, academic, platform-specific), see `references/chinese-search-ecosystem.md`.

## War Casualties and Losses

For wartime query patterns, source tiers, and output structure, see [high-conflict-topics.md](high-conflict-topics.md). That file consolidates all conflict-specific guidance in one place.

## Noise Reduction

Use these operators in the reusable query when results are polluted. In a query you run, only `blocked_domains` removes a host:

- `-keyword`
- `-site:domain.com`
- `intitle:`
- `allintitle:`
- `inurl:`
- quoted phrases

Example:

- `apple -fruit -recipe`
- `Go tutorial -site:csdn.net`
- `intitle:"release notes" <product>`

## Refinement Loop

If results are still weak, iterate in this order:

1. Add an exact phrase
2. Add a trusted domain
3. Put the year or version in words
4. Add aliases or English terminology
5. Remove noisy terms or domains
6. Split one broad query into two narrow queries
