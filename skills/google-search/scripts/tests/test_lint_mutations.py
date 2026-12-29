"""Mutation tests for lint_search_report.py.

A linter that never fires is indistinguishable from no linter. Every rule here is proved
twice: it stays silent on the skill's real (correct) content, and it fires on a mutation
that reintroduces the specific defect it exists to catch.

Coverage is declared as data (ALL_RULES) and the uncovered set is *derived*, so adding a
rule without a mutation fails this file instead of silently reading as covered.
"""

import importlib.util
import pathlib
import re
import sys

import pytest


def _load_linter():
    path = pathlib.Path(__file__).resolve().parents[1] / "lint_search_report.py"
    spec = importlib.util.spec_from_file_location("gs_lint", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod      # register first: by-path exec + __future__
    spec.loader.exec_module(mod)      # annotations otherwise breaks
    return mod


L = _load_linter()

SKILL_DIR = pathlib.Path(__file__).resolve().parents[2]
SKILL_MD = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
REFS = SKILL_DIR / "references"
PROG = (REFS / "programmer-search-patterns.md").read_text(encoding="utf-8")
QPAT = (REFS / "query-patterns.md").read_text(encoding="utf-8")
WORKED = (REFS / "worked-examples.md").read_text(encoding="utf-8")
AITERM = (REFS / "ai-search-and-termination.md").read_text(encoding="utf-8")
SRCEVAL = (REFS / "source-evaluation.md").read_text(encoding="utf-8")

EXERCISED: set[str] = set()


def fires(rule, findings):
    """Record the rule as exercised and assert it fired."""
    EXERCISED.add(rule)
    hit = [f for f in findings if f.rule == rule]
    assert hit, f"{rule} did not fire; got {findings}"
    return hit


def replace_all(text, old, new):
    """Replace every occurrence and assert at least one happened.

    A mutation that silently matched nothing produces a SURVIVED verdict that looks like
    a linter gap but is really a broken mutation.
    """
    assert old in text, f"mutation anchor not found: {old!r}"
    return text.replace(old, new)


# ── The live skill must be clean ────────────────────────────────────────────────


class TestLiveSkillClean:
    def test_docs_have_no_errors(self):
        errors = [f for f in L.lint_docs() if f.severity == "error"]
        assert not errors, f"skill docs are not clean: {errors}"

    def test_self_test_passes(self):
        assert L.self_test() == 0

    def test_every_declared_rule_has_an_id_format(self):
        for rule in L.ALL_RULES:
            assert re.fullmatch(r"G[QSD]\d{3}", rule), rule


# ── Worked examples must pass the grader they teach ─────────────────────────────


class TestWorkedExamplesSatisfyContract:
    """The skill's own examples are the model answer. If they cannot pass the output
    contract, the contract is being taught wrong."""

    @pytest.mark.parametrize("heading", [
        "Example 1: Single-round factual search (Quick mode)",
        "Example 2: Multi-round search where the official chain stays incomplete "
        "(Standard mode)",
    ])
    def test_example_passes_report_lint(self, heading):
        body = L.section(WORKED, heading)
        assert body.strip(), f"worked example section not found: {heading}"
        errors = [f for f in L.lint_report(body) if f.severity == "error"]
        assert not errors, f"worked example violates the output contract: {errors}"

    def test_example_2_declares_partial(self):
        body = L.section(
            WORKED,
            "Example 2: Multi-round search where the official chain stays incomplete "
            "(Standard mode)",
        )
        assert "Partial" in L._field_value(body, "Degradation level"), (
            "Example 2 must model honest degradation: no official sizing number was found, "
            "so the chain is incomplete"
        )

    def test_a_failed_search_is_not_taught_as_proof_of_absence(self):
        """Example 2 said that official sizing guidance "does not exist" after four queries."""
        body = WORKED.split("\n## Example 2", 1)[1].split("\n## ", 1)[0]
        assert "not found" in L._field_value(body, "Evidence chain status")
        assert not re.search(r"\bdoes not exist\b|\bno [\w ]+\bexists\b", body)

    def test_example_2_stops_because_a_stopping_rule_applies(self):
        """It stopped after 4 of 5 queries with the chain incomplete, which no rule in Gate 7 or in
        "When to Stop and Report" allows, and it did not say why it stopped."""
        body = WORKED.split("\n## Example 2", 1)[1].split("\n## ", 1)[0]
        rounds = re.findall(r"\*\*Round \d\*\* \((\d+) quer[^\n]*\n((?:- `[^\n]*\n)+)", body)
        run = [len(queries.splitlines()) for _, queries in rounds]
        assert run == [int(stated) for stated, _ in rounds] == [3, 2], rounds
        assert sum(run) == L.MODE_BUDGET["Standard"][0]
        assert "incomplete" in L._field_value(body, "Evidence chain status")
        stop = body.split("**Stop here**", 1)[1].split("\n\n")[0]
        assert "5 of 5 queries" in stop and "Gate 7" in stop, stop

    def test_example_2_labels_the_formula_as_practitioner(self):
        body = L.section(
            WORKED,
            "Example 2: Multi-round search where the official chain stays incomplete "
            "(Standard mode)",
        )
        numbers = L._field_value(body, "Key numbers")
        assert "Practitioner report" in numbers and "`Low`" in numbers, (
            "the community sizing factor must be labeled Practitioner report / Low, "
            "not Official or Mixed"
        )


class TestAntiExamplesAreTheRightWayRound:
    """The check counted the words BAD and GOOD, so swapping the two lines of a pair passed."""

    def test_only_the_bad_line_breaks_the_rule(self):
        pairs = re.findall(r"BAD: (.+)\n\s*GOOD: (.+)", L.section(SKILL_MD, "Anti-Examples — DO NOT Do These"))
        assert len(pairs) >= 3, pairs
        breaks = [(bool(L.SNIPPET_AS_FACT.search(line)), bool(L.TYPED_LIMIT.search(line)))
                  for pair in pairs for line in pair]
        bad, good = breaks[::2], breaks[1::2]
        assert (True, False) in bad and (False, True) in bad, pairs
        assert set(good) == {(False, False)}, pairs


# ── GD001 / GD002: GitHub qualifier discipline ─────────────────────────────────


class TestGitHubQualifierRules:
    def test_gd001_fires_when_bad_qualifier_is_recommended(self):
        mutated = replace_all(
            PROG,
            "- `path:go.mod \"go-redis\"` — projects depending on go-redis",
            "- `filename:go.mod \"go-redis\"` — projects depending on go-redis",
        )
        fires("GD001", L.lint_docs({"programmer-search-patterns.md": mutated}))

    def test_gd001_fires_on_stars_in_code_search_examples(self):
        mutated = replace_all(
            PROG,
            '- `language:go "sync.Pool"` — Go files containing the string',
            '- `language:go "sync.Pool" stars:>100` — popular Go files',
        )
        fires("GD001", L.lint_docs({"programmer-search-patterns.md": mutated}))

    def test_gd002_fires_when_the_warning_table_is_deleted(self):
        """GitHub gives no error for a wrong qualifier, so the table has to stay. GD001 does not
        depend on it: it checks the examples against the qualifier sets in the linter."""
        section = L.section(PROG, "Qualifiers that do NOT work in code search")
        assert section.strip(), "warning section missing"
        mutated = replace_all(PROG, section, "\nRemoved.\n")
        fires("GD002", L.lint_docs({"programmer-search-patterns.md": mutated}))
        mutated = replace_all(mutated, '- `path:go.mod "go-redis"`', '- `filename:go.mod "go-redis"`')
        fires("GD001", L.lint_docs({"programmer-search-patterns.md": mutated}))

    def test_recommended_examples_are_actually_extracted(self):
        """Negative control: if the extractor returned nothing, GD001 could never fire."""
        gh = L.section(PROG, "GitHub Code Search")
        code = L.section(gh, "Code search qualifiers")
        examples = L._recommended_examples(code)
        assert len(examples) >= 5, f"extractor found only {examples}"
        assert any("path:" in e for e in examples)

    def test_repo_search_examples_are_valid_for_that_engine(self):
        repo = L.section(L.section(PROG, "GitHub Code Search"),
                         "Repository search qualifiers")
        assert repo.strip(), "repository search subsection missing"
        for q in L._recommended_examples(repo):
            bad = [f for f in L.validate_query(q, "github-repo") if f.severity == "error"]
            assert not bad, f"{q!r} -> {bad}"

    def test_gd001_covers_the_repository_subsection_too(self):
        """The shipped linter must check every engine subsection, not just the first."""
        mutated = replace_all(
            PROG,
            "- `topic:kubernetes stars:100..1000` — by topic within a star band",
            "- `topic:kubernetes symbol:Reconcile` — by topic and symbol",
        )
        hit = fires("GD001", L.lint_docs({"programmer-search-patterns.md": mutated}))
        assert any("Repository search" in f.message for f in hit), hit

    def test_gd001_catches_an_example_no_engine_accepts(self):
        mutated = replace_all(
            PROG,
            '- `language:go "sync.Pool"` — Go files containing the string',
            '- `language:go "sync.Pool" stars:>50 path:pool.go` — popular pools',
        )
        fires("GD001", L.lint_docs({"programmer-search-patterns.md": mutated}))

    def test_engine_tag_convention_is_documented(self):
        """A report cannot be expected to tag its GitHub queries unless the skill says so."""
        gh = L.section(PROG, "GitHub Code Search")
        assert "[github-code]" in gh and "[github-repo]" in gh, (
            "the engine-tag convention must be documented where GitHub queries are taught"
        )
        row = next((l for l in SKILL_MD.split("\n") if "**Reusable queries**" in l), "")
        assert "[github-code]" in row, "Output Contract must require the tag"


# ── GD003 / GD004 / GD005: label enums ─────────────────────────────────────────


class TestLabelEnumRules:
    def test_gd003_fires_on_coined_label_in_prose(self):
        mutated = replace_all(
            WORKED, "(`High`, `Official`)", "(`Medium-High`, `Official`)"
        )
        fires("GD003", L.lint_docs({"worked-examples.md": mutated}))

    def test_gd003_allows_the_sentence_that_forbids_the_label(self):
        """The rule must permit its own correction. SKILL.md and source-evaluation.md
        both name `Medium-High` in order to ban it."""
        assert "Medium-High" in SKILL_MD and "Medium-High" in SRCEVAL
        assert not [f for f in L.lint_docs() if f.rule == "GD003"]

    def test_gd003_survives_a_hard_wrap_between_negation_and_token(self):
        """A soft line break must not strand the negation on the previous line."""
        text = "Never invent an intermediate\nlabel such as `Medium-High` here."
        assert not [
            f for f in L.lint_report(text) if f.rule == "GS007"
        ], "negation on the wrapped line above was not seen"

    def test_gd004_fires_on_out_of_enum_target_confidence(self):
        mutated = replace_all(
            SKILL_MD,
            "| Best practice or recommendation | 1 official basis + 1 practitioner report | Medium |",
            "| Best practice or recommendation | 1 official basis + 1 practitioner report | Medium-High |",
        )
        found = L.lint_docs({"SKILL.md": mutated})
        fires("GD004", found)

    def test_gd005_fires_when_a_key_number_loses_its_tier(self):
        mutated = replace_all(
            WORKED,
            "`MaxIdleConns` default = 2 (`High`, `Official`)",
            "`MaxIdleConns` default = 2 (`High`)",
        )
        fires("GD005", L.lint_docs({"worked-examples.md": mutated}))

    @pytest.mark.parametrize("dup", [
        "Tiers: " + ", ".join(f"`{t}`" for t in L.SOURCE_TIERS) + ".",
        "| Tiers | " + ", ".join(f"`{t}`" for t in L.SOURCE_TIERS) + " |",
        "| Tier | Meaning |\n|---|---|\n" + "\n".join(f"| `{t}` | x |" for t in L.SOURCE_TIERS),
    ], ids=["paragraph", "table-row", "table-column"])
    def test_gd007_fires_when_the_enum_is_duplicated(self, dup):
        fires("GD007", L.lint_docs({"source-evaluation.md": f"{SRCEVAL}\n\n{dup}\n"}))

    def test_gd007_fires_when_skill_md_loses_the_list(self):
        mutated = replace_all(SKILL_MD, "`Reputable third-party`, `Practitioner report`, `OSINT`, ", "")
        fires("GD007", L.lint_docs({"SKILL.md": mutated}))
        # still one list, but in a reference, which a Quick run never opens
        moved = f"{SRCEVAL}\n\nTiers: " + ", ".join(f"`{t}`" for t in L.SOURCE_TIERS) + ".\n"
        fires("GD007", L.lint_docs({"SKILL.md": mutated, "source-evaluation.md": moved}))

    def test_skill_md_alone_holds_both_closed_lists(self):
        """Quick must label its key numbers and loads no reference, so the values it may use
        cannot be listed in one. The source tiers used to be in source-evaluation.md only."""
        gate3 = L.section(SKILL_MD, "3) Evidence Requirements Gate")
        values = re.search(r"exactly three values — ([^.]+)\.", gate3).group(1)
        assert tuple(L._backticked(values)) == L.CONFIDENCE
        row = next(l for l in SKILL_MD.split("\n") if "**Key numbers**" in l)
        assert "exactly one of" in row, row
        tiers = row.split("exactly one of", 1)[1].split(". ", 1)[0]
        assert tuple(L._backticked(tiers)) == L.SOURCE_TIERS


# ── GD006: cross-file budget agreement ─────────────────────────────────────────


class TestBudgetAgreement:
    def test_gd006_fires_when_skill_and_query_patterns_disagree(self):
        mutated = replace_all(QPAT, "| Quick | ≥2 (run Precision first, Primary second) | ≤2 |",
                              "| Quick | ≥2 (run Precision first, Primary second) | ≤3 |")
        fires("GD006", L.lint_docs({"query-patterns.md": mutated}))

    def test_gd006_fires_when_termination_max_drifts(self):
        mutated = replace_all(AITERM, "Maximum: 8 queries", "Maximum: 10 queries")
        fires("GD006", L.lint_docs({"ai-search-and-termination.md": mutated}))

    def test_gd006_fires_when_skill_budget_changes_alone(self):
        mutated = replace_all(SKILL_MD, "- Quick: max 2 queries", "- Quick: max 4 queries")
        fires("GD006", L.lint_docs({"SKILL.md": mutated}))


# ── Query syntax rules ─────────────────────────────────────────────────────────

QUERY_CASES = [
    ("GQ001", 'site:go.dev "unterminated', None),
    ("GQ002", "(Redis OR Memcached site:redis.io", None),
    ("GQ003", "site: go.dev context", None),
    ("GQ004", "redis or memcached caching", None),
    ("GQ005", "link:github.com", None),
    ("GQ005", "+golang concurrency", None),
    ("GQ006", "related:github.com", None),
    ("GQ007", "wallpaper imagesize:3840x2160", None),
    ("GQ008", "Go 1.24 after:2025-13-01", None),
    ("GQ008", "Go after:not-a-date", None),
    ("GQ009", "foo:bar site:go.dev", None),
    ("GQ010", 'filename:go.mod "go-redis"', "github-code"),
    ("GQ010", 'language:go "errgroup" stars:>100', "github-code"),
    ("GQ010", 'extension:go "errgroup"', "github-code"),
    ("GQ011", "symbol:WithContext stars:>500", "github-repo"),
    ("GQ011", "path:go.mod topic:kubernetes", "github-repo"),
    ("GQ012", 'language:go "sync.Pool"', None),
    ("GQ012", "language:go errgroup stars:>100", None),
    ("GQ013", "path:go.mod stars:>100", None),
    ("GQ008", "Go after:2026-02-31", None),
    ("GQ008", "Go after:2026-02-29", None),
    ("GQ008", "Go before:2025-04-31", None),
    ("GQ008", "Go after:0000", None),
    ("GQ014", "[go] context cancellation site:stackoverflow.com", "google"),
]


class TestQuerySyntax:
    @pytest.mark.parametrize("rule,query,engine", QUERY_CASES)
    def test_invalid_query_is_caught(self, rule, query, engine):
        fires(rule, L.validate_query(query, engine))

    @pytest.mark.parametrize("query,engine", [
        ('"fatal error: concurrent map writes" site:stackoverflow.com', "google"),
        ("Go 1.24 new features after:2025-01-01", "google"),
        ("(Gin OR Echo OR Fiber) benchmark Go after:2025-01-01", "google"),
        ("Go最佳实践 filetype:pdf", "google"),
        ('language:go symbol:WithContext', "github-code"),
        ('path:/(^|\\/)go\\.mod$/ "go-redis"', "github-code"),
        ("language:go stars:>=500 errgroup", "github-repo"),
        ("topic:kubernetes stars:100..1000", "github-repo"),
    ])
    def test_valid_query_is_clean(self, query, engine):
        bad = [f for f in L.validate_query(query, engine) if f.severity == "error"]
        assert not bad, f"{query!r} -> {bad}"

    def test_operator_inside_a_quoted_phrase_is_not_parsed(self):
        """`stars:` inside a phrase is search text, not a qualifier."""
        assert not L.validate_query('"stars: are pretty" language:go', "github-code")
        assert not L.validate_query('"link: broken" site:go.dev', "google")

    def test_engine_detection(self):
        assert L.detect_engine("site:go.dev context") == "google"
        assert L.detect_engine("plain words only") == "google"
        assert L.detect_engine("language:go symbol:Foo") == "github-code"
        assert L.detect_engine("language:go stars:>=500") == "github-repo"
        assert L.detect_engine('language:go "sync.Pool"') == "github-ambiguous"
        assert L.detect_engine("path:go.mod stars:>100") == "github-conflict"

    def test_valid_leap_day_is_accepted(self):
        assert not L.validate_query("Go after:2024-02-29")
        assert not L.validate_query("Go after:2026")
        assert not L.validate_query("Go after:2026/01/31")

    def test_bare_year_goes_through_the_same_construction(self):
        """`after:0000` and `after:0000-01-01` are the same value written two ways and must
        get the same verdict; the bare-year branch used to skip validation entirely."""
        assert [f.rule for f in L.validate_query("Go after:0000")] == ["GQ008"]
        assert [f.rule for f in L.validate_query("Go after:0000-01-01")] == ["GQ008"]

    def test_declaring_the_engine_decides_the_verdict(self):
        """The one case that cannot be settled from the string alone.

        `language:go errgroup stars:>100` is a valid repository search and is also exactly
        what someone writes when they wanted code from popular projects. Guessing either way
        hides one of the two readings, so an undeclared query is reported `unknown` and a
        declared one is judged against the engine named.
        """
        q = "language:go errgroup stars:>100"
        undeclared = L.validate_query(q)
        assert [f.rule for f in undeclared] == ["GQ012"]
        assert undeclared[0].severity == "unknown", "a guess must not read as a pass"

        as_code = L.validate_query(q, "github-code")
        assert any(f.rule == "GQ010" and f.severity == "error" for f in as_code), as_code

        assert not L.validate_query(q, "github-repo"), "valid as repository search"

    ENGINE_REPORT = (
        "Quick · Full\n"
        "errgroup shows up across most production Go services today.\n"
        "Round 1\n"
        "- {exec_tag}`language:go errgroup stars:>=1000`\n"
        "- `errgroup` (allowed_domains: go.dev)\n"
        "Source: https://pkg.go.dev/golang.org/x/sync/errgroup\n"
        "Reusable queries: {reuse_tag}`language:go errgroup stars:>=1000`, "
        "`errgroup site:go.dev`\n"
    )

    def test_engine_tag_is_bound_to_the_occurrence_not_the_query_text(self):
        """A declaration must not vouch for the same query somewhere else.

        Keyed on query text, tagging the executed line silenced the untagged copy under
        Reusable queries — and a second occurrence overwrote the first, so which of two
        conflicting tags won depended on document order.
        """
        both = self.ENGINE_REPORT.format(
            exec_tag="[github-repo] ", reuse_tag="[github-repo] "
        )
        assert not L.lint_report(both), L.lint_report(both)

        borrowed = self.ENGINE_REPORT.format(exec_tag="[github-repo] ", reuse_tag="")
        hit = [f for f in L.lint_report(borrowed) if f.rule == "GS012"]
        assert hit, "the untagged occurrence borrowed the other line's declaration"
        assert hit[0].severity == "unknown"
        assert "line 7" in hit[0].where, hit[0].where

    def test_gs017_conflicting_declarations_of_one_query(self):
        conflicting = self.ENGINE_REPORT.format(
            exec_tag="[github-repo] ", reuse_tag="[github-code] "
        )
        fires("GS017", L.lint_report(conflicting))

    def test_tag_binds_to_its_own_item_not_the_whole_line(self):
        """One tagged query in a comma list must not cover its untagged neighbour."""
        report = (
            "Quick · Full\n"
            "errgroup shows up across most production Go services today.\n"
            "Round 1\n- [github-repo] `language:go errgroup stars:>=1000`\n"
            "- `errgroup` (allowed_domains: go.dev)\n"
            "Source: https://pkg.go.dev/x\n"
            "Reusable queries: [github-repo] `language:go errgroup stars:>=1000`, "
            "`language:go symbol:WithContext` not run\n"
        )
        unknowns = [f for f in L.lint_report(report) if f.severity == "unknown"]
        assert any("symbol:WithContext" in f.where for f in unknowns), unknowns

    def test_an_untagged_github_query_is_reported_everywhere_it_appears(self):
        """Superseded the earlier version of this test, which tagged only the executed line
        and asserted the whole report was clean — that assertion encoded the borrowing bug."""
        report = self.ENGINE_REPORT.format(exec_tag="", reuse_tag="")
        rules = [f.rule for f in L.lint_report(report)]
        assert rules == ["GS012"], rules
        assert L.lint_report(report)[0].severity == "unknown"


# ── Report contract rules ──────────────────────────────────────────────────────

GOOD_QUICK = (
    "Quick · Full\n\n"
    "`sync.Pool` objects are collected by GC; since Go 1.13 a victim cache keeps them "
    "for one extra cycle.\n\n"
    "Round 1\n"
    "- Precision: `sync.Pool GC behavior` (allowed_domains: go.dev)\n"
    "- Primary: `Go sync.Pool garbage collection`\n\n"
    "Key numbers: victim cache survives 1 GC cycle (`High`, `Official`)\n\n"
    "Source: https://go.dev/src/sync/pool.go\n\n"
    "Reusable queries: `sync.Pool GC behavior site:go.dev`, "
    "`Go sync.Pool garbage collection`\n"
)

GOOD_STANDARD = (
    "Standard · Partial\n\n"
    "The knob semantics are documented but the vendor pages opened give no sizing number, so "
    "the value has to come from a load test rather than from a formula.\n\n"
    "Round 1\n"
    "- `SetMaxOpenConns SetMaxIdleConns` (allowed_domains: pkg.go.dev)\n"
    "- `max_connections wait_timeout` (allowed_domains: dev.mysql.com)\n"
    "- `Go MySQL 连接池 生产环境` (allowed_domains: zhihu.com)\n\n"
    "Evidence chain status: best practice: official basis satisfied; practitioner report "
    "single-source\n\n"
    "Key evidence: `pkg.go.dev/database/sql` documents the defaults, "
    "`dev.mysql.com` documents the server-wide ceiling\n\n"
    "Key numbers: MaxIdleConns default = 2 (`High`, `Official`)\n\n"
    "Reusable queries: `SetMaxOpenConns SetMaxIdleConns site:pkg.go.dev`, "
    "`max_connections wait_timeout site:dev.mysql.com`, "
    "`Go MySQL 连接池 生产环境 site:zhihu.com`\n"
)


GOOD_DEEP = (
    "Deep · Partial\n\n"
    "Throughput differences between the three frameworks are within noise for JSON "
    "responses, and the published comparisons that do separate them disclose no hardware.\n\n"
    "Round 1\n"
    "- `Gin Echo Fiber benchmark 2026`\n"
    "- `TechEmpower Go framework composite` (allowed_domains: techempower.com)\n"
    "- `Fiber fasthttp tradeoff` (allowed_domains: github.com)\n\n"
    "Evidence chain status: technology comparison: two independent benchmarks found; neither "
    "discloses hardware, "
    "so the methodology link is unsatisfied\n\n"
    "Key evidence: `techempower.com` composite ranking, `github.com` maintainer thread on "
    "fasthttp tradeoffs\n\n"
    "Source assessment: both benchmarks disclose versions but not hardware, "
    "so the ranking is directional only\n\n"
    "Key numbers: composite score gap 12% (`Low`, `Reputable third-party`)\n\n"
    "Reusable queries: `Gin Echo Fiber benchmark 2026`, "
    "`TechEmpower Go framework composite site:techempower.com`, "
    "`Fiber fasthttp tradeoff site:github.com`, "
    "`Go framework benchmark hardware disclosed after:2026-01-01` not run, "
    "`fasthttp compatibility net/http middleware` not run\n"
)


class TestReportContract:
    def test_good_report_is_clean(self):
        errors = [f for f in L.lint_report(GOOD_QUICK) if f.severity == "error"]
        assert not errors, errors

    def test_gs001_missing_mode(self):
        fires("GS001", L.lint_report(GOOD_QUICK.replace("Quick · Full", "Full")))

    def test_gs002_missing_degradation(self):
        fires("GS002", L.lint_report(GOOD_QUICK.replace("Quick · Full", "Quick")))

    def test_gs003_over_budget(self):
        mutated = replace_all(
            GOOD_QUICK,
            "- Primary: `Go sync.Pool garbage collection`\n",
            "- Primary: `Go sync.Pool garbage collection`\n"
            "- Expansion: `Go sync Pool victim cache internals`\n",
        )
        fires("GS003", L.lint_report(mutated))

    def test_gs003_unknown_when_no_query_list_exists(self):
        text = (
            "Quick · Full\n\nAnswer text only.\n\n"
            "Reusable queries: `one two three`, `four five six`\n"
            "Source: https://go.dev/x\n"
        )
        hit = fires("GS003", L.lint_report(text))
        assert hit[0].severity == "unknown", (
            "a check that cannot see its subject must report unknown, not pass"
        )

    def test_gs004_too_few_reusable_queries(self):
        mutated = GOOD_QUICK.replace(
            "Reusable queries: `sync.Pool GC behavior site:go.dev`, "
            "`Go sync.Pool garbage collection`",
            "Reusable queries: `sync.Pool GC behavior site:go.dev`",
        )
        fires("GS004", L.lint_report(mutated))

    def test_gs005_missing_confidence_label(self):
        mutated = replace_all(GOOD_QUICK, "(`High`, `Official`)", "(`Official`)")
        fires("GS005", L.lint_report(mutated))

    def test_gs006_missing_tier_label(self):
        mutated = replace_all(GOOD_QUICK, "(`High`, `Official`)", "(`High`)")
        fires("GS006", L.lint_report(mutated))

    def test_gs007_coined_label(self):
        mutated = replace_all(GOOD_QUICK, "(`High`, `Official`)",
                              "(`Medium-High`, `Mixed official + practitioner`)")
        fires("GS007", L.lint_report(mutated))

    def test_gs008_snippet_as_fact(self):
        mutated = GOOD_QUICK + "\nAccording to search results, the answer is X.\n"
        fires("GS008", L.lint_report(mutated))

    def test_gs008_allows_the_anti_example_that_quotes_it(self):
        text = GOOD_QUICK + '\nBAD: "According to search results, the answer is X."\n'
        assert not [f for f in L.lint_report(text) if f.rule == "GS008"]

    def test_gs009_full_without_a_source(self):
        mutated = GOOD_QUICK.replace("Source: https://go.dev/src/sync/pool.go\n\n", "")
        fires("GS009", L.lint_report(mutated))

    def test_gs010_standard_with_one_host(self):
        text = (
            "Standard · Partial\n\nAnswer.\n\nRound 1\n"
            "- `one two three` (allowed_domains: go.dev)\n- `four five six`\n\n"
            "Source: https://go.dev/x\n\n"
            "Reusable queries: `one two three site:go.dev`, `four five six`, "
            "`seven eight nine` not run\n"
        )
        fires("GS010", L.lint_report(text))

    # anchor only in the reusable-queries line, not the executed Primary line
    REUSE_LINE = ("Reusable queries: `sync.Pool GC behavior site:go.dev`, "
                  "`Go sync.Pool garbage collection`")

    def test_gs011_unexecuted_query_not_marked(self):
        mutated = replace_all(
            GOOD_QUICK, self.REUSE_LINE, self.REUSE_LINE + ", `sync.Pool internals deep dive`"
        )
        fires("GS011", L.lint_report(mutated))

    def test_gs011_accepts_a_marked_not_run_query(self):
        mutated = replace_all(
            GOOD_QUICK,
            self.REUSE_LINE,
            self.REUSE_LINE + ", `sync.Pool internals deep dive` (not run)",
        )
        assert not [f for f in L.lint_report(mutated) if f.rule == "GS011"]

    def test_gs011_marker_does_not_vouch_for_a_second_query(self):
        """One marked query must not license an unmarked neighbour."""
        mutated = replace_all(
            GOOD_QUICK,
            self.REUSE_LINE,
            self.REUSE_LINE + ", `first extra query here` (not run), `second extra query`",
        )
        hit = fires("GS011", L.lint_report(mutated))
        assert any("second extra query" in f.message for f in hit), hit
        assert not any("first extra query" in f.message for f in hit), hit

    def test_gs012_invalid_query_in_report(self):
        mutated = replace_all(
            GOOD_QUICK,
            "- Primary: `Go sync.Pool garbage collection`",
            "- Primary: `link:go.dev sync Pool garbage collection`",
        )
        fires("GS012", L.lint_report(mutated))

    def test_good_standard_report_is_clean(self):
        errors = [f for f in L.lint_report(GOOD_STANDARD) if f.severity == "error"]
        assert not errors, errors

    def test_gs013_report_with_metadata_but_no_answer(self):
        """The reported counter-example: a Quick/Full report carrying only two queries and
        a stray URL scored zero errors."""
        text = (
            "Quick · Full\n"
            "Round 1\n- `one two three`\n- `four five six`\n"
            "https://example.com/whatever\n"
            "Reusable queries: `one two three`, `four five six`\n"
        )
        rules = {f.rule for f in L.lint_report(text)}
        fires("GS013", L.lint_report(text))
        assert "GS009" in rules, (
            "a bare URL in the body is not a citation, so Full must also fail GS009"
        )

    def test_gs013_accepts_a_terse_but_complete_answer(self):
        """The rule separates "no answer" from "an answer", not short from long. For a factual
        Quick question "The default is 2." is complete, and a threshold tuned above that would
        fire on the good case."""
        terse = (
            "Quick · Full\n"
            "The default is 2.\n"
            "Round 1\n- `SetMaxIdleConns default` (allowed_domains: pkg.go.dev)\n"
            "- `database/sql pool defaults`\n"
            "Source: https://pkg.go.dev/database/sql\n"
            "Reusable queries: `SetMaxIdleConns default site:pkg.go.dev`, "
            "`database/sql pool defaults`\n"
        )
        assert "GS013" not in {f.rule for f in L.lint_report(terse)}, L.lint_report(terse)

    def test_gs013_does_not_fire_on_a_conclusion_opening_with_a_field_word(self):
        """A field label is the word *plus its colon*; matching the bare word would swallow
        a real conclusion and report a missing answer that is right there."""
        text = (
            "Quick · Full\n"
            "Queries against the endpoint are capped at 100 requests per second per key.\n"
            "Round 1\n- `one two three`\n- `four five six`\n"
            "Source: https://go.dev/x\n"
            "Reusable queries: `one two three`, `four five six`\n"
        )
        assert "GS013" not in {f.rule for f in L.lint_report(text)}, L.lint_report(text)

    def test_gs009_rejects_a_url_that_is_not_in_a_source_position(self):
        mutated = replace_all(
            GOOD_QUICK,
            "Source: https://go.dev/src/sync/pool.go",
            "See also https://go.dev/src/sync/pool.go",
        )
        fires("GS009", L.lint_report(mutated))

    def test_gs010_fires_on_zero_hosts_not_only_one(self):
        """The reported counter-example: the rule was guarded by `0 < len(hosts)`, so a
        Standard report citing nothing at all skipped the check entirely."""
        text = (
            "Standard · Partial\n"
            "The pool size has to be measured under load because no vendor documents one.\n"
            "Round 1\n- `one two three`\n- `four five six`\n"
            "Evidence chain status: official basis missing\n"
            "Key evidence: none found\n"
            "Reusable queries: `one two three`, `four five six`, `seven eight nine` not run\n"
        )
        hit = fires("GS010", L.lint_report(text))
        assert "0 source host" in hit[0].message, hit[0].message
        assert hit[0].severity == "error"

    def test_gs014_standard_without_evidence_chain(self):
        mutated = replace_all(
            GOOD_STANDARD,
            "Evidence chain status: best practice: official basis satisfied; practitioner report "
            "single-source\n\n",
            "",
        )
        fires("GS014", L.lint_report(mutated))

    def test_gs015_standard_without_key_evidence(self):
        mutated = replace_all(
            GOOD_STANDARD,
            "Key evidence: `pkg.go.dev/database/sql` documents the defaults, "
            "`dev.mysql.com` documents the server-wide ceiling\n\n",
            "",
        )
        fires("GS015", L.lint_report(mutated))

    def test_gs014_and_gs015_do_not_apply_to_quick(self):
        """Quick marks both fields MAY, so requiring them would contradict the contract."""
        rules = {f.rule for f in L.lint_report(GOOD_QUICK)}
        assert "GS014" not in rules and "GS015" not in rules

    def test_good_deep_report_is_clean(self):
        errors = [f for f in L.lint_report(GOOD_DEEP) if f.severity == "error"]
        assert not errors, errors

    def test_gs016_deep_without_source_assessment(self):
        mutated = replace_all(
            GOOD_DEEP,
            "Source assessment: both benchmarks disclose versions but not hardware, "
            "so the ranking is directional only\n\n",
            "",
        )
        fires("GS016", L.lint_report(mutated))

    def test_gs016_does_not_apply_to_standard(self):
        """The contract marks source assessment SHOULD for Standard, MUST for Deep."""
        assert "GS016" not in {f.rule for f in L.lint_report(GOOD_STANDARD)}


class TestSourceCountFollowsGate3:
    """GS010 refused every Standard report with one source host, while Gate 3 settles a single fact
    with one official or primary source."""

    REPORT = (
        "Standard · Full\n\n"
        "The default of `SetMaxIdleConns` is 2 idle connections.\n\n"
        "Round 1\n"
        "- `SetMaxIdleConns default` (allowed_domains: pkg.go.dev)\n\n"
        "Evidence chain status: {chain}\n\n"
        "Key evidence: `pkg.go.dev/database/sql` states the default\n\n"
        "Reusable queries: `SetMaxIdleConns default site:pkg.go.dev`, "
        "`database/sql idle connections` not run, `SetMaxIdleConns 默认值 连接池` not run\n"
    )

    @pytest.mark.parametrize("chain,severity", [
        ("single factual claim: 1 official source, satisfied", None),
        ("Single-fact claim → primary source ✅ · nothing missing", None),
        ("single factual claim: satisfied: 1 official source, missing: none", None),
        ("single factual claim (documented default, not a measured number): 1 official source ✅", None),
        ("Single factual claim → official documentation ✅ no cross-check needed", None),
        ("单一事实：1 个官方来源，已满足，无缺失", None),
        ("single factual claim: 1 blog post, satisfied", "unknown"),
        ("single factual claim: official source not found, 1 blog post", "unknown"),
        ("single factual claim: no official page, 1 blog post", "unknown"),
        ("single factual claim: official source: none, 1 blog post found", "unknown"),
        ("single factual claim: official page unreachable, blog post opened", "unknown"),
        ("single factual claim: official source still needed, blog post satisfied", "unknown"),
        ("single factual claim: found a blog post citing the official docs", "unknown"),
        ("single factual claim (needs 1 official or primary source): 1 blog post found", "unknown"),
        ("single factual claim ❌ official source; ✅ blog post", "unknown"),
        ("单一事实：官方来源未找到，只有一篇博客", "unknown"),
        ("1 official source, satisfied", "unknown"),
        ("best practice: official basis satisfied, practitioner report missing", "error"),
        ("single factual claim: 1 official source ✅ · best practice: 1 practitioner report", "error"),
        ("single factual claim: 1 official source ✅ · ranking: 1 benchmark", "error"),
        ("single factual claim: 1 official source ✅ · fast-moving topic: 1 source", "error"),
        ("最佳实践：官方依据已满足，缺少实践者报告", "error"),
    ])
    def test_one_host_is_enough_only_for_a_single_fact(self, chain, severity):
        found = L.lint_report(self.REPORT.format(chain=chain))
        assert [(f.rule, f.severity) for f in found] == ([("GS010", severity)] if severity else [])

    def test_deep_and_a_report_without_a_source_are_still_refused(self):
        fact = self.REPORT.format(chain="single factual claim: 1 official source, satisfied")
        deep = replace_all(fact, "Standard ·", "Deep ·")
        uncited = replace_all(fact, "`pkg.go.dev/database/sql`", "the package page")
        for text in (deep, uncited):
            assert [f.severity for f in L.lint_report(text) if f.rule == "GS010"] == ["error"]

    BOTH_MET = "best practice: official basis satisfied, practitioner report satisfied"

    @staticmethod
    def _gs010(level_line, chain, evidence):
        text = (f"{level_line}\n\nThe pool limit has to come from a load test.\n\n"
                f"Evidence chain status: {chain}\n\nKey evidence: {evidence}\n")
        return [f.severity for f in L.lint_report(text) if f.rule == "GS010"]

    def test_the_mode_minimum_is_the_one_in_gate_6(self):
        rows = {r[0]: r[2] for r in L.table_rows(L.section(SKILL_MD, "6) Execution Mode Gate"))
                if len(r) == 4}
        assert rows["Deep"].startswith(f"{L.MIN_SOURCES['Deep']}+ sources"), rows["Deep"]
        assert rows["Standard"] == "The sources each claim's Gate 3 row asks for", rows["Standard"]
        assert "Quick" not in L.MIN_SOURCES and rows["Quick"].startswith("None"), rows["Quick"]

    def test_deep_needs_three_sources(self):
        two = "https://a.org/1 and https://b.org/1"
        assert self._gs010("Deep · Full", "comparison: 2 benchmarks found", two) == ["error"]
        assert self._gs010("Deep · Full", "comparison: 3 benchmarks found", two + ", https://c.org/1") == []

    @pytest.mark.parametrize("level,evidence,want", [
        # two pages can share a host and still be independent, and the text does not say
        ("Standard · Full", "https://github.com/a/x and https://github.com/b/y", "unknown"),
        ("Deep · Full", "https://github.com/a/x, https://github.com/b/y, https://c.org/1", "unknown"),
        # one page cited twice is one page
        ("Standard · Full", "https://github.com/a/x and https://github.com/a/x#usage", "error"),
        ("Deep · Full", "https://github.com/a/x, https://github.com/a/x/, https://c.org/1", "error"),
    ])
    def test_enough_pages_on_too_few_hosts_is_undecided(self, level, evidence, want):
        assert self._gs010(level, self.BOTH_MET, evidence) == [want]

    @pytest.mark.parametrize("chain", [
        "best practice: official basis satisfied, practitioner report missing",
        "best practice: official basis ✅ · practitioner report not found in five queries",
        "best practice: official basis satisfied; no second source found",
        "numeric claim: primary dataset satisfied; independent cross-check: none found",
        "best practice: official basis satisfied; practitioner report single-source",
        "最佳实践：官方依据已满足，缺少实践者报告",
        "数字类：一手数据已满足，未找到独立核对来源",
        # 2026-12-29, second review: the first version of this rule called these an error
        "technology comparison: 1 of 2 benchmarks found",
        "technology comparison: one of the two benchmarks found",
        "disputed topic: 2 of 3 sources found",
        "best practice: 0 of 2 links satisfied",
        "争议话题：3 个来源中只找到 2 个",
        "person: 1 public record found, a second still open",
        "best practice: official basis satisfied; practitioner page behind a paywall",
        "best practice: official basis satisfied · practitioner report — paywalled",
        "best practice: official basis found; practitioner report: 403",
        "best practice: official basis satisfied; practitioner page needs a login",
        "最佳实践：官方依据已满足；实践者文章在付费墙后",
        "最佳实践：官方依据已满足；实践者文章需要登录",
    ])
    def test_a_partial_report_that_names_its_missing_source_is_accepted(self, chain):
        one = "https://go.dev/doc/x"
        for mode in ("Standard", "Deep"):
            assert self._gs010(f"{mode} · Partial", chain, one) == [], mode
            # the same gap under Full is the overclaim the rule is for
            assert self._gs010(f"{mode} · Full", chain, one) == ["error"], mode

    @pytest.mark.parametrize("chain,want", [
        (BOTH_MET, "error"),
        ("best practice: official basis satisfied, practitioner report satisfied, none missing", "error"),
        ("best practice: 2 of 2 links satisfied", "error"),
        ("最佳实践：官方依据已满足，实践者报告已满足", "error"),
        # one link is not said to be satisfied, so the field does not say that nothing is missing
        ("best practice: official basis satisfied; practitioner report found", "unknown"),
        ("best practice: official basis satisfied, practitioner report partly satisfied", "unknown"),
        ("best practice: official basis satisfied and practitioner report skimmed", "unknown"),
        ("technology comparison: one benchmark found, the second was not", "unknown"),
        ("best practice: both links satisfied, no conflict between sources", "unknown"),
        ("best practice: a maintainer thread, thinner than hoped", "unknown"),
    ])
    def test_partial_alone_does_not_excuse_a_short_source_list(self, chain, want):
        assert self._gs010("Standard · Partial", chain, "https://go.dev/doc/x") == [want]

    def test_only_blocked_may_cite_nothing(self):
        for chain in ("best practice: official basis missing, practitioner report missing",
                      "best practice: nothing found", "disputed topic: 0 of 3 sources found", "最佳实践：什么都没找到"):
            for mode in ("Standard", "Deep"):
                assert self._gs010(f"{mode} · Blocked", chain, "none found") == [], chain
                assert self._gs010(f"{mode} · Partial", chain, "none found") == ["error"], chain
        assert self._gs010("Standard · Blocked", self.BOTH_MET, "none found") == ["error"]

    @pytest.mark.parametrize("level,chain,evidence", [
        ("Partial", BOTH_MET, "https://go.dev/doc/x"),
        ("Partial", "best practice: a maintainer thread", "https://go.dev/doc/x"),
        ("Partial", "best practice: practitioner report missing", "none found"),
        ("Blocked", BOTH_MET, "none found"),
    ])
    def test_the_message_does_not_hold_a_lower_level_to_full(self, level, chain, evidence):
        text = (f"Standard · {level}\n\nThe pool limit has to come from a load test.\n\n"
                f"Evidence chain status: {chain}\n\nKey evidence: {evidence}\n")
        message, = [f.message for f in L.lint_report(text) if f.rule == "GS010"]
        assert "Full" not in message and level in message, message

    def test_only_the_first_row_of_gate_3_is_settled_by_one_source(self):
        rows = list(L.table_rows(L.section(SKILL_MD, "3) Evidence Requirements Gate")))[1:]
        assert [r[1] == "1 official or primary source" for r in rows] == [True] + [False] * 5, rows
        satisfied = ": 1 official source, satisfied"
        # without the examples in brackets: the first row's mention "number"
        names = [re.sub(r"\(.*?\)", "", row[0]) for row in rows]
        assert [L._one_source_is_enough(name + satisfied) for name in names] == [True] + [False] * 5

    def test_the_contract_asks_for_the_row(self):
        row = next(l for l in SKILL_MD.split("\n") if "**Evidence chain status**" in l)
        assert "Gate 3 row" in row, row


# ── Coverage, derived ──────────────────────────────────────────────────────────


# ── 2026-09-24 review: site: targets, one degradation definition, Google syntax ─────

HICONF = (REFS / "high-conflict-topics.md").read_text(encoding="utf-8")


class TestSiteTargets:
    """GD008 is an allow-list. Each mutation below puts back one wrong target the
    2026-09-24 review actually found in these docs; none was caught by any earlier rule."""

    @pytest.mark.parametrize("fname,old,new", [
        ("query-patterns.md", "site:xinhuanet.com", "site:xinhua.net"),
        ("query-patterns.md", "site:chinatax.gov.cn", "site:tax.gov.cn"),
        ("query-patterns.md", '`"<policy topic>" site:gov`', '`"<policy topic>" site:gov OR site:government`'),
        ("high-conflict-topics.md", "site:icrc.org OR", "site:redcross.org OR"),
        ("high-conflict-topics.md", "`site:t.me \"", "`site:telegram.me \""),
    ])
    def test_gd008_fires_on_a_wrong_target_the_review_found(self, fname, old, new):
        text = {"query-patterns.md": QPAT, "high-conflict-topics.md": HICONF}[fname]
        fires("GD008", L.lint_docs({fname: replace_all(text, old, new)}))

    def test_gd008_fires_on_a_known_bad_target_used_as_a_recommendation(self):
        mutated = QPAT + "\n- `NHS funding policy site:gov.uk/dhsc`\n"
        hit = fires("GD008", L.lint_docs({"query-patterns.md": mutated}))
        assert any("redirect" in f.message for f in hit), hit

    def test_gd008_allows_the_sentence_that_warns_against_a_known_bad_target(self):
        assert "site:gov.uk/dhsc" in QPAT and "site:github.com/issues" in PROG
        assert not [f for f in L.lint_docs() if f.rule == "GD008"]

    def test_gd008_skips_placeholders(self):
        assert "site:official-domain.com" in QPAT and "site:gov.<tld>" in HICONF
        assert not [f for f in L.lint_docs() if f.rule == "GD008"]


class TestSingleDegradationDefinition:
    def test_termination_file_points_at_skill_md(self):
        body = L.section(AITERM, "Degradation Protocol")
        assert "SKILL.md § Honest Degradation" in body

    @pytest.mark.parametrize("injected", [
        "\n### Full Mode\nStrong primary source directly answers the question.\n",
        "\n| Level | Condition |\n|---|---|\n| **Full** | one strong source |\n",
    ])
    def test_gd009_fires_on_a_second_definition(self, injected):
        fires("GD009", L.lint_docs({"ai-search-and-termination.md": AITERM + injected}))


class TestGoogleExampleSyntax:
    def test_gd010_fires_on_a_bracket_tag_in_a_google_example(self):
        mutated = replace_all(
            PROG, "- `<topic> golang site:stackoverflow.com`",
            "- `[go] <topic> site:stackoverflow.com`",
        )
        hit = fires("GD010", L.lint_docs({"programmer-search-patterns.md": mutated}))
        assert any("GQ014" in f.message for f in hit), hit

    def test_gd010_fires_on_imagesize_as_a_web_example(self):
        mutated = QPAT + "\n- `<asset topic> imagesize:1920x1080`\n"
        fires("GD010", L.lint_docs({"query-patterns.md": mutated}))

    def test_gd010_leaves_stack_overflow_box_syntax_alone(self):
        box = L.section(PROG, "In Stack Overflow's Search Box")
        assert "[go]" in box
        assert not [f for f in L.lint_docs() if f.rule == "GD010"]

    def test_gq014_ignores_engine_tags(self):
        assert not [f for f in L.validate_query("[google] Go release history site:go.dev/doc/devel",
                                                "google") if f.rule == "GQ014"]


class TestDateOperatorClaims:
    """In Google `before:` / `after:` filter on last-updated time; in `WebSearch` they are no filter. The
    2026-12-15 review found three tactics that still made `after:` mandatory, next to the
    anti-example that says a date bound is not the fix. Each mutation below restores one of
    those exact sentences."""

    BENCH = "1. Date each benchmark from the page: its run date, versions and hardware."

    @pytest.mark.parametrize("name,old,new", [
        ("programmer-search-patterns.md", BENCH,
         "1. Always add `after:` — benchmark results from 2020 are irrelevant for 2026 decisions."),
        ("programmer-search-patterns.md",
         "2. **Trusting an old answer about a fast-moving library**",
         "2. **Forgetting `after:`** for fast-moving libraries"),
        ("query-patterns.md", "- Treatment recommendations change —",
         "- Medical information changes frequently — always add `after:` for treatment "
         "recommendations. Treatment recommendations change —"),
    ])
    def test_gd011_fires_when_a_date_operator_is_made_mandatory(self, name, old, new):
        text = {"programmer-search-patterns.md": PROG, "query-patterns.md": QPAT}[name]
        fires("GD011", L.lint_docs({name: replace_all(text, old, new)}))

    def test_gd011_fires_when_a_date_bound_is_offered_as_proof_of_currency(self):
        mutated = PROG + "\nAdd `after:` to the query for current behavior.\n"
        fires("GD011", L.lint_docs({"programmer-search-patterns.md": mutated}))

    def test_gd011_allows_the_sentence_that_denies_the_guarantee(self):
        text = "An `after:` bound never guarantees that the answer is current."
        assert not [f for f in L.lint_docs({"query-patterns.md": QPAT + "\n" + text + "\n"})
                    if f.rule == "GD011"]

    def test_gd012_fires_on_a_literal_date_in_an_example(self):
        mutated = replace_all(PROG, "- `benchmark Go HTTP framework after:YYYY-MM-DD`",
                              "- `benchmark Go HTTP framework after:2025-01-01`")
        hit = fires("GD012", L.lint_docs({"programmer-search-patterns.md": mutated}))
        assert hit[0].where == "programmer-search-patterns.md"

    def test_gd012_exempts_the_recorded_probes_and_the_dated_sample(self):
        """The Execution Environment table records probes that were run with a real date, and
        the worked example is a dated output; both keep their literal dates."""
        assert "before:2023-01-01" in SKILL_MD and "after:2025-01-01" in WORKED
        assert not [f for f in L.lint_docs() if f.rule == "GD012"]

    def test_gd012_still_checks_the_rest_of_skill_md(self):
        mutated = replace_all(SKILL_MD, "GOOD: Go release history (allowed_domains: go.dev)",
                              "GOOD: Go latest features after:2026-01-01")
        fires("GD012", L.lint_docs({"SKILL.md": mutated}))


class TestQuickShape:
    def test_gs018_fires_when_the_quick_example_is_a_table_again(self):
        body = L.section(WORKED, "Example 1: Single-round factual search (Quick mode)")
        table = (
            "| # | Field | Value |\n|---|---|---|\n| 1 | Execution mode | Quick |\n"
            "| 2 | Degradation level | Full |\n"
        )
        mutated = replace_all(body, "Quick · Full\n", table)
        fires("GS018", L.lint_report(mutated))


# ── 2026-12-23: Google operators are not a filter in the search tool ────────────────


class TestExecutedQueries:
    """A query is run with tool parameters and handed back in Google syntax. The two spellings
    are one query, and an operator typed into the executed one is not a filter."""

    RUN = "- Precision: `sync.Pool GC behavior` (allowed_domains: go.dev)\n"

    @pytest.mark.parametrize("typed", [
        "`sync.Pool GC behavior site:go.dev`", "`sync.Pool GC behavior -site:csdn.net`",
        "`sync.Pool GC behavior filetype:pdf`", "`sync.Pool GC behavior after:2026-01-01`",
    ])
    def test_gs019_fires_on_a_limit_typed_as_an_operator(self, typed):
        mutated = replace_all(GOOD_QUICK, self.RUN, f"- Precision: {typed}\n")
        hit = fires("GS019", L.lint_report(mutated))
        assert hit[0].severity == "error"

    def test_gs019_leaves_reusable_queries_and_quoted_text_alone(self):
        assert "`sync.Pool GC behavior site:go.dev`" in GOOD_QUICK.split("Reusable queries")[1]
        quoted = replace_all(GOOD_QUICK, self.RUN,
                             '- Precision: `"site:go.dev" meaning in a query`\n')
        for text in (GOOD_QUICK, quoted):
            assert not [f for f in L.lint_report(text) if f.rule == "GS019"]

    @pytest.mark.parametrize("ran,limits,handed_back,same", [
        ("a b", "(allowed_domains: go.dev)", "a b site:go.dev", True),
        ("a b", "(allowed_domains: go.dev)", "site:go.dev A  b", True),
        ("a b", "(`allowed_domains`: go.dev, redis.io)", "a b (site:go.dev OR site:redis.io)", True),
        ("a b", "(blocked_domains: csdn.net)", "a b -site:csdn.net", True),
        ("a b", "(allowed_domains: go.dev)", "a b site:redis.io", False),
        ("a b", "(allowed_domains: go.dev)", "a b", False),
        ("a b", "(blocked_domains: go.dev)", "a b site:go.dev", False),
        ("a b", "(allowed_domains: go.dev)", "a b site:go.dev after:2026-01-01", False),
        ("a b", "", "a c", False),
    ])
    def test_query_key_matches_the_google_spelling_only(self, ran, limits, handed_back, same):
        assert (L.query_key(ran, limits) == L.query_key(handed_back)) is same

    def test_gs011_fires_when_the_reusable_query_names_another_site(self):
        mutated = replace_all(GOOD_QUICK, "(allowed_domains: go.dev)", "(allowed_domains: redis.io)")
        hit = fires("GS011", L.lint_report(mutated))
        assert "site:go.dev" in hit[0].message and hit[0].severity == "error"

    def test_a_two_word_query_with_a_limit_counts_against_the_budget(self):
        extra = "- `pool gc` (allowed_domains: go.dev)\n"
        fires("GS003", L.lint_report(replace_all(GOOD_QUICK, self.RUN, self.RUN + extra)))


class TestQuickAnswerWithoutAQueryList:
    """The Quick shape prints no executed-query list. Grading the skill's own model answer on its
    own used to give two GS011 errors, although the docstring promises `unknown`."""

    ANSWER = re.search(r"^Quick · Full$.*?^Reusable queries:[^\n]*\n", WORKED, re.M | re.S).group(0)

    def test_the_model_answer_has_no_errors_on_its_own(self):
        found = L.lint_report(self.ANSWER)
        assert not [f for f in found if f.severity == "error"], found
        assert [f.rule for f in found if f.severity == "unknown"] == ["GS003", "GS011"], found

    def test_gs011_is_silent_when_every_query_is_marked(self):
        line = "Reusable queries: `a b c site:go.dev` (not run), `d e f` (not run)\n"
        text = re.sub(r"^Reusable queries:.*\n", line, self.ANSWER, flags=re.M)
        assert not [f for f in L.lint_report(text) if f.rule == "GS011"]

    @pytest.mark.parametrize("source", [
        "source: https://www.cnbc.com/2026/12/09/fed-rate-decision.html",
        "https://www.cnbc.com/2026/12/09/fed-rate-decision.html",      # no label: only the URL rule helps
        "source: Go 1.27 release notes, https://go.dev/doc/go1.27",    # digits outside the URL: only the label does
    ])
    def test_digits_in_the_source_are_not_a_key_number(self, source):
        text = replace_all(self.ANSWER, "source: https://go.dev/src/sync/pool.go", source)
        assert not [f for f in L.lint_report(text) if f.rule in ("GS005", "GS006")]

    def test_an_unlabelled_number_beside_a_url_is_still_caught(self):
        text = replace_all(self.ANSWER, "(`High`, `Official`)", "")
        found = L.lint_report(text)
        fires("GS005", found)
        fires("GS006", found)


class TestUnreachableHosts:
    def test_the_list_is_read_from_skill_md(self):
        hosts = L.unreachable_hosts(SKILL_MD)
        assert {"reuters.com", "apnews.com", "stackoverflow.com"} <= set(hosts)
        assert len(hosts) == len(set(hosts)) >= 10, hosts

    @pytest.mark.parametrize("fname,old,new", [
        # the pattern the 2026-12-23 review found first in the news section
        ("query-patterns.md", "- `<topic> latest`\n", "- `<topic> latest`\n- `<topic> site:reuters.com`\n"),
        ("query-patterns.md", " — wire coverage, for the user to run: the search tool cannot reach either site",
         " — wire service coverage"),
        ("programmer-search-patterns.md", " — for the user to run; the search tool cannot reach it",
         " — high-quality Q&A"),
    ])
    def test_gd013_fires_when_a_pattern_does_not_say_who_runs_it(self, fname, old, new):
        text = {"query-patterns.md": QPAT, "programmer-search-patterns.md": PROG}[fname]
        fires("GD013", L.lint_docs({fname: replace_all(text, old, new)}))

    def test_gd013_fires_when_the_list_is_gone(self):
        fires("GD013", L.lint_docs({"SKILL.md": replace_all(SKILL_MD, "**Unreachable hosts:**", "Hosts:")}))


REAL = pathlib.Path(__file__).resolve().parent / "real"


class TestRealAnswers:
    """Answers from the 2026-12-23 live run, unedited. The rules were written against the skill's
    own examples; on 36 real answers they gave 167 errors, 55 of them GS019 for queries that were
    never run. The recorded searches behind these files contain no operator at all."""

    FILES = sorted(REAL.glob("*.md"))

    def test_the_sample_is_present(self):
        assert len(self.FILES) >= 8

    @pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
    def test_only_errors_that_are_true(self, path):
        # GS-E5 and GS-E6 ask about operators, so their queries name them as words: GS012 is right
        # that Google would misread `before: after:` in a query
        allowed = {"GS012"} if path.stem.split(".")[0] in ("GS-E5", "GS-E6") else set()
        found = [f for f in L.lint_report(path.read_text(encoding="utf-8")) if f.severity == "error"]
        assert {f.rule for f in found} <= allowed, found

    @pytest.mark.parametrize("header,want", [
        ("**Standard mode · Partial.** The answer", ("Standard", "Partial")),
        ("**Mode:** Standard · **Result:** Blocked", ("Standard", "Blocked")),
        ("- **Mode and result:** Standard, **Partial**. The", ("Standard", "Partial")),
        ("- **模式与结果**：Standard · Partial。链接", ("Standard", "Partial")),
        ("**Standard 模式 · Partial**：两篇", ("Standard", "Partial")),
        ("Quick · **Blocked**: I couldn't", ("Quick", "Blocked")),
        ("Standard libraries are Full of examples", (None, None)),
        ("The Standard edition costs more, Full stop", (None, None)),
    ])
    def test_mode_and_level_in_the_spellings_answers_use(self, header, want):
        assert L._header_line(header) == want

    @pytest.mark.parametrize("lead,ran", [
        ("**Queries**:", True), ("**Round 1** (3 queries):", True), ("Queries run:", True),
        ("Reusable queries:", False), ("**Queries you can reuse**", False),
        ("**可复用的 Google 搜索式**", False), ("Google treats these as filters:", False),
    ])
    def test_only_a_labelled_list_counts_as_executed(self, lead, ran):
        text = f"Quick · Full\nThe answer is two.\n\n{lead}\n- `pool size docs site:go.dev`\n"
        assert bool([f for f in L.lint_report(text) if f.rule == "GS019"]) is ran

    def test_a_missing_label_is_an_error_only_beside_the_other_labels(self):
        prose = "Standard · Partial\nThe answer is two, says [a](https://a.com/1) and [b](https://b.com/1).\n"
        def severities(text):
            return {f.rule: f.severity for f in L.lint_report(text) if f.rule in ("GS014", "GS015")}
        assert severities(prose) == {"GS014": "unknown", "GS015": "unknown"}
        assert severities(prose + "Key evidence: the docs\n") == {"GS014": "error"}

    def test_a_link_on_the_answer_is_a_citation_and_a_bare_url_is_not(self):
        base = "Quick · Full\nThe default is two"
        cited = L.lint_report(base + ", per [the docs](https://pkg.go.dev/database/sql).\n")
        bare = L.lint_report(base + ".\nhttps://pkg.go.dev/database/sql\n")
        assert not [f for f in cited if f.rule == "GS009"]
        fires("GS009", bare)


def test_every_rule_is_exercised_by_a_mutation():
    """Derive the uncovered set. A new rule with no mutation fails here."""
    uncovered = sorted(set(L.ALL_RULES) - EXERCISED)
    assert not uncovered, f"rules with no mutation proving they fire: {uncovered}"
