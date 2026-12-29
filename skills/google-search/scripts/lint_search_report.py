#!/usr/bin/env python3
"""Semantic lint for this skill's query syntax, output reports, and docs.

Why this exists. Until 2026-08-13 every test in this skill was a keyword-existence check
against one concatenated blob of SKILL.md plus every reference file:

    ALL_CONTENT = SKILL.md + all references
    assert "stars:>" in ALL_CONTENT
    assert "filename:" in ALL_CONTENT

Two independent failures follow from that shape, and both were live:

1. The assertion cannot tell a *recommendation* from a *warning*. `filename:` and `stars:`
   are not valid GitHub code-search qualifiers, but the corpus-wide `in` check passes
   whether the doc recommends them or forbids them. The 111-test suite stayed green both
   before the fix (when they were recommended) and after (when they moved into a
   do-not-use table) -- it could not observe the correctness change at all.
2. The scope is the whole corpus, so any assertion can be satisfied by an unrelated file.
   "Does `site:` appear somewhere" says nothing about whether the GitHub section is right.

So the rules here check **values, structure, and scope** rather than vocabulary:

  Query syntax -- validate_query(query, engine)
    GQ001  balanced double quotes
    GQ002  balanced parentheses
    GQ003  no space between an operator's colon and its argument (`site: x` does not work)
    GQ004  boolean OR is uppercase
    GQ005  no operator Google has removed (`link:`, leading `+term`)
    GQ006  `related:` / `define:` are not used as the precision mechanism
    GQ007  `imagesize:` is not used in a web-search query (Images-only)
    GQ008  `before:` / `after:` carry a well-formed date
    GQ009  no qualifier that does not exist for the target engine
    GQ010  GitHub code search does not use `filename:` / `stars:` / `extension:`
    GQ011  GitHub repository search does not use code-only qualifiers
    GQ012  a GitHub query declares which engine it targets (reported `unknown`, not passed)
    GQ013  no query mixes qualifiers from both GitHub engines
    GQ014  no `[tag]` in a Google query (Google ignores the brackets)

  Output report -- lint_report(text)
    GS001  execution mode declared, and one of Quick / Standard / Deep
    GS002  degradation level declared, and one of Full / Partial / Blocked
    GS003  executed queries within the mode's budget
    GS004  reusable queries meet the mode's minimum count
    GS005  every key number carries an in-enum confidence label
    GS006  every key number carries an in-enum source-tier label
    GS007  no coined label (`Medium-High`, `Mixed official + practitioner`)
    GS008  no snippet-as-fact phrasing ("according to search results")
    GS009  a Full verdict cites a source in a source-bearing position
    GS010  Standard cites two or more source hosts and Deep three or more. Fewer is enough for Gate
           3's single factual claim with an official or primary source (Standard), and for a Partial
           or Blocked report that names what is missing
    GS011  a reusable query that was never executed is marked `not run`
    GS012  every query in the report is syntactically valid
    GS013  the report actually answers the question
    GS014  Standard/Deep state evidence-chain status
    GS015  Standard/Deep state key evidence
    GS016  Deep states source assessment
    GS017  one query does not declare two different engines in two places
    GS018  a Quick report contains no table (the Quick output shape)
    GS019  no executed query states its limit as a Google operator, which is no filter in `WebSearch`

  Docs -- lint_docs()
    GD001  no recommended query example uses an invalid qualifier
    GD002  the do-not-use table still names the invalid qualifiers
    GD003  no coined confidence label in label position
    GD004  the Gate 3 Target Confidence column holds only enum values
    GD005  worked-example key numbers use only enum labels
    GD006  mode budgets agree across SKILL.md, query-patterns.md, ai-search-and-termination.md
    GD007  the source-tier enum is enumerated in exactly one file
    GD008  every `site:` target is on the verified allow-list, with its evidence
    GD009  degradation levels are defined in SKILL.md only
    GD010  every recommended Google example is valid Google syntax
    GD011  no instruction makes `before:`/`after:` mandatory or calls it proof of recency
    GD012  no literal date inside a date operator (outside dated samples and probe records)
    GD013  a `site:` pattern for a host the search tool cannot reach says the user runs it

A rule deliberately returns `unknown` instead of a pass when the input does not let it decide, and
its message says what is missing; every such place below passes `"unknown"`. GS003, for example,
needs an explicit executed-query list, which a Quick answer does not have, and GQ012 needs to know
which GitHub engine a query targets. `language:go errgroup stars:>100` is a valid repository
search *and* the exact thing someone writes when they wanted code from popular projects and
did not know `stars:` is unavailable there; no property of the string separates those. So the
engine is declared by the author (`[github-code]` / `[github-repo]` before the query) or the
guess is reported. A check that cannot see its subject must say so instead of failing open.

Usage:
  python3 scripts/lint_search_report.py                      # lint the skill's own docs
  python3 scripts/lint_search_report.py report.md            # grade one output report
  python3 scripts/lint_search_report.py --self-test          # grade the linter itself
"""
from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SKILL_MD = SKILL_DIR / "SKILL.md"
REFS_DIR = SKILL_DIR / "references"

# ── Closed enums (canonical definition: SKILL.md Gate 3 and Output Contract field 7) ─

CONFIDENCE = ("High", "Medium", "Low")
SOURCE_TIERS = (
    "Official",
    "Primary document/data",
    "Reputable third-party",
    "Practitioner report",
    "OSINT",
    "Adversary claim",
)
# The conclusion types of Gate 3, by the words that open their rows. Only the first is settled by
# one source.
DEGRADATION = ("Full", "Partial", "Blocked")
MODES = ("Quick", "Standard", "Deep")

# mode -> (max executed queries, min reusable queries)
MODE_BUDGET = {"Quick": (2, 2), "Standard": (5, 3), "Deep": (8, 5)}
# mode -> sources a Full answer compares (SKILL.md Gates 3 and 6). Quick rests on one.
MIN_SOURCES = {"Standard": 2, "Deep": 3}

COINED_LABEL = re.compile(
    r"`?(?:Medium[-\s]?High|High[-\s]?Medium|Low[-\s]?Medium|Medium[-\s]?Low"
    r"|Mixed\s+[\w-]+(?:\s*\+\s*[\w-]+)+)`?",
    re.IGNORECASE,
)
NEGATION = re.compile(
    r"\b(?:not|never|no|do not|don't|avoid|instead of|rather than|forbidden|invalid|"
    r"is not a)\b",
    re.IGNORECASE,
)

# GD011: "always add `after:`", "forgetting `after:`", "`after:` ... for current behaviour"
DATE_OP_MANDATORY = re.compile(
    r"\b(?:always|must)\s+(?:add|use|include|append)\s+(?:an?\s+)?`?(?:after|before):"
    r"|\bforget(?:s|ting)?\s+`?(?:after|before):",
    re.IGNORECASE,
)
DATE_OP_AS_PROOF = re.compile(
    r"`?(?:after|before):[^.\n]{0,80}?\b(?:for current behaviou?r|guarantees?|ensures?|"
    r"only (?:recent|new|current))",
    re.IGNORECASE,
)
# GD012: a literal date inside a date operator (`after:2024-01-01`, `before:2026`)
LITERAL_DATE_OP = re.compile(r"\b(?:after|before):\d{4}\b[-/\d]*")

# ── Operator vocabularies ───────────────────────────────────────────────────────

GOOGLE_DOCUMENTED = {"site", "filetype", "before", "after"}
GOOGLE_UNDOCUMENTED = {"intitle", "allintitle", "intext", "allintext", "inurl", "allinurl"}
GOOGLE_UNRELIABLE = {"related", "define", "imagesize"}
GOOGLE_REMOVED = {"link", "info", "cache"}
GOOGLE_OPERATORS = (
    GOOGLE_DOCUMENTED | GOOGLE_UNDOCUMENTED | GOOGLE_UNRELIABLE | GOOGLE_REMOVED
)

GITHUB_CODE_QUALIFIERS = {
    "repo", "org", "user", "enterprise", "language", "license",
    "path", "symbol", "content", "is",
}
GITHUB_REPO_QUALIFIERS = {
    "repo", "org", "user", "language", "license", "topic", "stars", "forks",
    "size", "created", "pushed", "followers", "help-wanted-issues",
    "good-first-issues", "archived", "is", "in", "mirror", "template", "fork",
}
GITHUB_LEGACY = {"filename": "path", "extension": "path or language"}

# Which engine a qualifier proves. SHARED proves nothing.
GITHUB_CODE_ONLY = GITHUB_CODE_QUALIFIERS - GITHUB_REPO_QUALIFIERS
GITHUB_REPO_ONLY = GITHUB_REPO_QUALIFIERS - GITHUB_CODE_QUALIFIERS
GITHUB_SHARED = GITHUB_CODE_QUALIFIERS & GITHUB_REPO_QUALIFIERS
GITHUB_ALL = GITHUB_CODE_QUALIFIERS | GITHUB_REPO_QUALIFIERS

ENGINES = ("google", "github-code", "github-repo")
ENGINE_TAG = re.compile(r"\[(google|github-code|github-repo)\]", re.IGNORECASE)

