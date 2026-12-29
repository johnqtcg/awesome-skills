"""Consistency tests for references/example-output.md.

The worked example is what the model imitates, so an internal contradiction there
propagates into every report the skill produces. These tests check the example
against the rules SKILL.md states, rather than checking that prose exists.

Tables are parsed as data. Assertions anchored to particular sentences pass on an
inverted claim and fail on a harmless rewording, so they are avoided here.
"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

import pytest

SKILL_DIR = pathlib.Path(__file__).resolve().parents[2]
REDACTOR = SKILL_DIR / "scripts" / "redact_log.py"
EXAMPLE = (SKILL_DIR / "references" / "example-output.md").read_text(encoding="utf-8")
SKILL_MD = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")

OUT_OF_SCOPE = re.compile(r"out of scope", re.IGNORECASE)


def _section(title: str) -> str:
    """Body of a `### <title>` section, up to the next heading of the same level."""
    m = re.search(rf"^### {re.escape(title)}\s*$(.*?)(?=^#{{1,3}} |\Z)",
                  EXAMPLE, re.MULTILINE | re.DOTALL)
    assert m, f"section not found in example: {title}"
    return m.group(1)


def _rows(section_body: str) -> list[list[str]]:
    """Data rows of the first markdown table in a section."""
    rows = []
    for line in section_body.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if all(set(c) <= set("-: ") for c in cells):  # separator row
            continue
        rows.append(cells)
    assert rows, "no table rows found"
    return rows[1:]  # drop the header


def _scanned_services() -> set[str]:
    """Services named in the `Source:` line of Window & Source."""
    body = _section("Window & Source")
    m = re.search(r"`Source:`?(.*?)(?=\n- `Coverage)", body, re.DOTALL)
    assert m, "Source: line not found"
    return set(re.findall(r"app=([a-z0-9-]+)", m.group(1)))


SCANNED = _scanned_services()


def _findings() -> list[dict[str, str]]:
    """Severity, title, ID and body of every finding."""
    parts = re.split(r"^#### \[(High|Medium|Low)\] (.+)$", EXAMPLE, flags=re.MULTILINE)[1:]
    out = []
    for severity, title, rest in zip(parts[::3], parts[1::3], parts[2::3]):
        body = re.split(r"^### ", rest, flags=re.MULTILINE)[0]
        fid = re.search(r"\*\*ID:\*\* `(LOG-\d+)`", body)
        out.append({"severity": severity, "title": title,
                    "id": fid.group(1) if fid else title, "body": body})
    return out


FINDINGS = _findings()
every_finding = pytest.mark.parametrize("finding", FINDINGS, ids=lambda f: f["id"])


def _field(finding: dict[str, str], name: str) -> str:
    """One `- **Name...` field of a finding, up to the next field."""
    m = re.search(rf"^- \*\*{name}\b.*?(?=^- \*\*|\Z)", finding["body"], re.MULTILINE | re.DOTALL)
    assert m, f"{finding['id']} has no {name} field"
    return m.group(0)


# ──────────────────────────────────────────────────────────────────────
class TestScopeClosure:
    """SKILL.md Evidence Rules: every component is scanned or marked out of scope."""

    def test_source_line_names_services(self):
        assert SCANNED, "could not parse any scanned service from Source:"

    @pytest.mark.parametrize("section", ["Timeline", "Correlation Map"])
    def test_every_row_is_scanned_or_marked(self, section):
        unmarked = []
        for cells in _rows(_section(section)):
            service = cells[1]
            row = " | ".join(cells)
            if service in SCANNED:
                continue
            if OUT_OF_SCOPE.search(row):
                continue
            if service in {"window end", "n/a", "—", "-"}:
                continue
            unmarked.append(service)
        assert not unmarked, (
            f"{section} cites un-scanned components without an out-of-scope marker: "
            f"{sorted(set(unmarked))}. Scanned: {sorted(SCANNED)}"
        )

    @pytest.mark.parametrize("section", ["Timeline", "Correlation Map"])
    def test_marker_is_on_the_row_not_only_in_residual_risk(self, section):
        """A note at the bottom does not discharge the rule -- the reader meets the
        row first. This is the specific defect the rule was written for."""
        body = _section(section)
        offenders = [c[1] for c in _rows(body) if c[1] not in SCANNED
                     and c[1] not in {"window end", "n/a", "—", "-"}]
        assert offenders, "fixture drift: expected the example to contain out-of-scope rows"
        for cells in _rows(body):
            if cells[1] in offenders:
                assert OUT_OF_SCOPE.search(" | ".join(cells)), \
                    f"row for {cells[1]!r} in {section} lacks an inline marker"

    def test_out_of_scope_components_are_not_in_the_source_line(self):
        """Guards the opposite fix: silencing the test by widening Source: without
        actually scanning those logs."""
        assert "gateway" not in SCANNED, \
            "gateway was added to Source: -- either scan it or keep it marked"

    def test_coverage_is_partial_when_rows_are_out_of_scope(self):
        """Coverage is judged against the incident, not against the sources you
        happened to pick. If the request path leaves the scanned set, the window
        is partial however completely those services were read."""
        body = _section("Window & Source")
        m = re.search(r"`Coverage:\s*(\w+)", body)
        assert m, "Coverage: field not found"
        has_out_of_scope = any(
            OUT_OF_SCOPE.search(" | ".join(cells))
            for s in ("Timeline", "Correlation Map") for cells in _rows(_section(s))
        )
        if has_out_of_scope:
            assert m.group(1).lower() == "partial", (
                "the report marks rows out of scope yet claims Coverage: "
                f"{m.group(1)} -- those two statements contradict each other"
            )


# ──────────────────────────────────────────────────────────────────────
class TestEvidenceCompleteness:
    """SKILL.md Evidence Rules: every finding carries a redacted 1-5 line sample
    and a location that is where the evidence was READ."""

    def test_there_are_findings_to_check(self):
        assert len(FINDINGS) >= 2, "fixture drift: the example lost its findings"

    @every_finding
    def test_every_finding_has_every_field_of_the_template(self, finding):
        template = SKILL_MD.split("#### [High|Medium|Low] Short title", 1)[1].split("\n###", 1)[0]
        required = re.findall(r"^- \*\*([\w ]+):\*\*", template, re.MULTILINE)
        assert "Inference" in required, "SKILL.md's finding template is no longer read"
        for name in required:
            _field(finding, name)

    @every_finding
    def test_every_finding_has_a_fenced_evidence_sample(self, finding):
        fenced = re.findall(r"```\n(.*?)```", _field(finding, "Evidence"), re.DOTALL)
        assert fenced, f"{finding['id']} has no fenced evidence block"
        lines = [l for b in fenced for l in b.strip().splitlines()]
        assert 1 <= len(lines) <= 5, f"{finding['id']} evidence is {len(lines)} lines, rule is 1-5"

    @every_finding
    def test_location_is_a_log_source_not_a_code_path(self, finding):
        """`server.go` names where the bug probably lives, not where the evidence
        was read. Conflating them makes a finding unverifiable."""
        head = _field(finding, "Location").split("*(")[0]  # text before any parenthetical aside
        assert re.search(r"kubectl logs|journalctl|\.log|\.jsonl|aggregator|pods?,|slog field", head), (
            f"{finding['id']} Location does not name a log source: {head!r}"
        )

    def test_a_logged_credential_is_reported_not_only_redacted(self):
        """log-pii-redaction.md, Reporting a Leaked Secret: a High security finding with
        four duties. The example masked the header and called the window free of security
        signals."""
        assert "***REDACTED***" in EXAMPLE, "fixture drift: the evidence shows no credential"
        security = [f for f in FINDINGS
                    if f["severity"] == "High" and "`security`" in _field(f, "Category")]
        assert security, "a credential in a log line is a High security finding"
        advice = _field(security[0], "Recommendation")
        for duty in (r"revoke|rotate", r"search|scan", r"audit", r"redaction rule"):
            assert re.search(duty, advice), f"{security[0]['id']} does not ask for: {duty}"


# ──────────────────────────────────────────────────────────────────────
class TestOneIncident:
    """Every part of the report tells the same story. The example once named two first
    occurrences with one trace ID, and let two 2998 ms steps end 26 ms after they began."""

    # What the two services wrote. The example shows what the redactor makes of it.
    RAW = [
        {"time": "2026-04-28T08:14:31.047Z", "level": "ERROR", "msg": "reserveStock deadline",
         "caller": "reserveStock.go:142", "grpc_method": "/Inventory/Reserve",
         "duration_ms": 2998, "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736",
         "request_id": "req-7c41e0a9", "tenant_id": "t-118", "peer": "checkout-svc"},
        {"time": "2026-04-28T08:14:31.052Z", "level": "ERROR", "msg": "upstream timeout",
         "upstream": "inventory-svc", "status": 503, "duration_ms": 3010,
         "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736", "request_id": "req-7c41e0a9",
         "user_id": "u-20417", "tenant_id": "t-118",
         "authorization": "Bearer " + "a1b2c3d4" * 3, "user_email": "alice@example.com"},
        {"time": "2026-04-28T08:14:31.216Z", "level": "ERROR", "msg": "upstream timeout",
         "upstream": "inventory-svc", "status": 503, "duration_ms": 3009,
         "trace_id": "a91c83d04e5b4f7f9c2b6d1e8a3f5072", "request_id": "req-7c41e0d3",
         "user_id": "u-88120", "tenant_id": "t-042",
         "authorization": "Bearer " + "e5f60718" * 3, "user_email": "chen@example.org"},
        {"time": "2026-04-28T08:22:10.318Z", "level": "INFO", "msg": "stock reconciliation tick",
         "trace_id": "", "worker": "reconciler", "batch": 250},
    ]

    @staticmethod
    def _ms(text: str) -> int:
        """Clock time in milliseconds: `after 08:14:31.052`, `2026-04-28T08:14:31.047Z`."""
        h, m, s = re.search(r"(\d\d):(\d\d):(\d\d\.\d{3})", text).groups()
        return round((int(h) * 60 + int(m)) * 60_000 + float(s) * 1000)

    def _evidence(self) -> list[str]:
        lines = re.findall(r'^ *(\{"time".*)$', EXAMPLE, re.MULTILINE)
        assert lines, "fixture drift: no log line quoted"
        return lines

    def test_evidence_is_what_the_redactor_prints(self):
        raw = "".join(json.dumps(line, separators=(",", ":")) + "\n" for line in self.RAW)
        p = subprocess.run([sys.executable, str(REDACTOR), "scan", "--json"],
                           input=raw, capture_output=True, text=True, check=True)
        assert self._evidence() == p.stdout.splitlines()
        reported = _section("Execution Status")
        for category in re.findall(r"([\w:]+)=\d", p.stderr):
            assert f"`{category}=" in reported, f"category missing from the report: {category}"

    def test_the_first_occurrence_is_the_same_everywhere(self):
        cause = json.loads(self._evidence()[0])
        assert cause["time"] in _field(FINDINGS[0], "Location")
        rows = _rows(_section("Timeline"))
        first = next(cells for cells in rows if cells[-1] == "observed")
        assert self._ms(first[0]) == self._ms(cause["time"]), first
        trace, _, request = first[3].partition(" / ")
        assert cause["trace_id"].startswith(trace.rstrip("…")), first
        assert cause["request_id"] == request, first
        # Prose writes a time to the second; it must be the second of a timeline row.
        prose = set(re.findall(r"(?<!\d)\d\d:\d\d:\d\d(?!\.?\d)", EXAMPLE))
        known = {re.search(r"\d\d:\d\d:\d\d", cells[0]).group(0) for cells in rows}
        odd = {t for t in prose - known if not t.endswith(":00")}
        assert not odd, f"times that match no timeline row: {sorted(odd)}"

    def test_durations_agree_with_the_timestamps(self):
        """A log line is written when the operation ends: its start is time - duration."""
        spans = [(cells[1], self._ms(cells[0]), int(re.sub(r"\D", "", cells[4]) or 0))
                 for cells in _rows(_section("Correlation Map")) if cells[-1] == "observed"]
        for service, line in zip(("inventory-svc", "checkout-svc"), self._evidence()):
            line = json.loads(line)
            span = (service, self._ms(line["time"]) - line["duration_ms"], line["duration_ms"])
            assert span in spans, f"no row for {span}; rows: {spans}"
        _, begin, total = spans[0]
        for service, start, latency in spans:
            assert begin <= start and start + latency <= begin + total, \
                f"{service} step at {start} lasting {latency} ms lies outside its request"

    def test_every_percentage_has_its_counts_and_matches_them(self):
        ratios = re.findall(r"(\d[\d,]*) of (?:the )?(\d[\d,]*)[^(\n]*\((\d+(?:\.\d+)?)%\)", EXAMPLE)
        assert len(ratios) >= 5, f"error rates without their denominator; found only {ratios}"
        for part, whole, shown in ratios:
            value = 100 * int(part.replace(",", "")) / int(whole.replace(",", ""))
            digits = len(shown.partition(".")[2])
            assert f"{value:.{digits}f}" == shown, f"{part} of {whole} is {value:.4f}%, not {shown}%"


# ──────────────────────────────────────────────────────────────────────
class TestStrictMode:
    """Customers saw the failures, so the mode rules in SKILL.md give Strict, and Strict
    asks for more than Standard."""

    def test_mode_follows_the_mode_rules(self):
        reasons = re.search(r"Choose `Strict` whenever any of: (.+)\.", SKILL_MD).group(1).split(", ")
        body = _section("Analysis Mode")
        assert "- `Strict`" in body and "`Strict`-mode report" in EXAMPLE.split("\n---", 1)[0]
        assert any(reason in body for reason in reasons), \
            f"the rationale names none of the reasons for Strict: {reasons}"

    def test_what_strict_adds_is_there(self):
        baseline = re.search(r"`Statistical baseline`: .*", _section("Execution Status")).group(0)
        assert "known-good" in baseline and re.search(r"\(\d[\d.]*%\)", baseline), baseline
        correlation = _section("Correlation Map")
        for identifier in ("trace `", "`request_id`:", "`user_id` / `tenant_id`:"):
            assert identifier in correlation, f"no result for {identifier}"
        blocks = [re.search(r"### Hand-off Protocol\n.*?```\n(.*?)```", text, re.DOTALL).group(1)
                  for text in (SKILL_MD, EXAMPLE)]
        wanted, given = (re.findall(r"^(\w+):", block, re.MULTILINE) for block in blocks)
        assert given == wanted, "the hand-off block differs from its template"

    def test_caused_by_graph_marks_every_step(self):
        chain = _field(FINDINGS[0], "Causation chain")
        graph = re.findall(r"```\n(.*?)```", chain, re.DOTALL)
        assert graph, "Strict asks for an explicit caused-by graph"
        symptom, *causes = graph[0].rstrip().splitlines()
        assert len(causes) >= 2 and all("caused by:" in step for step in causes), graph[0]
        for step in (symptom, *causes):
            scanned = any(service in step for service in SCANNED)
            basis = "observed" if scanned else r"out of scope|hypothesis"
            assert re.search(basis, step), f"step without its basis: {step}"

    def test_overflow_is_claimed_only_above_the_cap(self):
        cap = int(re.search(r"^\| \*\*Strict\*\*.*≤ (\d+) \|$", SKILL_MD, re.MULTILINE).group(1))
        claimed = re.search(r"\d+ additional issues? moved to Residual Risk", EXAMPLE)
        assert not claimed or len(FINDINGS) >= cap, \
            f"{claimed.group(0)}, yet {len(FINDINGS)} findings are below the cap of {cap}"

    @pytest.mark.parametrize("section, parts", [
        ("Root Cause Hypotheses", ("Confidence:", "Chain:", "Evidence:", "Refuter:", "Next data:")),
        ("Recommendations", ("Owner:", "Effort:", "Expected effect:")),
    ])
    def test_every_numbered_item_is_complete(self, section, parts):
        items = re.split(r"^\d+\. ", _section(section), flags=re.MULTILINE)[1:]
        assert len(items) >= 2, f"{section} has {len(items)} items"
        for item in items:
            missing = [p for p in parts if p not in item]
            assert not missing, f"{section}: {item.splitlines()[0][:60]} lacks {missing}"


# ──────────────────────────────────────────────────────────────────────
class TestHandoffHonesty:
    """The hand-off block goes to incident-postmortem with the request, so an
    unverified mechanism stated as fact propagates into the published RCA."""

    def _handoff(self) -> str:
        m = re.search(r"### Hand-off Protocol\n```\n(.*?)```", EXAMPLE, re.DOTALL)
        assert m, "hand-off block not found"
        return m.group(1)

    def test_blameless_framing_does_not_assert_the_unverified_mechanism(self):
        framing = re.search(r"blameless_framing:(.*?)(?=\n\w+:|\Z)",
                            self._handoff(), re.DOTALL).group(1)
        asserts_cause = re.search(
            r"\b(reduced|caused|introduced|set|lowered)\b", framing, re.IGNORECASE)
        hedged = re.search(r"not established|suspected|NOT\b|unverified|do not write",
                           framing, re.IGNORECASE)
        assert hedged or not asserts_cause, (
            "blameless_framing states the concurrency mechanism as fact while the "
            "report labels it a hypothesis: " + framing.strip()[:160]
        )

    def test_a_measured_observation_is_not_labelled_hypothesis(self):
        """A directly counted fact keeps Confirmed even when its explanation is a
        hypothesis. Downgrading the whole finding invites the reader to discount
        the measurement along with the guess."""
        blocks = re.split(r"^#### \[(?:High|Medium|Low)\] ", EXAMPLE, flags=re.MULTILINE)[1:]
        obs = [b for b in blocks if "lack `trace_id`" in b or "empty `trace_id`" in b]
        assert obs, "expected the observability finding in the example"
        conf = re.search(r"\*\*Confidence:\*\* `?([^`\n]+)`?", obs[0]).group(1)
        assert "Confirmed" in conf, (
            "the 14% figure is counted directly from the scanned logs, so the "
            f"finding is Confirmed; got {conf!r}"
        )
        assert re.search(r"hypothesis", obs[0], re.IGNORECASE), \
            "the proposed cause must still be labelled a hypothesis"

    def test_rollback_is_framed_as_a_test_not_a_cure(self):
        """While causation is unconfirmed, a recommendation promising recovery
        asserts the causal claim the report explicitly withheld."""
        body = _section("Recommendations")
        first = body.strip().splitlines()[0]
        assert re.search(r"roll ?back", first, re.IGNORECASE), \
            "expected rollback as the first recommendation"
        assert re.search(r"test of|hypothesis|if the deploy is|refut", first, re.IGNORECASE), (
            "the rollback must be framed as testing the deploy hypothesis: " + first[:140]
        )
        assert not re.search(r"error rate to 0 within", first), \
            "promises recovery from an unconfirmed cause"

    def test_leading_hypothesis_flags_the_unscanned_source(self):
        lh = re.search(r"leading_hypothesis:(.*?)(?=\n\w+:|\Z)",
                       self._handoff(), re.DOTALL).group(1)
        assert re.search(r"unverified|not scanned|needs corroboration", lh, re.IGNORECASE), \
            "leading_hypothesis must carry its own uncertainty into the post-mortem"


# ──────────────────────────────────────────────────────────────────────
class TestCascadeOneFindingRule:
    """log-cascade-analysis.md: report ONE finding for the cause; symptoms fold in."""

    def test_single_high_availability_finding(self):
        highs = [f["title"] for f in FINDINGS
                 if f["severity"] == "High" and "`availability`" in _field(f, "Category")]
        assert len(highs) == 1, (
            f"expected one High cause finding for a single cascade, found {len(highs)}: "
            f"{highs}. A symptom cluster reported as its own High finding double-counts "
            f"the incident."
        )

    def test_symptom_cluster_is_suppressed_not_dropped(self):
        suppressed = _section("Suppressed Items")
        assert re.search(r"symptom cluster", suppressed, re.IGNORECASE), \
            "the symptom cluster must appear in Suppressed Items with its reason"
        assert re.search(r"re-?open", suppressed, re.IGNORECASE), \
            "suppression must state the condition that re-opens it as a finding"

    def test_finding_ids_are_contiguous_and_match_handoff(self):
        defined = re.findall(r"\*\*ID:\*\* `(LOG-\d+)`", EXAMPLE)
        assert defined == sorted(defined), "finding IDs are out of order"
        assert defined == [f"LOG-{i:03d}" for i in range(1, len(defined) + 1)], \
            f"finding IDs must be contiguous from LOG-001, got {defined}"
        m = re.search(r"top_findings: \[(.*?)\]", EXAMPLE)
        assert m, "hand-off block missing top_findings"
        listed = [x.strip() for x in m.group(1).split(",") if x.strip()]
        assert listed == defined, (
            f"hand-off top_findings {listed} does not match the findings actually "
            f"defined {defined} -- a dangling ID breaks the incident-postmortem hand-off"
        )


# ──────────────────────────────────────────────────────────────────────
class TestConfidenceDiscipline:
    """Gate 6: a link sourced outside the scanned logs is never Confirmed."""

    def test_deploy_attribution_is_not_confirmed(self):
        summary = _section("Summary") + _section("Executive Summary")
        assert not re.search(r"confirmed cause:.*deploy", summary, re.IGNORECASE), \
            ("the Summary claims the deploy as a Confirmed cause, but the deploy "
             "timestamp comes from an un-scanned source")

    def test_deploy_link_labelled_needs_corroboration(self):
        assert re.search(r"needs corroboration", EXAMPLE, re.IGNORECASE), \
            "the out-of-scope deploy link must carry a needs-corroboration label"

    def test_origin_breakdown_counts_the_labels(self):
        m = re.search(r"(\d+) confirmed / (\d+) hypothesis / (\d+) needs.corroboration",
                      _section("Executive Summary"))
        assert m, "Executive Summary must carry an origin breakdown"
        claims = [_field(f, "Confidence") for f in FINDINGS]
        claims += re.findall(r"Confidence: .*", _section("Root Cause Hypotheses"))
        labels = re.findall(r"(Confirmed|Hypothesis — needs corroboration|Hypothesis)\b", " ".join(claims))
        counted = [labels.count(x) for x in ("Confirmed", "Hypothesis", "Hypothesis — needs corroboration")]
        assert [int(g) for g in m.groups()] == counted, f"labels in the report: {labels}"


# ──────────────────────────────────────────────────────────────────────
class TestExampleFollowsCurrentContract:

    def test_execution_status_records_gate_outcomes(self):
        body = _section("Execution Status")
        assert "Gate outcomes" in body, \
            "Execution Status must record which gates fired and in which class"
        assert re.search(r"\b(BLOCK|DEGRADE|WARN|CAP)\b", body), \
            "gate outcomes must name the gate class"

    def test_redaction_reports_the_tool_actually_used(self):
        body = _section("Execution Status")
        assert "redact_log.py" in body, \
            "the example must demonstrate the shipped redactor, not hand-waved redaction"

    def test_no_forbidden_command_demonstrated(self):
        """The example must not teach a form the Command Safety Contract forbids."""
        for bad in ("sed -i", "sort -o ", "gzip app.log", "--vacuum-", "rg --pre"):
            assert bad not in EXAMPLE, f"example demonstrates a forbidden form: {bad}"

    def test_quoted_evidence_is_redacted(self):
        for block in re.findall(r"```\n(.*?)```", EXAMPLE, re.DOTALL):
            assert not re.search(r"Bearer\s+(?!\*\*\*)[A-Za-z0-9._-]{8,}", block), \
                "an evidence block quotes an unredacted bearer token"
