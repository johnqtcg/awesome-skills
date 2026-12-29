# Programmer Search Patterns

Use these patterns when the search category is "Programmer search" — error debugging, API docs, code examples, benchmarks, RFCs, or technical troubleshooting. This file stands alone: a programmer search does not need `query-patterns.md`.

**The patterns are Google syntax, for the queries you hand back.** When you run one yourself, move
the `site:` host into `allowed_domains` (`-site:` into `blocked_domains`) and drop `filetype:` and
`after:`: `WebSearch` does not filter by them (SKILL.md § Execution Environment).

## Error Debugging

Copy the error message, strip secrets (SKILL.md § Safety Rules), personal paths and variable names, keep the generic error description and error codes.

### Patterns

- `"<exact error message>"` — full error, exact match
- `"<exact error message>" <language>` — add language to narrow scope
- `"<exact error message>" site:stackoverflow.com` — for the user to run; the search tool cannot reach it
- `"<exact error message>" site:github.com` — issue discussions and fix PRs
- `"<error code>" <library> <symptom>` — error code with context
- `"<error message>" "解决方案" OR "解决办法"` — Chinese troubleshooting articles

### Examples

- `"fatal error: concurrent map writes"` — Go concurrent map write
- `"connection refused" MySQL Go` — Go MySQL connection refused
- `"context deadline exceeded" gRPC` — gRPC timeout
- `"slice bounds out of range" Go` — Go slice bounds error

### Tactics

1. Search the full error first, then the shortest distinctive substring
2. Add runtime, framework, or OS when the error is too broad
3. Exclude low-quality domains: `-site:csdn.net` if results are flooded with reposts
4. For Go errors, also try: `"<error message>" site:go.dev` to find official guidance

## Official Documentation

Limit the search to the official host — more accurate than third-party tutorials. `pkg.go.dev` also hosts every third-party module's docs, so check the import path before calling a page the standard library's.

### Patterns

- `site:go.dev <package> <function>` — Go standard library
- `site:pkg.go.dev <package>` — Go third-party packages
- `site:redis.io <command>` — Redis commands and docs
- `site:dev.mysql.com <topic>` — MySQL official docs
- `site:kafka.apache.org <topic>` — Kafka official docs
- `site:kubernetes.io <resource> <operation>` — Kubernetes docs
- `site:docs.docker.com <topic>` — Docker docs
- `site:docs.github.com <feature>` — GitHub docs

### Tactics

1. Start with the official site — only go to community sources if official docs are insufficient
2. Add version numbers when behavior changed across releases
3. For Go: `site:go.dev/doc` for guides, `site:go.dev/ref` for specs, `site:go.dev/blog` for release announcements

## GitHub Code Search

Search real production code, not tutorials.

GitHub's searches have **different qualifier sets**; two are covered here (issues and pull
requests have a third). Code search matches file
content and paths; repository search matches repo metadata. A qualifier from the wrong engine
does not error — it is reinterpreted as plain search text, so the query silently returns junk.

**Tag every GitHub query with the engine it targets**: `[github-code]` or `[github-repo]`
before the query, in the report and in your own notes. This is not decoration. Given
`language:go errgroup stars:>100` nobody can tell whether you meant a repository search (valid
— matches repo metadata mentioning errgroup) or a code search that will silently drop `stars:`
and return unrelated files. The tag is the only thing that makes the query checkable, by a
reviewer or by `scripts/lint_search_report.py`. Untagged Google queries need no tag.

### Code search qualifiers

The complete qualifier set for code search: `repo:`, `org:`, `user:`, `enterprise:`,
`language:`, `license:`, `path:`, `symbol:`, `content:`, `is:` (`archived` / `fork` /
`vendored` / `generated`), plus regex in `/slashes/` and the boolean operators `AND`, `OR`,
`NOT`. There is nothing else.

- `language:go "sync.Pool"` — Go files containing the string
- `language:go symbol:WithContext` — symbol **definitions** only, not call sites
- `path:go.mod "go-redis"` — projects depending on go-redis
- `path:/(^|\/)go\.mod$/ "go-redis"` — same, anchored so `vendor/foo/go.mod.bak` cannot match
- `path:.github/workflows "go test"` — CI configs running Go tests
- `org:kubernetes language:go "context.WithTimeout"` — one org's codebase
- `"fatal error" NOT path:__testing__` — exclude a directory
- `errgroup NOT is:fork` — skip forks of the same code

`path:` also accepts globs: `path:*.go`, `path:src/*.js`, `path:/src/**/*.js`. A leading `/`
anchors to the repo root; `*` does not cross `/`, `**` does.

### Qualifiers that do NOT work in code search

| Do not use | Why | Use instead |
|---|---|---|
| `filename:go.mod` | legacy qualifier, not in current code search | `path:go.mod`, or a regex to anchor the exact name |
| `stars:>100` | repository-search qualifier — not available in code search | shortlist repos first (below), then scope with `repo:` / `org:` |
| `extension:go` | legacy qualifier | `path:*.go` or `language:go` |

### Repository search qualifiers

A separate engine over repo metadata (name, description, README, topics) — this is where
`stars:` is valid.

- `language:go stars:>=500 errgroup` — popular Go repos whose metadata mentions errgroup
- `topic:kubernetes stars:100..1000` — by topic within a star band
- `language:go pushed:>2025-06-01` — still maintained

**"Popular projects using X" needs two steps**, because no single query filters by stars and
by file content at once:

1. Repository search: `language:go stars:>=1000 <domain keyword>` → shortlist
2. Code search scoped to that shortlist: `org:<org> language:go "<pattern>"`

### Google + GitHub

- `site:github.com <library> <pattern>` — repos referencing a pattern
- `site:github.com/<org>/<repo> "<error message>"` — discussions inside one repo
- `site:github.com/<org>/<repo> inurl:issues "<error message>"` — narrow to that repo's issues

`site:` matches a URL prefix, so `site:github.com/issues` matches only the signed-in issue
dashboard — never a repository's issues, which live at `github.com/<org>/<repo>/issues/<n>`.

### Tactics

1. Shortlist by `stars:` in repository search, then read code with `repo:` / `org:` scoping
2. Use `language:` to avoid cross-language noise
3. Use `path:` to target file types (`path:Makefile`, `path:Dockerfile`, `path:*.yaml`)
4. Use `symbol:` when you want the definition and `content:` when you want the mention
5. Production code reveals real patterns — better than tutorials for idiomatic usage

## Stack Overflow

**Not reachable from `WebSearch`** (SKILL.md § Execution Environment). The patterns below are for
the user to run in Google: mark them `not run`, and attribute nothing to a Stack Overflow page.

### Patterns

- `<topic> golang site:stackoverflow.com` — Go questions. Tag syntax such as `[go]` does nothing
  in Google, which ignores the brackets; tags only filter inside Stack Overflow's own search box
- `<topic> mysql site:stackoverflow.com` — MySQL questions
- `"<exact error>" site:stackoverflow.com` — error-specific Q&A

There is no Google operator for "accepted answers only". Open the question and read the answer
marked accepted, and its date, before using it.

### In Stack Overflow's Search Box

- `[go] is:answer score:10 <topic>` — high-score answers only
- `[go] is:question votes:5 <topic>` — well-upvoted questions

These run in Stack Overflow's own search box, where `[tag]` is a real filter. They were not
re-verified in the 2026-09-24 review: Stack Overflow's help page is not reachable from this
environment either.

### Tactics

1. Prefer answers with code examples and explicit version numbers
2. Check answer dates — a 2018 Go answer may be obsolete
3. For Go questions you can search yourself, use `site:forum.golangbridge.org` and the project's GitHub issues

## RFC and Technical Standards

For protocol specifications, use authoritative standards bodies.

### Patterns

- `site:ietf.org RFC <number>` — IETF RFC lookup
- `"RFC <number>" <topic>` — RFC by number with topic context
- `site:ietf.org <protocol> specification` — find the relevant RFC
- Number already known: open `https://www.rfc-editor.org/rfc/rfc<number>.html`, no search needed
- `site:w3.org <web standard>` — W3C web standards
- `site:unicode.org <encoding topic>` — Unicode standards

### Examples

- `site:ietf.org RFC 9110 HTTP semantics` — HTTP semantics for every version; HTTP/1.1's message syntax is RFC 9112
- `"RFC 6455" WebSocket` — WebSocket protocol
- `site:ietf.org TLS 1.3 specification` — TLS 1.3 standard

## Performance Benchmarks

For technical selection, performance data must be recent and sourced.

### Patterns

- `benchmark <technology A> vs <technology B> after:YYYY-MM-DD` — comparisons someone has updated recently
- `"TechEmpower" <framework> benchmark` — the TechEmpower Framework Benchmarks, archived in 2026 (see Tactics)
- `<technology> benchmark filetype:pdf` — benchmark reports
- `<technology> 性能对比 实测 after:YYYY-MM-DD` — Chinese real-world benchmarks

### Examples

- `benchmark Go HTTP framework after:YYYY-MM-DD`
- `Redis vs Memcached benchmark methodology`
- `"TechEmpower" Go framework benchmark round`
- `Kafka RocketMQ 性能对比 实测 after:YYYY-MM-DD`

Replace `YYYY-MM-DD` with a date when you hand the query over; a date written into a reference
goes stale like any other.

### Tactics

1. Date each benchmark from the page: its run date, versions and hardware. An `after:` bound in
   the reusable query drops pages nobody has updated in years, but it filters on last-updated
   time, so it says nothing about when the benchmark was run
2. Prefer benchmarks that disclose hardware specs, methodology, and version numbers
3. Cross-check with at least one independent benchmark source
4. TechEmpower was the most widely cited HTTP throughput comparison, and it was never a neutral
   one: entries were written by each framework's own contributors and tuned for the test.
   TechEmpower ended the project on 2026-03-24 (GitHub issue TechEmpower/FrameworkBenchmarks
   #10932) and archived the repository, so published rounds stay readable and no new round will
   come. Quote it as a dated snapshot — name the round, its date and the test type (plaintext,
   JSON, fortunes) — treat a plaintext lead as saying little about an application that talks to a
   database, and look elsewhere for anything newer than its last round

## Common Mistakes in Programmer Search

1. **Using the full error text** when only the distinctive substring matters — strip variable names, paths, and timestamps, then quote what is left: `"context deadline exceeded" gRPC`.
2. **Trusting an old answer about a fast-moving library** — a 2020 gRPC answer may be obsolete. Check the version and the date on the page itself. An `after:` bound in the reusable query drops pages nobody has updated, but it cannot show that an answer describes current behaviour.
3. **Handing over a bare `site:github.com`** — name the repository: `site:github.com/<org>/<repo>`.