DATE_RE = re.compile(r"^\d{4}$|^(\d{4})([-/])(\d{1,2})\2(\d{1,2})$")
OPERATOR_RE = re.compile(r"(?<![\w/.])-?([A-Za-z][\w-]*):")
# `[go]` filters by tag inside Stack Overflow's own search box; Google drops the brackets and
# searches the bare word, so in a Google query it only *looks* like a filter.
BRACKET_TAG = re.compile(r"\[[A-Za-z0-9.+#-]+\]")

# ── `site:` targets (GD008) ─────────────────────────────────────────────────────
# An allow-list, not a deny-list: every `site:` value the docs use must be here with the
# evidence that it exists and holds the content the docs send people to. A deny-list only
# catches the wrong domains someone already noticed; the 2026-09-24 review found five that
# nobody had (`xinhua.net`, `tax.gov.cn`, `gov.uk/dhsc`, `site:government`, `redcross.org`
# for war casualties). Adding a domain to the docs therefore means checking it first.
#
# curl = `curl https://<host>/` status on 2026-09-24 (403 = exists, bot-blocked).
# websearch = `WebSearch` with allowed_domains=[host] returned pages on that host, used where
# the sandbox proxy could not complete a TLS connection (common for .gov.cn hosts).
VERIFIED_SITES = {
    **{h: "curl 200" for h in (
        "go.dev", "github.com", "pkg.go.dev", "juejin.cn", "x.com", "wanfangdata.com.cn",
        "unicode.org", "studygolang.com", "redis.io", "pubmed.ncbi.nlm.nih.gov",
        "learnku.com", "kubernetes.io", "kafka.apache.org", "icode9.com", "haicoder.net",
        "forum.golangbridge.org", "finance.yahoo.com", "docs.docker.com", "reliefweb.int",
        "go.dev/blog", "go.dev/doc", "go.dev/ref", "go.dev/doc/devel",
        "github.com/redis/go-redis",
    )},
    **{h: "curl 3xx" for h in (
        "zhihu.com", "ietf.org", "csdn.net", "who.int", "w3cschool.cn", "reuters.com",
        "php.cn", "jb51.net", "youtube.com", "xinhuanet.com", "news.cn", "xiaohongshu.com",
        "w3.org", "tiktok.com", "t.me", "quora.com", "pinterest.com", "nih.gov", "irs.gov",
        "federalregister.gov", "fda.gov", "eastmoney.com", "docs.github.com", "codenong.com",
        "cnki.net", "cnblogs.com", "caixin.com", "gov.uk", "techempower.com", "icrc.org",
    )},
    **{h: "curl 403" for h in (
        "stackoverflow.com", "dev.mysql.com", "platform.openai.com", "medium.com",
        "csdnimg.cn", "codeleading.com", "cms.gov", "apnews.com",
    )},
    **{h: "websearch allowed_domains" for h in (
        "gov.cn", "mof.gov.cn", "stats.gov.cn", "chinatax.gov.cn", "nhsa.gov.cn",
        "nhc.gov.cn", "cninfo.com.cn", "yicai.com", "segmentfault.com", "shuzhiduo.com",
        "un.org", "gov.au", "europa.eu",
    )},
    "reddit.com": "named in WebSearch's 400 refusal, 2026-12-23",
    # a top-level domain, not a host: `.gov` and `.edu` are US registries
    "gov": "US TLD — never matches gov.uk / gov.cn",
    "edu": "US TLD",
}
# Values that are real but wrong for the use the docs once made of them. They may appear only
# inside a sentence that refutes them.
KNOWN_BAD_SITES = {
    "github.com/issues": "the signed-in dashboard (404 anonymously), never a repo's issues",
    "gov.uk/dhsc": "a redirect; the department's pages live under /government/",
}
SITE_VALUE = re.compile(r"(?<![\w.-])-?site:([^\s`)\"'|,]+)")
PLACEHOLDER_SITES = {
    "official-domain.com", "vendor.com", "vendor.com/docs", "domain.com",
    "publisher-domain.com", "repost-domain.com", "low-value-domain.com",
}

# A limit typed into the query as a Google operator, which is not a filter in `WebSearch` (SKILL.md
# § Execution Environment). `probe_websearch.py` re-measures this.
TYPED_LIMIT = re.compile(r"(?<![\w/.])-?(?:site|filetype|before|after):(?=\S)", re.IGNORECASE)
# How a domain limit is recorded after an executed query: (allowed_domains: go.dev, pkg.go.dev)
TOOL_LIMIT = re.compile(r"(allowed|blocked)_domains`?\s*[:=]\s*([^()\n;]+)", re.IGNORECASE)
HOST_NAME = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", re.IGNORECASE)
UNREACHABLE_LINE = re.compile(r"^\*\*Unreachable hosts:\*\*(.+)$", re.MULTILINE)
FOR_THE_USER = re.compile(
    r"for\s+the\s+user\s+to\s+run|cannot\s+(?:be\s+)?reach|not\s+reachable", re.IGNORECASE)

SNIPPET_AS_FACT = re.compile(
    r"according to (?:the )?search results"
    r"|search results (?:say|show|indicate|suggest)"
    r"|根据搜索结果"
    r"|搜索结果显示",
    re.IGNORECASE,
)


class Finding:
    """One rule violation. `severity` is error, warn, or unknown."""

    __slots__ = ("rule", "severity", "message", "where")

    def __init__(self, rule: str, message: str, severity: str = "error", where: str = ""):
        self.rule = rule
        self.severity = severity
        self.message = message
        self.where = where

    def __repr__(self) -> str:
        loc = f" [{self.where}]" if self.where else ""
        return f"{self.severity.upper()} {self.rule}{loc}: {self.message}"


# ── Text helpers ────────────────────────────────────────────────────────────────


def strip_fenced(text: str) -> str:
    """Blank fenced code blocks, preserving line count and offsets."""
    out, fenced = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            out.append("")
            continue
        out.append("" if fenced else line)
    return "\n".join(out)


def strip_quoted(query: str) -> str:
    """Replace quoted spans with NULs so operators inside phrases are not parsed.

    Substituting rather than deleting keeps offsets and prevents two neighbouring
    tokens from fusing into a third that was never written.
    """
    return re.sub(r'"[^"]*"', lambda m: "\x00" * len(m.group(0)), query)


def logical_lines(text: str):
    """Yield logical units, joining markdown soft wraps but never merging a table row,
    list item, or heading into its neighbour.

    A hard-wrapped paragraph is one sentence to a human and must be one window to the
    linter: splitting on `\\n` would strand a negation ("Never invent ... ") on the line
    above the token it negates, and the rule would fire on the sentence forbidding the
    very thing it looks for.
    """
    buf: list[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        starts_unit = (
            not stripped
            or stripped.startswith(("|", "#", ">"))
            or re.match(r"^[-*+]\s|^\d+\.\s", stripped)
        )
        if starts_unit:
            if buf:
                yield " ".join(buf)
                buf = []
            if stripped:
                buf = [stripped]
        else:
            buf.append(stripped)
    if buf:
        yield " ".join(buf)


def sentences(text: str):
    for unit in logical_lines(text):
        for part in re.split(r"(?<=[.!?;])\s+", unit):
            if part.strip():
                yield part


def section(text: str, heading: str) -> str:
    """Return one markdown section's body, from its heading to the next heading of
    the same or higher level. Returns "" when the heading is absent."""
    m = re.search(rf"^(#{{1,6}})\s+{re.escape(heading)}\s*$", text, re.MULTILINE)
    if not m:
        return ""
    level = len(m.group(1))
    rest = text[m.end():]
    nxt = re.search(rf"^#{{1,{level}}}\s+\S", rest, re.MULTILINE)
    return rest[: nxt.start()] if nxt else rest


def table_rows(text: str):
    """Yield markdown table rows as lists of stripped cells, skipping separators."""
    for line in text.split("\n"):
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        yield cells


# ── Query syntax ────────────────────────────────────────────────────────────────


def detect_engine(query: str) -> str:
    """Classify which engine a query is written for.

    Returns one of ENGINES, or `github-ambiguous` / `github-conflict`.

    Detection is a *guess*, and for GitHub it is a guess about intent, not syntax:
    `language:go errgroup stars:>100` is a perfectly valid repository search, and also
    exactly what someone writes when they wanted popular projects' code and did not know
    `stars:` is unavailable in code search. Nothing in the string distinguishes the two.
    So a query carrying GitHub qualifiers must declare its engine; the caller passes it
    explicitly, or `validate_query` reports that it had to guess.
    """
    bare = strip_quoted(query)
    ops = {m.group(1).lower() for m in OPERATOR_RE.finditer(bare)}
    ops -= {"http", "https"}
    if ops & GOOGLE_OPERATORS:
        return "google"
    gh = ops & GITHUB_ALL
    if not gh and not (ops & set(GITHUB_LEGACY)):
        return "google"
    if (gh & GITHUB_CODE_ONLY) and (gh & GITHUB_REPO_ONLY):
        return "github-conflict"
    if gh & GITHUB_CODE_ONLY:
        return "github-code"
    if gh & GITHUB_REPO_ONLY:
        return "github-repo"
    if ops & set(GITHUB_LEGACY):
        # both engines reject these; report against code search, where they used to work
        return "github-code"
    return "github-ambiguous"


def validate_query(query: str, engine: str | None = None) -> list[Finding]:
    """Check one query string. `engine` is google, github-code, or github-repo.

    Passing `engine=None` means "I do not know" — the guess is reported as GQ012 rather
    than applied silently, because the two GitHub engines accept different qualifiers and
    picking one for the author hides the mismatch instead of surfacing it.
    """
    findings: list[Finding] = []
    where = query
    declared = engine is not None
    if not declared:
        engine = detect_engine(query)

    if engine == "github-conflict":
        findings.append(
            Finding(
                "GQ013",
                "mixes code-search-only and repository-search-only qualifiers; no single "
                "GitHub engine accepts this query",
                where=where,
            )
        )
        engine = "github-code"
    elif engine == "github-ambiguous":
        findings.append(
            Finding(
                "GQ012",
                "GitHub query is valid for both engines; declare it with [github-code] or "
                "[github-repo] so the qualifiers can be checked",
                "unknown",
                where,
            )
        )
        engine = "github-shared"
    elif not declared and engine.startswith("github"):
        findings.append(
            Finding(
                "GQ012",
                f"engine not declared; assuming {engine}. Tag the query [github-code] or "
                f"[github-repo] — the engines take different qualifiers",
                "unknown",
                where,
            )
        )

    if query.count('"') % 2:
        findings.append(Finding("GQ001", "unbalanced double quote", where=where))
    bare = strip_quoted(query)
    if bare.count("(") != bare.count(")"):
        findings.append(Finding("GQ002", "unbalanced parenthesis", where=where))

    for m in OPERATOR_RE.finditer(bare):
        op = m.group(1).lower()
        if op in ("http", "https"):
            continue
        arg = bare[m.end():]
        if arg[:1] == " ":
            findings.append(
                Finding("GQ003", f"`{op}:` has a space before its argument", where=where)
            )
        value = arg.split(" ")[0].strip("\x00")

        if engine == "google":
            if op in GOOGLE_REMOVED:
                findings.append(
                    Finding("GQ005", f"`{op}:` was removed by Google and returns nothing",
                            where=where)
                )
            elif op in GOOGLE_UNRELIABLE:
                sev = "error" if op == "imagesize" else "warn"
                rule = "GQ007" if op == "imagesize" else "GQ006"
                findings.append(
                    Finding(rule, f"`{op}:` is unreliable in web search", sev, where)
                )
            elif op in ("before", "after"):
                if not DATE_RE.match(value) or not _date_in_range(value):
                    findings.append(
                        Finding("GQ008", f"`{op}:{value}` is not a valid date", where=where)
                    )
            elif op not in GOOGLE_OPERATORS:
                findings.append(
                    Finding("GQ009", f"`{op}:` is not a Google operator", where=where)
                )
        elif engine == "github-code":
            if op in GITHUB_LEGACY:
                findings.append(
                    Finding(
                        "GQ010",
                        f"`{op}:` is not a GitHub code-search qualifier; "
                        f"use {GITHUB_LEGACY[op]}",
                        where=where,
                    )
                )
            elif op == "stars":
                findings.append(
                    Finding(
                        "GQ010",
                        "`stars:` is repository-search only; shortlist repos first, "
                        "then scope code search with repo:/org:",
                        where=where,
                    )
                )
            elif op not in GITHUB_CODE_QUALIFIERS:
                findings.append(
                    Finding("GQ009", f"`{op}:` is not a code-search qualifier", where=where)
                )
        elif engine == "github-repo":
            if op in GITHUB_CODE_ONLY:
                findings.append(
                    Finding("GQ011", f"`{op}:` is code-search only", where=where)
                )
            elif op in GITHUB_LEGACY:
                findings.append(
                    Finding("GQ010", f"`{op}:` is a legacy qualifier", where=where)
                )
            elif op not in GITHUB_REPO_QUALIFIERS:
                findings.append(
                    Finding("GQ009", f"`{op}:` is not a repository qualifier", where=where)
                )
        elif engine == "github-shared":
            # engine undeclared and unguessable: only qualifiers both engines accept can
            # be judged, so anything else is reported rather than assumed valid
            if op in GITHUB_LEGACY:
                findings.append(
                    Finding("GQ010", f"`{op}:` is a legacy qualifier", where=where)
                )
            elif op not in GITHUB_SHARED:
                findings.append(
                    Finding(
                        "GQ009",
                        f"`{op}:` is not accepted by both engines; declare which one",
                        where=where,
                    )
                )

    if engine == "google":
        tag = BRACKET_TAG.search(ENGINE_TAG.sub(" ", bare))
        if tag:
            findings.append(
                Finding(
                    "GQ014",
                    f"`{tag.group(0)}` does not filter by tag in Google, which ignores the "
                    f"brackets; tag syntax works only in Stack Overflow's own search box",
                    where=where,
                )
            )

    if re.search(r"(?:^|\s)\+\w", bare):
        findings.append(
            Finding("GQ005", "the `+` operator was removed; quote the term instead",
                    where=where)
        )
    terms = [t for t in re.split(r"\s+", bare) if t]
    if any(t == "or" for t in terms) and len(terms) > 1:
        findings.append(
            Finding("GQ004", "boolean OR must be uppercase", where=where)
        )
    return findings


def _date_in_range(value: str) -> bool:
    """Construct the date rather than range-checking its parts.

    A month/day range check accepts `2026-02-31`. And the bare-year form has to go through
    the same construction, or `after:0000` passes while `after:0000-01-01` fails — the same
    value expressed two ways getting two verdicts.
    """
    m = DATE_RE.match(value)
    if not m:
        return False
    year, month, day = (
        (int(m.group(1)), int(m.group(3)), int(m.group(4)))
        if m.group(1)
        else (int(value), 1, 1)
    )
    try:
        date(year, month, day)
    except ValueError:
        return False
    return True


# ── Output report ───────────────────────────────────────────────────────────────


def _field_value(text: str, label: str) -> str:
    """Value of an Output Contract field, whether written as a table row, a
    `Label: value` line, or a heading followed by a block."""
    for cells in table_rows(text):
        for i, cell in enumerate(cells):
            if re.search(rf"\*{{0,2}}{re.escape(label)}\*{{0,2}}", cell, re.IGNORECASE):
                tail = [c for c in cells[i + 1:] if c]
                if tail:
                    return " ".join(tail)
    # tolerate trailing words before the colon: the contract calls field 4 "Evidence chain
    # status", and a report may write "Sources opened:" or "Key evidence and gaps:"
    m = re.search(
        rf"^\s*(?:[-*]\s*)?\**{re.escape(label)}[^:：\n]{{0,24}}\**\s*[:：][^\S\n]*(.*[^\s*].*)$",
        text,
        re.IGNORECASE | re.MULTILINE,
    )
    if m:
        return m.group(1).strip()
    body = section(text, label)
    if body:
        return body.strip()
    return _led_block(text, re.compile(rf"^\W*{re.escape(label)}\b", re.IGNORECASE))


def _led_block(text: str, lead: re.Pattern) -> str:
    """The list or table under the first line that matches `lead`. A line ending in a colon
    ("Not run:") divides the list; any other prose ends it."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if not lead.search(line) or any(_looks_like_query(q) for q in _backticked(line)):
            continue
        block = []
        for nxt in lines[i + 1:]:
            if LIST_LINE.match(nxt):
                block.append(nxt)
            elif nxt.strip() and not re.search(r"[:：]\W*$", nxt):
                break
        if block:
            return "\n".join(block)
    return ""


# The mode and level as people write them: `Quick · Full`, `**Standard mode · Partial.**`,
# `**Mode:** Standard · **Result:** Blocked`, `- **模式与结果**：Standard · Partial`.
HEADER = re.compile(
    rf"^[^\n`|]{{0,30}}?\b({'|'.join(MODES)})\b(?:\s*(?:mode|模式))?\**\s*[·|/,，]\s*"
    rf"(?:\**\w+\**\s*[:：]\**\s*)?\**({'|'.join(DEGRADATION)})\b\**",
    re.MULTILINE,
)


def _header_line(text: str):
    m = HEADER.search(text)
    return (m.group(1), m.group(2)) if m else (None, None)


def _backticked(text: str) -> list[str]:
    return [m.group(1).strip() for m in re.finditer(r"`([^`\n]+)`", text)]


def _split_items(text: str, seps: str = "\n,;·") -> list[str]:
    """Split a list of queries into items, never cutting inside a backticked span.

    A query may legitimately contain a comma, and splitting through it would leave two
    fragments with no complete backtick pair -- the query would then be skipped entirely
    and the rule would fail open on exactly the input it exists to check.
    """
    items, buf, in_ticks, depth = [], [], False, 0
    for ch in text:
        if ch == "\n":
            depth = 0
        elif not in_ticks:
            depth = max(0, depth + (ch in "(（") - (ch in ")）"))
        if ch == "`":
            in_ticks = not in_ticks
            buf.append(ch)
        elif ch in seps and not in_ticks and not depth:
            items.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    items.append("".join(buf))
    return [i for i in items if i.strip()]


def _looks_like_query(s: str) -> bool:
    if re.fullmatch(r"-?[\w-]+:", s.strip()):
        return False        # `after:` on its own is the operator's name
    if OPERATOR_RE.search(strip_quoted(s)):
        return True
    return len(s.split()) >= 3 or '"' in s


def _run_queries(line: str) -> list[str]:
    """Queries on one line of an executed-query list. With the domain moved into a parameter a
    real query may be a word or two, so a recorded limit marks the span before it as a query."""
    spans = _backticked(line)
    return spans[:1] if TOOL_LIMIT.search(line) else [q for q in spans if _looks_like_query(q)]


def _query_instances(text: str) -> list[tuple[str, str | None, str]]:
    """Every query *occurrence* as (query, declared engine or None, location).

    Deliberately not a `{query: engine}` dictionary. Keying on the query text lets one
    declaration vouch for the same query everywhere else in the report — tag the executed
    line and the untagged copy under Reusable queries inherits it — and a second occurrence
    silently overwrites the first, so which of two conflicting tags wins depends on document
    order. Each occurrence is checked where it stands.
    """
    out: list[tuple[str, str | None, str]] = []
    for lineno, line in enumerate(text.split("\n"), 1):
        # bind the tag to its own comma-separated item: a reusable list may declare one
        # query's engine and leave the next one undeclared
        for item in _split_items(line, ",;·"):
            m = ENGINE_TAG.search(item)
            engine = m.group(1).lower() if m else None
            for q in _backticked(item):
                if _looks_like_query(q):
                    out.append((q, engine, f"line {lineno}: {q}"))
    return out


LIST_LINE = re.compile(r"^\s*(?:[-*+]\s|\d+[.)]\s|\|)")
# Which list holds queries the agent ran. Only a labelled one: real answers also list, with the
# same bullets, queries for the user, operators they explain and files they mention. The first
# version took every such bullet as executed and put 55 GS019 errors on 36 answers whose recorded
# searches held no operator at all (2026-12-23).
EXECUTED_LEAD = re.compile(
    r"^\W*(?:Round \d|Quer(?:y|ies)(?: (?:executed|run))?\W*(?:[:：]|$)|已执行)", re.IGNORECASE)
REUSABLE_LEAD = re.compile(r"\breus(?:e|able)\b|可复用", re.IGNORECASE)
HAND_OFF_LEAD = re.compile(r"\bGoogle\b.{0,12}(?:[:：]|\*\*)\s*$|other queries", re.IGNORECASE)
MARKDOWN_LINK = re.compile(r"\[[^\]\n]+\]\((https?://[^)\s]+)\)")
HOST_IN_URL = re.compile(r"https?://([^/\s)\]`]+)")
HOST_IN_TICKS = re.compile(r"`([a-z0-9][a-z0-9.-]*\.[a-z]{2,})(?:/[^`]*)?`")
SOURCE_CONTEXT = re.compile(
    r"Key evidence|Sources?|Page[s]? opened|Opened|Cited|Retrieved|来源|已打开|引用",
    re.IGNORECASE,
)

# A field label is the label *plus its colon*. Matching the bare word would swallow a
# conclusion that happens to open with it ("Queries against the API are capped at 100/s"),
# and GS013 would then report a missing answer that is right there.
FIELD_LABEL = re.compile(
    r"^\s*(?:[-*]\s*)?\**(?:Round \d|已执行查询"
    r"|(?:Quer(?:y|ies)|Reusable queries|Key numbers|Evidence chain|Key evidence|"
    r"Source assessment|Source[s]?|Page[s]? opened|Execution mode|Degradation level|"
    r"Gates?|Conclusion|来源)[^:：\n]{0,24}[:：])",
    re.IGNORECASE,
)


def unreachable_hosts(skill_text: str) -> list[str]:
    """The hosts SKILL.md says the search tool refuses. SKILL.md holds the only copy: the agent
    reads it there, and GD013 and `probe_websearch.py` parse it."""
    m = UNREACHABLE_LINE.search(skill_text)
    return [h.lower() for h in _backticked(m.group(1))] if m else []


def query_key(query: str, limits: str = "") -> tuple[str, frozenset[str], frozenset[str]]:
    """(words, allowed hosts, blocked hosts): the same key for a query run with tool parameters
    and for its Google spelling, so `x` (allowed_domains: go.dev) equals `x site:go.dev`."""
    hosts: dict[str, set[str]] = {"allowed": set(), "blocked": set()}
    for kind, value in TOOL_LIMIT.findall(limits):
        hosts[kind.lower()] |= {h.lower() for h in HOST_NAME.findall(value)}
    for m in SITE_VALUE.finditer(query):
        kind = "blocked" if m.group(0).startswith("-") else "allowed"
        hosts[kind].add(m.group(1).split("/")[0].lower())
    words = re.sub(r"\bOR\b|[()]", " ", SITE_VALUE.sub(" ", query))
    return (re.sub(r"\s+", " ", words).strip().lower(),
            frozenset(hosts["allowed"]), frozenset(hosts["blocked"]))


def _hosts(text: str) -> set[str]:
    return {m.group(1).lower() for m in HOST_IN_URL.finditer(text)} | {
        m.group(1).lower() for m in HOST_IN_TICKS.finditer(text)
    }


def _pages(text: str) -> set[str]:
    """Distinct pages cited as a URL or as a backticked host and path."""
    found = re.findall(r"https?://([^\s)\]`>]+)", text) + [
        m.group(0).strip("`") for m in HOST_IN_TICKS.finditer(text)
    ]
    pages = {re.sub(r"#.*$", "", page).rstrip("/.,;:") for page in found}
    return {page for page in pages if "/" in page}


def _prose_weight(text: str) -> float:
    """Rough content count that works for English and Chinese alike.

    Numbers count. For a factual question the number often *is* the answer — "The default is
    2." is complete — and a weight that ignored it would rank that below a longer sentence
    saying less.
    """
    stripped = re.sub(r"`[^`]*`", " ", text)
    stripped = re.sub(r"https?://\S+", " ", stripped)
    words = re.findall(r"[A-Za-z][A-Za-z'’-]+", stripped)
    numbers = re.findall(r"\b\d+\b", stripped)
    cjk = re.findall(r"[一-鿿]", stripped)
    return len(words) + len(numbers) + len(cjk) / 2


def _prose_residue(body: str) -> str:
    """Free prose left after removing structure: the header, query bullets, labeled
    fields, table rows, and bare URLs. What remains is where an unlabeled conclusion
    lives."""
    out = []
    for line in body.split("\n"):
        s = line.strip()
        if not s or s.startswith("|") or s.startswith("#"):
            continue
        s = HEADER.sub("", s, count=1).strip()     # the answer may follow on the same line
        if not s or FIELD_LABEL.match(s):
            continue
        if re.match(r"^\s*[-*]\s*(?:\[[a-z-]+\]\s*)?`", s):
            continue
        if re.fullmatch(r"(?:[-*]\s*)?https?://\S+", s):
            continue
        out.append(s)
    return " ".join(out)


# The rows of Gate 3 that need more than one source, as reports spell them.
OTHER_ROWS = re.compile(
    r"\b(?:best[\s-]practice|recommendation|numeric[\s-]claim|measured|estimated|benchmark|comparison"
    r"|ranking|person|entity|identification|disputed|fast-moving)\b"
    r"|最佳实践|推荐|建议|数字类|测量|估算|对比|比较|排名|人物|实体|争议|快速变化",
    re.IGNORECASE,
)
SINGLE_FACT = re.compile(r"\bsingle[\s-]fact|单一事实|单个事实", re.IGNORECASE)
FIRST_HAND = re.compile(r"\b(?:official|primary|first-party)\b|官方|一手", re.IGNORECASE)
SATISFIED = re.compile(r"[✅✓]|\b(?:satisfied|found|opened)\b|已满足|已找到|已打开", re.IGNORECASE)
# "not a measured number", "missing: none", "no cross-check needed": these say that nothing is lacking.
NOTHING_LACKING = re.compile(
    r"\bnot an? (?:numeric[\s-]claim|measured|estimated)[^:：→]*"
    r"|\b(?:nothing|none|no links?)(?: is| are)? missing\b|\bno missing links?\b|\bmissing(?: links?)?\s*[:：]\s*(?:none|nothing)\b"
    r"|\bno (?:second source|cross-check)(?: is)? (?:needed|required)\b"
    r"|\b(?:second source|cross-check) is not (?:needed|required)\b|无缺失|没有缺失|缺失\s*[:：]\s*无",
    re.IGNORECASE,
)
LACKING = re.compile(
    r"\b(?:no|not|none|never|zero|0|without|missing|lack(?:s|ing)?|need(?:s|ed)?|requires?|required"
    r"|un\w+|blocked|pending|incomplete|fail\w*|cannot|snippets?|cit(?:es|ing)|quot(?:es|ing))\b"
    r"|n't\b|[❌✗]|未|没|缺|不",
    re.IGNORECASE,
)
# The forms in which a report says that a source or link is not there. "No conflict between sources"
# is not one of them.
NAMED_GAP = re.compile(
    r"\b(?:missing|absent|unsatisfied|unmet|unavailable|unreachable|incomplete|lack(?:s|ing)?)\b"
    r"|\b(?:not|none|never|cannot|could not|\w+n't)(?: \w+){0,2} (?:found|find|satisfied|met|available"
    r"|opened|reached|located)\b|\b(?:nothing|no results?|no evidence)(?: was| were)? found\b"
    r"|\bno (?!conflict|disagree|contradict)(?:[\w-]+ ){0,3}(?:source|page|report|benchmark|dataset|record"
    r"|figure|guidance|basis|cross-check|confirmation)s?\b"
    r"|\bsingle[\s-]source\b|\bonly (?:one|1|two|2)\b|\bstill (?:needed|open)\b|[❌✗]"
    r"|\bpaywall(?:s|ed)?\b|\b(?:behind|needs|requires) an? (?:login|sign-in|subscription)\b"
    r"|\b40[134]\b(?=\s*(?:[),;.·，；。）]|$|forbidden|error|not found))"
    r"|缺少|缺失|尚缺|仍缺|未找到|没找到|没有找到|未满足|未能|单一来源|(?:只有|只找到|仅找到|仅有?)\s*[一两12]"
    r"|付费墙|需要?(?:登录|付费|订阅)",
    re.IGNORECASE,
)
# "2 of 3 sources found", "3 个来源中找到 2 个"
N_OF_M = re.compile(
    r"\b(?P<n>\d|zero|one|two)(?:(?: out)? of (?:the )?|/)(?P<m>\d|two|three)"
    r"(?= (?:[\w-]+ )?(?:sources?|links?|pages?|reports?|benchmarks?|datasets?|records?|found|satisfied)\b)"
    r"|(?P<m_zh>[\d两三])\s*[个篇份条项][^，；。]{0,8}中[^，；。]{0,8}?(?P<n_zh>[\d一两])\s*[个篇份条项]",
    re.IGNORECASE,
)
SMALL_NUMBERS = {"zero": "0", "one": "1", "two": "2", "three": "3", "一": "1", "两": "2", "三": "3"}
# "Found" does not say that the Gate 3 row is met, and "partly satisfied" says that it is not.
SAYS_SATISFIED = re.compile(r"[✅✓]|(?<!ly )(?<!almost )(?<!half )(?<!be )\bsatisfied\W*$|(?<!部分)已满足\W*$",
                            re.IGNORECASE)


def _names_a_gap(chain: str) -> bool | None:
    """Whether the evidence chain field says which source or link is missing. False: it says of every
    link that it is satisfied. None: it does not say either in a form this rule knows."""
    rest = NOTHING_LACKING.sub(" ", chain)
    for match in N_OF_M.finditer(rest):
        n, m = (SMALL_NUMBERS.get(x.lower(), x) for x in (match["n"] or match["n_zh"], match["m"] or match["m_zh"]))
        if n < m:
            return True
    if NAMED_GAP.search(rest):
        return True
    links = re.split(r"[,;·|，；、。]|\. |\band\b", re.sub(r"^[^,;·|，；、。:：→]*[:：→]", "", rest))
    links = [link for link in links if re.search(r"[\w✅✓]", link)]
    return False if links and not LACKING.search(rest) and all(map(SAYS_SATISFIED.search, links)) else None


def _one_source_is_enough(chain: str) -> bool | None:
    """Whether the evidence chain field shows a claim that one source settles. None: it does not say.

    Only a field that states the official or primary source as satisfied, and nothing as lacking,
    counts. The ways to write that a source is absent have no end, so an unclear field is None.
    """
    rest = NOTHING_LACKING.sub(" ", chain)
    if OTHER_ROWS.search(rest):
        return False
    if (SINGLE_FACT.search(rest) and FIRST_HAND.search(rest) and SATISFIED.search(rest)
            and not LACKING.search(rest)):
        return True
    return None


def _source_count_finding(mode: str, level: str | None, hosts: set[str], pages: set[str],
                          chain: str) -> Finding | None:
    """GS010 for a report that cites fewer hosts than its mode asks for.

    A host is not a source: two independent pages can share one host, and one publisher can own two.
    So a count of hosts never proves independence, and enough pages on too few hosts is `unknown`.
    """
    needed = MIN_SOURCES[mode]
    cited = f"{mode} mode cites {len(hosts)} source host(s)"
    enough = _one_source_is_enough(chain) if mode == "Standard" and hosts else False
    if enough:
        return None
    if level == "Partial" and not hosts:
        return Finding("GS010", f"{cited}: a Partial answer rests on a page, and without one the level is Blocked")
    if level in ("Partial", "Blocked"):
        # Below Full, a missing source is an honest result, provided the report names it.
        gap = _names_a_gap(chain)
        if gap:
            return None
        if gap is None:
            return Finding("GS010", f"{cited}; the evidence chain status of this {level} report does not say in a "
                           "known form which one is missing (for example: official basis satisfied, practitioner "
                           "report not found)", "unknown")
        cited += f", and the evidence chain status of this {level} report says that nothing is missing"
    else:
        cited += f", and a Full answer compares {needed}+ sources"
    if len(pages) >= needed:
        why = f"{len(pages)} pages are cited, and whether they are independent cannot be told from the host"
    elif enough is None:
        why = ("one is enough only for Gate 3's single factual claim with an official or primary "
               "source, and the evidence chain status does not state both (for example: single "
               "factual claim: 1 official source satisfied, nothing missing)")
    else:
        return Finding("GS010", f"{cited} (SKILL.md Gates 3 and 6)")
    return Finding("GS010", f"{cited}; {why}", "unknown")


def lint_report(text: str) -> list[Finding]:
    """Grade one search-report output against the Output Contract."""
    findings: list[Finding] = []
    body = strip_fenced(text)
    hdr_mode, hdr_deg = _header_line(body)

    mode = _field_value(body, "Execution mode") or hdr_mode or ""
    mode_name = next((m for m in MODES if m and m in mode), None)
    if not mode_name:
        findings.append(Finding("GS001", "no execution mode declared"))
    deg = _field_value(body, "Degradation level") or hdr_deg or ""
    deg_name = next((d for d in DEGRADATION if d in deg), None)
    if not deg_name:
        findings.append(Finding("GS002", "no degradation level declared"))

    reusable_block = _field_value(body, "Reusable queries") or _led_block(body, REUSABLE_LEAD) \
        or _led_block(body, HAND_OFF_LEAD)
    reusable = [q for q in _backticked(reusable_block) if _looks_like_query(q)]
    executed_lines, lead = [], ""
    for line in body.split("\n"):
        if line.strip() and not LIST_LINE.match(line):
            lead = line
        # an engine tag or a variant name may sit between the bullet and the query
        if EXECUTED_LEAD.match(lead) and re.search(
            r"^\s*[-*]\s*(?:\[[a-z-]+\]\s*)?(?:(?:Primary|Precision|Expansion)\s*[:：]\s*)?"
            r"(?:\[[a-z-]+\]\s*)?`",
            line,
            re.IGNORECASE,
        ):
            executed_lines.append(line)
    executed = [q for line in executed_lines for q in _run_queries(line)]
    has_query_list = any(EXECUTED_LEAD.match(line) for line in body.split("\n"))

    if mode_name:
        max_exec, min_reuse = MODE_BUDGET[mode_name]
        if not has_query_list:
            findings.append(
                Finding(
                    "GS003",
                    "no executed-query list found, so the budget cannot be checked",
                    "unknown",
                )
            )
        elif len(executed) > max_exec:
            findings.append(
                Finding(
                    "GS003",
                    f"{len(executed)} executed queries exceeds the {mode_name} budget "
                    f"of {max_exec}",
                )
            )
        if len(reusable) < min_reuse:
            findings.append(
                Finding(
                    "GS004",
                    f"{len(reusable)} reusable queries, {mode_name} requires "
                    f"{min_reuse}",
                )
            )

    numbers = _field_value(body, "Key numbers")
    if numbers:
        # no comma separator here: a single entry contains one ("(`High`, `Official`)")
        for entry in _split_items(numbers, "\n;·"):
            # "source: https://…/2026-12-09/…" cites a number, it is not one
            claim = re.sub(r"https?://\S+", " ", entry)
            if re.match(r"\s*(?:sources?|来源)\s*[:：]", claim, re.IGNORECASE):
                continue
            if not re.search(r"\d", claim):
                continue
            labels = _backticked(entry)
            if not any(l in CONFIDENCE for l in labels):
                findings.append(
                    Finding("GS005", f"key number has no confidence label: {entry.strip()}")
                )
            if not any(l in SOURCE_TIERS for l in labels):
                findings.append(
                    Finding("GS006", f"key number has no source-tier label: {entry.strip()}")
                )

    for sent in sentences(body):
        for m in COINED_LABEL.finditer(sent):
            if NEGATION.search(sent):
                continue
            findings.append(
                Finding("GS007", f"coined label `{m.group(0).strip('`')}` is not in the enum")
            )

    for line in body.split("\n"):
        if "BAD:" in line or "Anti-example" in line:
            continue
        if SNIPPET_AS_FACT.search(line):
            findings.append(
                Finding("GS008", "snippet presented as a verified fact", where=line.strip())
            )

    # A URL somewhere in the text is not a citation. Only hosts appearing in a
    # source-bearing position count: a line that names its sources, or the Key evidence
    # field. Otherwise any stray link in a query or footer satisfies a `Full` verdict.
    hosts = _hosts(body)
    source_hosts: set[str] = _hosts(_field_value(body, "Key evidence"))
    for line in body.split("\n"):
        if SOURCE_CONTEXT.search(line):
            source_hosts |= _hosts(line)
        # a link on the words it supports is a citation: "[released …](https://…)"
        source_hosts |= {h for url in MARKDOWN_LINK.findall(line) for h in _hosts(url)}
    if deg_name == "Full" and not source_hosts:
        findings.append(
            Finding(
                "GS009",
                "Full degradation claimed with no source-bearing citation "
                "(name the page under Key evidence or as an opened source; a bare URL "
                "elsewhere in the text is not a citation)",
            )
        )
    chain = _field_value(body, "Evidence chain")
    if len(hosts) < MIN_SOURCES.get(mode_name, 0):
        found = _source_count_finding(mode_name, deg_name, hosts, _pages(body), chain)
        if found:
            findings.append(found)

    # Threshold separates "no answer" from "an answer", not "a short answer" from "a long
    # one". For a factual Quick question, "The default is 2." is a complete answer, so a
    # limit tuned to reject terse-but-correct output would fire on the good case.
    MIN_ANSWER_WEIGHT = 4
    conclusion = _field_value(body, "Conclusion")
    if _prose_weight(conclusion) < MIN_ANSWER_WEIGHT:
        residue = _prose_residue(body)
        if _prose_weight(residue) < MIN_ANSWER_WEIGHT:
            findings.append(
                Finding(
                    "GS013",
                    "no conclusion found — the report carries metadata and queries but "
                    "does not answer the question",
                )
            )
    # Without any of the contract's own labels, a missing label does not show that the content is
    # missing: all 20 Standard answers of the 2026-12-23 run wrote "Evidence:", "Checked:" or prose.
    labelled = any(_field_value(body, label) for label in
                   ("Execution mode", "Evidence chain", "Key evidence", "Conclusion"))
    absent = "error" if labelled else "unknown"
    if mode_name in ("Standard", "Deep"):
        if not chain.strip():
            findings.append(
                Finding(
                    "GS014",
                    f"{mode_name} mode requires evidence chain status (which links are "
                    f"satisfied, which are missing)", absent,
                )
            )
        if not _field_value(body, "Key evidence").strip():
            findings.append(
                Finding(
                    "GS015",
                    f"{mode_name} mode requires key evidence (what each strongest source "
                    f"contributed)", absent,
                )
            )
    if mode_name == "Quick" and any(True for _ in table_rows(body)):
        findings.append(
            Finding(
                "GS018",
                "Quick mode output shape forbids tables: one leading `Quick · <level>` line, "
                "then the answer, key numbers and reusable queries as lines",
            )
        )
    if mode_name == "Deep" and not _field_value(body, "Source assessment").strip():
        findings.append(
            Finding(
                "GS016",
                "Deep mode requires source assessment (credibility, gaps, stale dates, "
                "disagreements, and why the confidence label is what it is)",
            )
        )

    def norm(q: str) -> str:
        return re.sub(r"\s+", " ", q).strip().lower()

    executed_keys = {query_key(q, line) for line in executed_lines for q in _run_queries(line)}
    for q in executed:
        hit = TYPED_LIMIT.search(strip_quoted(q))
        if hit:
            findings.append(
                Finding("GS019", f"`{hit.group(0)}` in an executed query is not a filter in "
                                 f"WebSearch; use allowed_domains / blocked_domains, or words", where=q)
            )
    unmarked = []
    # Bind the `not run` marker to the item that carries the query. Accepting the marker
    # anywhere in the block would let one marked query vouch for every unmarked one.
    for item in _split_items(reusable_block):
        for q in _backticked(item):
            if not _looks_like_query(q) or query_key(q) in executed_keys:
                continue
            if "not run" not in item.lower():
                unmarked.append(q)
    if unmarked and not has_query_list:
        findings.append(
            Finding("GS011", f"no executed-query list found, so whether {len(unmarked)} unmarked "
                             f"reusable queries were run cannot be checked", "unknown")
        )
    elif unmarked:
        findings += [
            Finding("GS011", f"reusable query was never executed and is not marked `not run`: {q}")
            for q in unmarked
        ]

    instances = _query_instances(body)
    declared: dict[str, set[str]] = {}
    for q, engine, _ in instances:
        if engine:
            declared.setdefault(norm(q), set()).add(engine)
    for key, tags in declared.items():
        if len(tags) > 1:
            findings.append(
                Finding(
                    "GS017",
                    f"the same query declares conflicting engines "
                    f"({', '.join(sorted(tags))}): {key}",
                )
            )

    seen: set[tuple[str, str]] = set()
    for q, engine, where in instances:
        for f in validate_query(q, engine):
            key = (f.rule, f.message)
            if key in seen:      # identical verdict on a repeated occurrence
                continue
            seen.add(key)
            findings.append(
                Finding("GS012", f"{f.rule} in report query: {f.message}", f.severity, where)
            )
    return findings


# ── Docs ────────────────────────────────────────────────────────────────────────


def _recommended_examples(body: str) -> list[str]:
    """Query examples the doc *recommends*: bullet lines opening with a backticked
    query. Table rows are excluded, so a do-not-use table naming a bad qualifier
    does not trip the rule that forbids recommending it."""
    out = []
    for line in body.split("\n"):
        m = re.match(r"^\s*[-*]\s+`([^`]+)`", line)
        if m:
            out.append(m.group(1))
    return out


def _lists_source_tiers(text: str) -> bool:
    """Whether one paragraph, one table row or the first column of a table lists the source tiers.
    Tiers in a later column are a mapping onto the list (the wartime table), not a second list."""
    for para in re.split(r"\n\s*\n", text):
        rows = list(table_rows(para))
        prose = "\n".join(l for l in para.split("\n") if not l.lstrip().startswith("|"))
        blocks = [prose, " ".join(row[0] for row in rows), *(" ".join(row) for row in rows)]
        if any(sum(t in block for t in SOURCE_TIERS) >= 4 for block in blocks):
            return True
    return False


def lint_docs(overrides: dict[str, str] | None = None) -> list[Finding]:
    """Check the skill's own documentation.

    `overrides` maps a file's basename to replacement text. The mutation tests use it to
    reintroduce a defect and confirm the matching rule actually fires -- a rule that never
    fires on a broken input is not a check.
    """
    overrides = overrides or {}
    findings: list[Finding] = []

    def read(name: str) -> str:
        if name in overrides:
            return overrides[name]
        path = SKILL_MD if name == "SKILL.md" else REFS_DIR / name
        return path.read_text(encoding="utf-8")

    skill = read("SKILL.md")
    prog = read("programmer-search-patterns.md")
    qpat = read("query-patterns.md")
    aiterm = read("ai-search-and-termination.md")
    worked = read("worked-examples.md")
    srceval = read("source-evaluation.md")

    # GD001 / GD002 -- GitHub qualifier discipline
    gh = section(prog, "GitHub Code Search")
    if not gh:
        findings.append(Finding("GD001", "GitHub Code Search section is missing"))
    else:
        # Each subsection declares its engine, so examples are checked against the engine
        # the surrounding prose promises — not against a guess.
        for heading, engine in (
            ("Code search qualifiers", "github-code"),
            ("Repository search qualifiers", "github-repo"),
        ):
            body = section(gh, heading)
            if not body.strip():
                findings.append(Finding("GD001", f"missing subsection: {heading}"))
                continue
            for q in _recommended_examples(body):
                for f in validate_query(q, engine):
                    if f.rule in ("GQ009", "GQ010", "GQ011", "GQ013"):
                        findings.append(
                            Finding(
                                "GD001",
                                f"{heading}: recommended example uses {f.message}",
                                where=q,
                            )
                        )
        forbidden = section(gh, "Qualifiers that do NOT work in code search")
        for bad in ("filename:", "stars:"):
            if bad not in forbidden:
                findings.append(
                    Finding(
                        "GD002",
                        f"the do-not-use table no longer names `{bad}`; GitHub gives no error "
                        f"for it, so readers need the warning",
                    )
                )

    # GD003 -- coined confidence labels in label position
    for name, text in (
        ("SKILL.md", skill), ("worked-examples.md", worked),
        ("source-evaluation.md", srceval), ("query-patterns.md", qpat),
    ):
        for sent in sentences(strip_fenced(text)):
            for m in COINED_LABEL.finditer(sent):
                if NEGATION.search(sent):
                    continue
                findings.append(
                    Finding("GD003", f"coined label `{m.group(0).strip('`')}`", where=name)
                )

    # GD004 -- Gate 3 Target Confidence column is enum-only
    gate3 = section(skill, "3) Evidence Requirements Gate")
    seen_header = False
    for cells in table_rows(gate3):
        if not seen_header:
            seen_header = any("Target Confidence" in c for c in cells)
            continue
        if len(cells) >= 3 and cells[2] and cells[2] not in CONFIDENCE:
            findings.append(
                Finding("GD004", f"Target Confidence `{cells[2]}` is not in the enum")
            )
    if not seen_header:
        findings.append(Finding("GD004", "Gate 3 has no Target Confidence column"))

    # GD005 -- worked-example key numbers use enum labels only
    checked = 0
    for cells in table_rows(worked):
        if not any(re.search(r"Key numbers", c) for c in cells):
            continue
        value = cells[-1]
        for entry in re.split(r"\s·\s", value):
            labels = _backticked(entry)
            if not labels:
                continue
            checked += 1
            conf = [l for l in labels if l in CONFIDENCE]
            tier = [l for l in labels if l in SOURCE_TIERS]
            if not conf:
                findings.append(
                    Finding("GD005", f"key number without enum confidence: {entry.strip()}")
                )
            if not tier:
                findings.append(
                    Finding("GD005", f"key number without enum source tier: {entry.strip()}")
                )
    if not checked:
        findings.append(
            Finding("GD005", "no worked-example key numbers found to check", "unknown")
        )

    # GD006 -- mode budgets agree across files
    budgets = {}
    for mode, pat in (
        ("Quick", r"Quick:\s*max (\d+) quer"),
        ("Standard", r"Standard:\s*max (\d+) quer"),
        ("Deep", r"Deep:\s*max (\d+) quer"),
    ):
        m = re.search(pat, skill)
        if m:
            budgets[mode] = int(m.group(1))
    for mode, expected in MODE_BUDGET.items():
        if budgets.get(mode) != expected[0]:
            findings.append(
                Finding(
                    "GD006",
                    f"SKILL.md {mode} budget is {budgets.get(mode)}, linter expects "
                    f"{expected[0]}",
                )
            )
    qtable = {}
    for cells in table_rows(section(qpat, "Core Pattern Set")):
        if len(cells) >= 3 and cells[0] in MODE_BUDGET:
            m = re.search(r"(\d+)", cells[2])
            if m:
                qtable[cells[0]] = int(m.group(1))
    for mode, n in qtable.items():
        if n != MODE_BUDGET[mode][0]:
            findings.append(
                Finding("GD006", f"query-patterns.md {mode} executed cap is {n}, "
                                 f"SKILL.md says {MODE_BUDGET[mode][0]}")
            )
    m = re.search(r"Maximum:\s*(\d+) queries", aiterm)
    if not m:
        findings.append(Finding("GD006", "ai-search-and-termination.md states no maximum"))
    elif int(m.group(1)) != MODE_BUDGET["Deep"][0]:
        findings.append(
            Finding(
                "GD006",
                f"ai-search-and-termination.md maximum {m.group(1)} != Deep budget "
                f"{MODE_BUDGET['Deep'][0]}",
            )
        )

    all_docs = [(p.name, read(p.name)) for p in [SKILL_MD, *sorted(REFS_DIR.glob("*.md"))]]

    # GD007 -- the source-tier enum lives in SKILL.md only: Quick needs it and loads no reference
    enumerators = [name for name, text in all_docs if _lists_source_tiers(text)]
    if enumerators != ["SKILL.md"]:
        findings.append(
            Finding("GD007", f"source-tier enum is enumerated in {enumerators or 'no file'}; "
                             f"it must live in SKILL.md only")
        )

    # GD008 -- every `site:` target is on the verified list. Fenced blocks are included on
    # purpose: the exclusion templates people copy live inside them.
    for name, text in all_docs:
        for sent in sentences(text):
            for m in SITE_VALUE.finditer(sent):
                value = m.group(1).rstrip(".;:").lower()
                if "<" in value or value.endswith(".tld") or value in PLACEHOLDER_SITES:
                    continue
                if value in VERIFIED_SITES:
                    continue
                if value in KNOWN_BAD_SITES and NEGATION.search(sent):
                    continue
                reason = KNOWN_BAD_SITES.get(value, "not on the verified list")
                findings.append(
                    Finding("GD008", f"`site:{value}` — {reason}; verify it and add it to "
                                     f"VERIFIED_SITES with the evidence", where=name)
                )

    # GD009 -- degradation levels are defined in SKILL.md only. A second definition is how
    # ai-search-and-termination.md came to define Full as "one strong source answers it",
    # the exact test SKILL.md's decision tree was written to reject.
    level = "|".join(DEGRADATION)
    for name, text in all_docs:
        if name == "SKILL.md":
            continue
        heading = re.search(rf"^#{{1,6}}\s*\**(?:{level})(?:\s+Mode)?\**\s*$", text, re.M)
        row = next(
            (c for c in table_rows(text)
             if c and re.fullmatch(rf"\**(?:{level})\**", c[0]) and len(c) > 1),
            None,
        )
        if heading or row:
            findings.append(
                Finding("GD009", "defines a degradation level; point at SKILL.md § Honest "
                                 "Degradation instead of restating it", where=name)
            )

    # GD010 -- every recommended Google example is a Google query that does what it says.
    # Sections written for another engine are removed first, so their syntax is not judged
    # by Google's rules.
    blocking = {"GQ001", "GQ002", "GQ003", "GQ004", "GQ005", "GQ007", "GQ008", "GQ014"}
    for name, text in all_docs:
        for other_engine in ("GitHub Code Search", "In Stack Overflow's Search Box"):
            body = section(text, other_engine)
            if body:
                text = text.replace(body, "\n")
        for q in _recommended_examples(text):
            for f in validate_query(q, "google"):
                if f.rule not in blocking:
                    continue
                if f.rule == "GQ008" and re.search(r"YYYY|<", f.message):
                    continue      # a date placeholder, not a malformed date
                findings.append(
                    Finding("GD010", f"recommended example: {f.rule} {f.message}",
                            where=f"{name}: {q}")
                )

    # GD011 -- no instruction makes a date operator mandatory or treats it as proof of
    # recency. In Google they filter on last-updated time, and in `WebSearch` they are no filter;
    # until 2026-12-15 three tactics still said "always add `after:`" or called leaving it
    # out a mistake, two lines away from the anti-example that says a date bound is not the fix.
    for name, text in all_docs:
        for sent in sentences(strip_fenced(text)):
            hit = DATE_OP_MANDATORY.search(sent)
            if not hit:
                proof = DATE_OP_AS_PROOF.search(sent)
                hit = proof if proof and not NEGATION.search(sent) else None
            if hit:
                findings.append(
                    Finding("GD011", f"date operator presented as required or as proof of "
                                     f"recency: {hit.group(0)!r}", where=name)
                )

    # GD012 -- a literal date inside a date operator goes stale in a reference. Two places
    # keep theirs on purpose: worked-examples.md is a dated sample output, and the
    # Execution Environment table records the probes that were actually run.
    for name, text in all_docs:
        if name == "worked-examples.md":
            continue
        if name == "SKILL.md":
            probes = section(text, "Execution Environment — `WebSearch` Is Not Google")
            if probes:
                text = text.replace(probes, "\n")
        for m in LITERAL_DATE_OP.finditer(text):
            findings.append(
                Finding("GD012", f"`{m.group(0)}` will go stale; write `YYYY-MM-DD`",
                        where=name)
            )

    # GD013 -- the skill told the agent to start news searches at Reuters and AP, which the
    # search tool refuses. Such a pattern is still useful to the user, so it may stay if the
    # line, or the opening of its section, says who runs it.
    unreachable = set(unreachable_hosts(skill))
    if not unreachable:
        findings.append(Finding("GD013", "SKILL.md has no **Unreachable hosts:** line"))
    for name, text in all_docs:
        if name == "SKILL.md":
            continue
        for part in re.split(r"(?m)^(?=## )", text):
            # only the prose before the first list: a note on one pattern must not cover another
            opening = re.split(r"(?m)^(?:### |[-*|] |\|)", part)[0]
            for line in part.split("\n"):
                named = {m.group(1).split("/")[0].lower() for m in SITE_VALUE.finditer(line)
                         if not m.group(0).startswith("-")} & unreachable
                if named and not FOR_THE_USER.search(line) and not FOR_THE_USER.search(opening):
                    findings.append(
                        Finding("GD013", f"{', '.join(sorted(named))} cannot be reached by the "
                                         f"search tool; say the user runs this", where=f"{name}: {line.strip()}")
                    )
    return findings


# ── Self-test ───────────────────────────────────────────────────────────────────

ALL_RULES = (
    [f"GQ{n:03d}" for n in range(1, 15)]
    + [f"GS{n:03d}" for n in range(1, 20)]
    + [f"GD{n:03d}" for n in range(1, 14)]
)


def self_test() -> int:
    """Every rule must fire on a crafted violation and stay silent on a clean input."""
    cases: list[tuple[str, str, list[Finding]]] = []

    def q(rule, query, engine=None):
        cases.append((rule, query, validate_query(query, engine)))

    q("GQ001", 'site:go.dev "unterminated')
    q("GQ002", "(Redis OR Memcached site:redis.io")
    q("GQ003", "site: go.dev context")
    q("GQ004", "redis or memcached caching")
    q("GQ005", "link:github.com")
    q("GQ006", "related:github.com")
    q("GQ007", "wallpaper imagesize:3840x2160")
    q("GQ008", "Go 1.24 after:2025-13-99")
    q("GQ009", "foo:bar site:go.dev")
    q("GQ010", 'filename:go.mod "go-redis"', "github-code")
    q("GQ011", "symbol:WithContext stars:>500", "github-repo")
    q("GQ012", 'language:go "sync.Pool"')          # valid for both engines, undeclared
    q("GQ012", "language:go errgroup stars:>100")  # guessed engine, intent unknowable
    q("GQ013", 'path:go.mod stars:>100')           # no engine accepts both
    q("GQ014", "[go] context cancellation site:stackoverflow.com", "google")

    reports = {
        "GS001": "Degradation level: Full\nAnswer.\nReusable queries: `a b c`, `d e f`",
        "GS002": "Execution mode: Quick\nAnswer.\nReusable queries: `a b c`, `d e f`",
        "GS003": (
            "Quick · Full\nRound 1\n- `one two three`\n- `four five six`\n"
            "- `seven eight nine`\nReusable queries: `one two three`, `four five six`, "
            "`seven eight nine`"
        ),
        "GS004": "Quick · Full\nRound 1\n- `one two three`\nReusable queries: `one two three`",
        "GS005": (
            "Quick · Full\nRound 1\n- `one two three`\n- `four five six`\n"
            "Key numbers: default = 2 (`Official`)\n"
            "Reusable queries: `one two three`, `four five six`"
        ),
        "GS006": (
            "Quick · Full\nRound 1\n- `one two three`\n- `four five six`\n"
            "Key numbers: default = 2 (`High`)\n"
            "Reusable queries: `one two three`, `four five six`"
        ),
        "GS007": (
            "Quick · Full\nRound 1\n- `one two three`\n- `four five six`\n"
            "Confidence is `Medium-High` overall.\n"
            "Reusable queries: `one two three`, `four five six`"
        ),
        "GS008": (
            "Quick · Full\nRound 1\n- `one two three`\n- `four five six`\n"
            "According to search results the answer is X.\n"
            "Reusable queries: `one two three`, `four five six`"
        ),
        "GS009": (
            "Quick · Full\nRound 1\n- `one two three`\n- `four five six`\n"
            "Answer with no source.\nReusable queries: `one two three`, `four five six`"
        ),
        "GS010": (
            "Standard · Full\nRound 1\n- `one two three`\n- `four five six`\n"
            "Evidence chain status: best practice: official basis satisfied, practitioner report missing\n"
            "Source: https://go.dev/ref/spec\n"
            "Reusable queries: `one two three`, `four five six`, `seven eight nine` not run"
        ),
        "GS011": (
            "Quick · Full\nRound 1\n- `one two three`\nSource: https://go.dev/x\n"
            "Reusable queries: `one two three`, `never executed query`"
        ),
        "GS012": (
            "Quick · Full\nRound 1\n- `link:go.dev broken operator`\n- `four five six`\n"
            "Source: https://go.dev/x\n"
            "Reusable queries: `link:go.dev broken operator`, `four five six`"
        ),
        "GS013": (
            "Quick · Full\nRound 1\n- `one two three`\n- `four five six`\n"
            "Source: https://go.dev/x\n"
            "Reusable queries: `one two three`, `four five six`"
        ),
        "GS014": (
            "Standard · Partial\nThe pool size has no documented default beyond the "
            "knob semantics, so it must be measured under load.\n"
            "Round 1\n- `one two three`\n- `four five six`\n"
            "Key evidence: https://go.dev/x and https://dev.mysql.com/y\n"
            "Reusable queries: `one two three`, `four five six`, `seven eight nine` not run"
        ),
        "GS015": (
            "Standard · Partial\nThe pool size has no documented default beyond the "
            "knob semantics, so it must be measured under load.\n"
            "Round 1\n- `one two three`\n- `four five six`\n"
            "Evidence chain status: official basis satisfied, practitioner report missing\n"
            "Sources: https://go.dev/x and https://dev.mysql.com/y\n"
            "Reusable queries: `one two three`, `four five six`, `seven eight nine` not run"
        ),
        "GS017": (
            "Quick · Full\nerrgroup appears across most production Go services today.\n"
            "Round 1\n- [github-repo] `language:go errgroup stars:>=1000`\n"
            "- `errgroup site:go.dev`\nSource: https://pkg.go.dev/x\n"
            "Reusable queries: [github-code] `language:go errgroup stars:>=1000`, "
            "`errgroup site:go.dev`"
        ),
        "GS018": (
            "Quick · Full\nThe default is 2 idle connections.\n"
            "Round 1\n- `one two three`\n- `four five six`\n"
            "| Field | Value |\n|---|---|\n| Degradation | Full |\n"
            "Source: https://go.dev/x\n"
            "Reusable queries: `one two three`, `four five six`"
        ),
        "GS019": (
            "Quick · Full\nThe default is 2 idle connections.\n"
            "Round 1\n- `SetMaxIdleConns default site:pkg.go.dev`\n"
            "Source: https://pkg.go.dev/database/sql\n"
            "Reusable queries: `SetMaxIdleConns default site:pkg.go.dev`, `a b c` not run"
        ),
        "GS016": (
            "Deep · Partial\nThe three frameworks differ mostly under keep-alive load, "
            "and no benchmark published this year discloses its hardware.\n"
            "Round 1\n- `one two three`\n- `four five six`\n"
            "Evidence chain status: two benchmarks found, methodology undisclosed\n"
            "Key evidence: https://go.dev/x and https://dev.mysql.com/y\n"
            "Reusable queries: `one two three`, `four five six`, `seven eight nine` not run, "
            "`ten eleven twelve` not run, `thirteen fourteen fifteen` not run"
        ),
    }
    for rule, text in reports.items():
        cases.append((rule, f"report:{rule}", lint_report(text)))

    clean = (
        "Quick · Full\n"
        "Yes — pooled objects are collected by GC, and since Go 1.13 a victim cache keeps "
        "them for one extra cycle before that happens.\n"
        "Round 1\n"
        "- Precision: `sync.Pool GC behavior` (allowed_domains: go.dev)\n"
        "- Primary: `Go sync.Pool garbage collection`\n"
        "Key numbers: victim cache survives 1 GC cycle (`High`, `Official`)\n"
        "Source: https://go.dev/src/sync/pool.go\n"
        "Reusable queries: `sync.Pool GC behavior site:go.dev`, "
        "`Go sync.Pool garbage collection`\n"
    )
    clean_findings = [f for f in lint_report(clean) if f.severity == "error"]

    failed = []
    for rule, subject, findings in cases:
        if not any(f.rule == rule for f in findings):
            failed.append(f"{rule} did not fire on {subject!r} -> {findings}")
    if clean_findings:
        failed.append(f"clean report produced errors: {clean_findings}")

    doc_findings = lint_docs()
    covered = {r for r, _, fs in cases for f in fs if f.rule == r}
    # GD rules are exercised by the doc mutations in tests/test_lint_mutations.py, which
    # feed lint_docs() overrides; the self-test only runs them against the live docs.
    doc_rules = {f"GD{n:03d}" for n in range(1, 14)}
    uncovered = sorted(set(ALL_RULES) - covered - doc_rules)
    if uncovered:
        failed.append(f"rules never exercised by self-test: {uncovered}")

    print(f"self-test: {len(cases)} crafted violations, {len(ALL_RULES)} rules")
    print(f"live docs: {len(doc_findings)} finding(s)")
    for f in doc_findings:
        print(f"  {f!r}")
    for msg in failed:
        print(f"FAIL {msg}")
    return 1 if failed or [f for f in doc_findings if f.severity == "error"] else 0


def main(argv: list[str]) -> int:
    if "--self-test" in argv:
        return self_test()
    targets = [a for a in argv if not a.startswith("-")]
    if not targets:
        findings = lint_docs()
        label = "skill docs"
    else:
        findings = []
        for t in targets:
            findings += [
                Finding(f.rule, f.message, f.severity, f.where or t)
                for f in lint_report(Path(t).read_text(encoding="utf-8"))
            ]
        label = ", ".join(targets)
    errors = [f for f in findings if f.severity == "error"]
    if not findings:
        print(f"{label}: clean")
        return 0
    for f in findings:
        print(repr(f))
    print(f"{label}: {len(errors)} error(s), {len(findings) - len(errors)} other")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
