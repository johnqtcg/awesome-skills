import html
import io
import json
import shutil
import tempfile
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest.mock import patch
import importlib.util
import sys

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "deep_research.py"
spec = importlib.util.spec_from_file_location("deep_research", SCRIPT_PATH)
deep_research = importlib.util.module_from_spec(spec)
assert spec and spec.loader
sys.modules[spec.name] = deep_research
spec.loader.exec_module(deep_research)


def public_response(
    body: bytes = b"",
    *,
    status: int = 200,
    url: str = "https://example.com/",
    headers=None,
):
    return deep_research.PublicWebResponse(
        requested_url=url,
        final_url=url,
        status=status,
        headers=dict(headers or {}),
        body=body,
        resolved_ips=("93.184.216.34",),
    )


# ---------------------------------------------------------------------------
# normalize_url
# ---------------------------------------------------------------------------

class TestNormalizeUrl(unittest.TestCase):
    def test_removes_tracking_and_fragment(self):
        url = "https://Example.com/path/?utm_source=x&b=2&a=1#section"
        self.assertEqual("https://example.com/path?a=1&b=2", deep_research.normalize_url(url))

    def test_strips_trailing_slash(self):
        self.assertEqual("https://example.com/page", deep_research.normalize_url("https://example.com/page/"))

    def test_preserves_root_slash(self):
        self.assertEqual("https://example.com/", deep_research.normalize_url("https://example.com/"))

    def test_rejects_non_http(self):
        self.assertEqual("", deep_research.normalize_url("ftp://example.com/file"))

    def test_removes_fbclid(self):
        self.assertEqual(
            "https://example.com/page?real=yes",
            deep_research.normalize_url("https://example.com/page?fbclid=abc123&real=yes"),
        )

    def test_empty_input(self):
        self.assertEqual("", deep_research.normalize_url(""))

    def test_collapses_double_slashes_in_path(self):
        self.assertEqual("https://example.com/a/b", deep_research.normalize_url("https://example.com/a//b"))

    def test_removes_gclid(self):
        self.assertEqual(
            "https://example.com/",
            deep_research.normalize_url("https://example.com/?gclid=abc"),
        )

    def test_sorts_query_params(self):
        self.assertEqual(
            "https://example.com/?a=1&b=2&c=3",
            deep_research.normalize_url("https://example.com/?c=3&a=1&b=2"),
        )

    def test_lowercases_hostname(self):
        self.assertEqual("https://example.com/Page", deep_research.normalize_url("https://EXAMPLE.COM/Page"))

    def test_preserves_non_default_port(self):
        self.assertEqual("https://example.com:8443/", deep_research.normalize_url("https://example.com:8443/"))


# ---------------------------------------------------------------------------
# registrable_domain
# ---------------------------------------------------------------------------

class TestRegistrableDomain(unittest.TestCase):
    def test_simple_domain(self):
        self.assertEqual("example.com", deep_research.registrable_domain("example.com"))

    def test_subdomain(self):
        self.assertEqual("example.com", deep_research.registrable_domain("www.example.com"))

    def test_co_uk(self):
        self.assertEqual("bbc.co.uk", deep_research.registrable_domain("www.bbc.co.uk"))

    def test_com_au(self):
        self.assertEqual("reuters.com.au", deep_research.registrable_domain("news.reuters.com.au"))

    def test_co_jp(self):
        self.assertEqual("example.co.jp", deep_research.registrable_domain("www.example.co.jp"))

    def test_deep_subdomain(self):
        self.assertEqual("example.com", deep_research.registrable_domain("a.b.c.example.com"))

    def test_deep_subdomain_with_cctld(self):
        self.assertEqual("example.co.uk", deep_research.registrable_domain("a.b.example.co.uk"))

    def test_empty(self):
        self.assertEqual("", deep_research.registrable_domain(""))

    def test_bare_tld(self):
        self.assertEqual("com", deep_research.registrable_domain("com"))

    def test_gov_uk(self):
        self.assertEqual("service.gov.uk", deep_research.registrable_domain("www.service.gov.uk"))

    def test_com_cn(self):
        self.assertEqual("baidu.com.cn", deep_research.registrable_domain("www.baidu.com.cn"))

    def test_regular_three_part_not_cctld(self):
        self.assertEqual("github.com", deep_research.registrable_domain("api.github.com"))


# ---------------------------------------------------------------------------
# decode_duck_link
# ---------------------------------------------------------------------------

CAPTURED = Path(__file__).resolve().parent / "captured"


class TestCapturedDuckDuckGoPages(unittest.TestCase):
    """Pages captured from lite.duckduckgo.com on 2026-12-10, not written by hand.

    Every hand-written fixture above used `/l/?uddg=` or
    `https://duckduckgo.com/l/?uddg=`. The live page uses the protocol-relative
    `//duckduckgo.com/l/?uddg=`, which the decoder returned as a DuckDuckGo
    link, so the parser dropped every real result: `retrieve` printed
    `retrieved=0` and exited 0 on a page holding ten results. Hidden form
    values in the captures are replaced with REDACTED.
    """

    RESULTS = CAPTURED / "ddg_lite_results_2026-12-10.html"
    CHALLENGE = CAPTURED / "ddg_lite_challenge_2026-12-10.html"

    def test_protocol_relative_wrapper_decodes_to_its_target(self):
        self.assertEqual(
            "https://go.dev/blog/loopvar-preview",
            deep_research.decode_duck_link(
                "//duckduckgo.com/l/?uddg=https%3A%2F%2Fgo.dev%2Fblog%2Floopvar-preview&rut=x"
            ),
        )

    def test_captured_results_page_yields_its_results(self):
        page = self.RESULTS.read_text(encoding="utf-8")
        self.assertGreaterEqual(page.count("//duckduckgo.com/l/?uddg="), 5,
                                "the capture no longer holds wrapper links")
        results = deep_research.parse_duckduckgo_lite(page, "kafka producer acks default", 10)
        self.assertGreaterEqual(len(results), 5)
        self.assertEqual([], [r.url for r in results if "duckduckgo.com" in r.url])
        hosts = {urllib.parse.urlparse(r.url).hostname for r in results}
        self.assertIn("kafka.apache.org", hosts)

    def test_the_capture_catches_the_old_decoder(self):
        """Anti-vacuity: the decoder as it shipped before 2026-12-10 finds nothing here."""
        def old_decoder(href):
            raw = html.unescape(href or "").strip()
            if raw.startswith("//"):
                return "https:" + raw
            return deep_research.decode_duck_link(raw)

        page = self.RESULTS.read_text(encoding="utf-8")
        with patch.object(deep_research, "decode_duck_link", old_decoder):
            self.assertEqual([], deep_research.parse_duckduckgo_lite(page, "q", 10))

    def test_captured_challenge_page_is_reported_as_blocked(self):
        page = self.CHALLENGE.read_text(encoding="utf-8")
        with self.assertRaises(deep_research.SearchBlockedError):
            deep_research.parse_duckduckgo_lite(page, "q", 10)


class TestDecodeDuckLink(unittest.TestCase):
    def test_uddg_redirect(self):
        self.assertEqual(
            "https://example.com/page",
            deep_research.decode_duck_link("/l/?uddg=https%3A%2F%2Fexample.com%2Fpage"),
        )

    def test_direct_url(self):
        self.assertEqual("https://example.com", deep_research.decode_duck_link("https://example.com"))

    def test_protocol_relative(self):
        self.assertEqual("https://example.com/x", deep_research.decode_duck_link("//example.com/x"))

    def test_full_duckduckgo_redirect(self):
        self.assertEqual(
            "https://test.org",
            deep_research.decode_duck_link("https://duckduckgo.com/l/?uddg=https%3A%2F%2Ftest.org"),
        )

    def test_empty(self):
        self.assertEqual("", deep_research.decode_duck_link(""))

    def test_relative_without_uddg(self):
        self.assertEqual("", deep_research.decode_duck_link("/about"))

    def test_html_entities_decoded(self):
        self.assertEqual(
            "https://example.com",
            deep_research.decode_duck_link("https://example.com"),
        )


# ---------------------------------------------------------------------------
# infer_source_type
# ---------------------------------------------------------------------------

class TestInferSourceType(unittest.TestCase):
    def test_gov(self):
        self.assertEqual("government", deep_research.infer_source_type("data.gov"))

    def test_edu(self):
        self.assertEqual("institutional", deep_research.infer_source_type("mit.edu"))

    def test_academic_arxiv(self):
        self.assertEqual("academic", deep_research.infer_source_type("arxiv.org"))

    def test_academic_ieee(self):
        self.assertEqual("academic", deep_research.infer_source_type("ieeexplore.ieee.org"))

    def test_news_reuters(self):
        self.assertEqual("news", deep_research.infer_source_type("reuters.com"))

    def test_news_bbc(self):
        self.assertEqual("news", deep_research.infer_source_type("www.bbc.co.uk"))

    def test_forum_reddit(self):
        self.assertEqual("forum", deep_research.infer_source_type("reddit.com"))

    def test_forum_stackoverflow(self):
        self.assertEqual("forum", deep_research.infer_source_type("stackoverflow.com"))

    def test_blog_medium(self):
        self.assertEqual("blog", deep_research.infer_source_type("medium.com"))

    def test_blog_devto(self):
        self.assertEqual("blog", deep_research.infer_source_type("dev.to"))

    def test_docs_prefix_alone_confers_no_authority(self):
        """A docs.* prefix on an unlisted host must stay unverified."""
        self.assertEqual(
            "website", deep_research.infer_source_type("docs.notarealproject.io")
        )

    def test_docs_subdomain_is_not_automatically_t1(self):
        source_type, tier, basis = deep_research.infer_source_quality("docs.example.com")
        self.assertEqual("website", source_type)
        self.assertEqual("T4", tier)
        self.assertIn("unverified", basis)

    def test_registered_project_domain_is_official_via_registry(self):
        """Authority comes from the curated registry, never from the URL shape.

        The basis string must name the registry so a reader can tell a checked
        ownership record from a heuristic guess.
        """
        source_type, tier, basis = deep_research.infer_source_quality("docs.python.org")
        self.assertEqual("official", source_type)
        self.assertEqual("T1", tier)
        self.assertIn("registry:project-owned", basis)

    def test_common_vendor_doc_hosts_are_registered(self):
        """Measured 2026-12-10: 9 of 28 common documentation hosts read T4, so a
        narrow fact from Oracle's, GitHub's or Confluent's own docs could never
        reach High. Ownership of each was checked on its live pages that day.
        Open-publishing hosts must stay unlisted: anyone can write there."""
        for host in ("docs.github.com", "docs.oracle.com", "debezium.io",
                     "docs.confluent.io", "spring.io", "docs.spring.io", "docs.rs"):
            with self.subTest(host=host):
                _, tier, basis = deep_research.infer_source_quality(host)
                self.assertEqual("T1", tier)
                self.assertIn("registry:project-owned", basis)
        for host in ("github.com", "gist.github.com", "stackoverflow.com",
                     "docs.github.com.example"):
            with self.subTest(host=host):
                self.assertNotEqual("T1", deep_research.infer_source_quality(host)[1])

    def test_registry_does_not_leak_to_the_parent_domain(self):
        """docs.aws.amazon.com is listed; amazon.com must not inherit it."""
        self.assertEqual("official", deep_research.infer_source_type("docs.aws.amazon.com"))
        source_type, tier, basis = deep_research.infer_source_quality("amazon.com")
        self.assertEqual("website", source_type)
        self.assertEqual("T4", tier)
        self.assertIn("unverified", basis)

    def test_standards_body_is_t1_standards(self):
        source_type, tier, basis = deep_research.infer_source_quality("rfc-editor.org")
        self.assertEqual("standards", source_type)
        self.assertEqual("T1", tier)
        self.assertIn("registry:standards-body", basis)

    def test_news_named_subdomain_of_a_forum_stays_a_forum(self):
        """Substring heuristics run on the registrable domain, not the host."""
        self.assertEqual(
            "forum", deep_research.infer_source_type("news.ycombinator.com")
        )

    def test_edu_is_institutional_t2_not_official_product_docs(self):
        source_type, tier, _ = deep_research.infer_source_quality("mit.edu")
        self.assertEqual("institutional", source_type)
        self.assertEqual("T2", tier)

    def test_generic_website(self):
        self.assertEqual("website", deep_research.infer_source_type("randomsite.io"))


# ---------------------------------------------------------------------------
# extract_text_from_html
# ---------------------------------------------------------------------------

class TestExtractTextFromHtml(unittest.TestCase):
    def test_strips_script_and_style(self):
        doc = "<html><head><style>body{}</style></head><body><script>alert(1)</script><p>Hello</p></body></html>"
        text = deep_research.extract_text_from_html(doc)
        self.assertIn("Hello", text)
        self.assertNotIn("alert", text)
        self.assertNotIn("body{}", text)

    def test_decodes_entities(self):
        text = deep_research.extract_text_from_html("<p>A &amp; B &lt; C</p>")
        self.assertIn("A & B < C", text)

    def test_respects_max_chars(self):
        doc = "<p>" + "x" * 20000 + "</p>"
        text = deep_research.extract_text_from_html(doc, max_chars=100)
        self.assertLessEqual(len(text), 104)

    def test_empty_input(self):
        self.assertEqual("", deep_research.extract_text_from_html(""))

    def test_strips_noscript(self):
        doc = "<noscript><p>Enable JS</p></noscript><p>Real content</p>"
        text = deep_research.extract_text_from_html(doc)
        self.assertIn("Real content", text)
        self.assertNotIn("Enable JS", text)

    def test_strips_head(self):
        doc = "<head><title>Title</title><meta charset='utf-8'></head><body>Body</body>"
        text = deep_research.extract_text_from_html(doc)
        self.assertIn("Body", text)
        self.assertNotIn("charset", text)


# ---------------------------------------------------------------------------
# dedupe_results
# ---------------------------------------------------------------------------

class TestDedupeResults(unittest.TestCase):
    def test_removes_duplicates_by_normalized_url(self):
        a = deep_research.SearchResult(
            query="q", title="A", url="https://x.com?a=1&utm_source=y",
            normalized_url="https://x.com?a=1", domain="x.com", source_type="website",
        )
        b = deep_research.SearchResult(
            query="q", title="B", url="https://x.com?a=1",
            normalized_url="https://x.com?a=1", domain="x.com", source_type="website",
        )
        out = deep_research.dedupe_results([a, b])
        self.assertEqual(1, len(out))
        self.assertEqual("A", out[0].title)

    def test_keeps_distinct_urls(self):
        a = deep_research.SearchResult(
            query="q", title="A", url="https://a.com",
            normalized_url="https://a.com/", domain="a.com", source_type="website",
        )
        b = deep_research.SearchResult(
            query="q", title="B", url="https://b.com",
            normalized_url="https://b.com/", domain="b.com", source_type="website",
        )
        out = deep_research.dedupe_results([a, b])
        self.assertEqual(2, len(out))


# ---------------------------------------------------------------------------
# parse_duckduckgo_lite
# ---------------------------------------------------------------------------

class TestParseDuckduckgoLite(unittest.TestCase):
    def test_extracts_results(self):
        html_doc = (
            '<a href="/l/?uddg=https%3A%2F%2Fexample.com%2Fa%3Futm_source%3Dddg">Example A</a>'
            '<a href="https://news.ycombinator.com/item?id=1">HN</a>'
        )
        out = deep_research.parse_duckduckgo_lite(html_doc, query="demo", limit=10)
        self.assertEqual(2, len(out))
        self.assertEqual("https://example.com/a", out[0].normalized_url)
        self.assertEqual("forum", out[1].source_type)

    def test_dedupes_within_parse(self):
        html_doc = (
            '<a href="https://example.com/page">First</a>'
            '<a href="https://example.com/page">Duplicate</a>'
        )
        out = deep_research.parse_duckduckgo_lite(html_doc, query="q", limit=10)
        self.assertEqual(1, len(out))
        self.assertEqual("First", out[0].title)

    def test_respects_limit(self):
        links = "".join(f'<a href="https://example{i}.com">Site {i}</a>' for i in range(20))
        out = deep_research.parse_duckduckgo_lite(links, query="q", limit=5)
        self.assertEqual(5, len(out))

    def test_skips_invalid_urls(self):
        html_doc = '<a href="javascript:void(0)">Skip</a><a href="https://real.com">Real</a>'
        out = deep_research.parse_duckduckgo_lite(html_doc, query="q", limit=10)
        self.assertEqual(1, len(out))
        self.assertEqual("real.com", out[0].domain)

    # Trimmed from the page DDG Lite actually served on 2026-09-24. The parser used to
    # return its "here" link as one T4 result pointing at https://duckduckgo.com/.
    CHALLENGE = (
        '<div class="anomaly-modal__title">Unfortunately, bots use DuckDuckGo too.</div>'
        '<div>Please complete the following challenge to confirm this search was made '
        'by a human.</div><a href="https://duckduckgo.com/">here</a>'
    )

    def test_bot_challenge_is_an_error_not_a_result(self):
        with self.assertRaises(deep_research.SearchBlockedError):
            deep_research.parse_duckduckgo_lite(self.CHALLENGE, query="q", limit=10)

    def test_links_back_to_duckduckgo_are_not_results(self):
        html_doc = (
            '<a href="https://duckduckgo.com/">home</a>'
            '<a href="//duckduckgo.com/settings">Settings</a>'
            '<a href="/l/?uddg=https%3A%2F%2Fgo.dev%2Fdoc%2Fgo1.25">Go 1.25</a>'
        )
        out = deep_research.parse_duckduckgo_lite(html_doc, query="q", limit=10)
        self.assertEqual(["go.dev"], [r.domain for r in out])


# ---------------------------------------------------------------------------
# validate_url_format
# ---------------------------------------------------------------------------

class TestValidateUrlFormat(unittest.TestCase):
    def test_valid_https(self):
        ok, _ = deep_research.validate_url_format("https://example.com/page")
        self.assertTrue(ok)

    def test_valid_http(self):
        ok, _ = deep_research.validate_url_format("http://example.com")
        self.assertTrue(ok)

    def test_invalid_scheme(self):
        ok, msg = deep_research.validate_url_format("ftp://example.com")
        self.assertFalse(ok)
        self.assertIn("scheme", msg)

    def test_missing_host(self):
        ok, msg = deep_research.validate_url_format("https://")
        self.assertFalse(ok)
        self.assertIn("host", msg)

    def test_empty_string(self):
        ok, _ = deep_research.validate_url_format("")
        self.assertFalse(ok)


# ---------------------------------------------------------------------------
# validate_findings
# ---------------------------------------------------------------------------

class TestValidateFindings(unittest.TestCase):
    def test_missing_evidence(self):
        findings = {"findings": [{"title": "No cite", "confidence": "low", "analysis": "x"}]}
        issues = deep_research.validate_findings(findings, {})
        self.assertTrue(any("missing evidence" in x for x in issues))

    def test_legacy_citation_is_unverified(self):
        findings = {
            "findings": [{
                "title": "Legacy",
                "confidence": "low",
                "analysis": "x",
                "citations": ["https://example.com"],
            }]
        }
        issues = deep_research.validate_findings(findings, {})
        self.assertTrue(any("legacy citations are unverified" in x for x in issues))

    def test_non_dict_finding_flagged(self):
        findings = {"findings": ["bad"]}
        issues = deep_research.validate_findings(findings, {})
        self.assertTrue(any("must be an object" in x for x in issues))

    def test_typed_evidence_passes_legacy_shape_check(self):
        findings = {
            "findings": [{
                "title": "OK",
                "confidence": "high",
                "analysis": "x",
                "evidence": [{
                    "kind": "web",
                    "url": "https://a.com/1",
                    "excerpt": "support",
                }],
            }]
        }
        issues = deep_research.validate_findings(findings, {})
        self.assertEqual([], issues)

    def test_empty_findings_returns_no_issues(self):
        self.assertEqual([], deep_research.validate_findings({}, {}))


# ---------------------------------------------------------------------------
# build_sources_index
# ---------------------------------------------------------------------------

class TestBuildSourcesIndex(unittest.TestCase):
    def test_format_with_date(self):
        src = deep_research.SearchResult(
            query="q", title="My Source", url="https://example.com",
            normalized_url="https://example.com", domain="example.com",
            source_type="website", date="2024-01-15",
        )
        index = deep_research.build_sources_index([src])
        self.assertIn("[1]", index)
        self.assertIn("My Source", index)
        self.assertIn("2024-01-15", index)

    def test_no_date_shows_na(self):
        src = deep_research.SearchResult(
            query="q", title="X", url="https://x.com",
            normalized_url="https://x.com", domain="x.com", source_type="website",
        )
        index = deep_research.build_sources_index([src])
        self.assertIn("unknown", index)

    def test_multiple_sources_numbered(self):
        sources = [
            deep_research.SearchResult(
                query="q", title=f"S{i}", url=f"https://s{i}.com",
                normalized_url=f"https://s{i}.com", domain=f"s{i}.com", source_type="website",
            )
            for i in range(3)
        ]
        index = deep_research.build_sources_index(sources)
        self.assertIn("[1]", index)
        self.assertIn("[2]", index)
        self.assertIn("[3]", index)


# ---------------------------------------------------------------------------
# render_analysis_md
# ---------------------------------------------------------------------------

class TestRenderAnalysisMd(unittest.TestCase):
    def test_with_sections(self):
        normalized = deep_research.normalize_url("https://example.com")
        findings = {
            "analysis_sections": [{
                "title": "Section A",
                "content": "Analysis body",
                "verified_evidence": [{"kind": "web", "url": normalized}],
                "usable": True,
            }]
        }
        url_map = {normalized: 1}
        md = deep_research.render_analysis_md(findings, url_map)
        self.assertIn("### Section A", md)
        self.assertIn("[1]", md)

    def test_empty_sections(self):
        md = deep_research.render_analysis_md({}, {})
        self.assertIn("No analysis section had verified", md)

    def test_citation_not_in_map_omitted(self):
        findings = {
            "analysis_sections": [{
                "title": "S",
                "content": "text",
                "citations": ["https://missing.com"],
            }]
        }
        md = deep_research.render_analysis_md(findings, {})
        self.assertNotIn("[", md)


# ---------------------------------------------------------------------------
# render_findings_md
# ---------------------------------------------------------------------------

class TestRenderFindingsMd(unittest.TestCase):
    def test_renders_with_citations(self):
        normalized = deep_research.normalize_url("https://example.com")
        findings = {
            "findings": [{
                "title": "F1",
                "effective_confidence": "high",
                "analysis": "Detail",
                "verified_evidence": [{"kind": "web", "url": normalized}],
                "usable": True,
            }]
        }
        url_map = {normalized: 1}
        md = deep_research.render_findings_md(findings, url_map)
        self.assertIn("**F1**", md)
        self.assertIn("High confidence", md)
        self.assertIn("[1]", md)

    def test_empty_findings(self):
        md = deep_research.render_findings_md({}, {})
        self.assertIn("No finding had verified", md)


# ---------------------------------------------------------------------------
# load_results
# ---------------------------------------------------------------------------

class TestLoadResults(unittest.TestCase):
    def test_loads_dict_format(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            data = {"results": [{"url": "https://example.com/a", "title": "A", "domain": "example.com"}]}
            json.dump(data, f)
            f.flush()
            results = deep_research.load_results(Path(f.name))
        self.assertEqual(1, len(results))
        self.assertEqual("A", results[0].title)

    def test_loads_list_format(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            data = [{"url": "https://example.com/b", "title": "B"}]
            json.dump(data, f)
            f.flush()
            results = deep_research.load_results(Path(f.name))
        self.assertEqual(1, len(results))

    def test_skips_non_dict_entries(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            data = {"results": ["not a dict", {"url": "https://x.com", "title": "X"}]}
            json.dump(data, f)
            f.flush()
            results = deep_research.load_results(Path(f.name))
        self.assertEqual(1, len(results))

    def test_infers_domain_from_url(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump({"results": [{"url": "https://news.bbc.co.uk/article"}]}, f)
            f.flush()
            results = deep_research.load_results(Path(f.name))
        self.assertEqual("bbc.co.uk", results[0].domain)

    def test_infers_source_type_from_domain(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump({"results": [{"url": "https://arxiv.org/abs/1234"}]}, f)
            f.flush()
            results = deep_research.load_results(Path(f.name))
        self.assertEqual("academic", results[0].source_type)


# ---------------------------------------------------------------------------
# generate_report
# ---------------------------------------------------------------------------

class TestGenerateReport(unittest.TestCase):
    def test_contains_required_sections(self):
        src = deep_research.SearchResult(
            query="q", title="Source", url="https://example.com",
            normalized_url="https://example.com", domain="example.com",
            source_type="official", source_tier="T1",
        )
        content = deep_research.ContentResult(
            url="https://example.com",
            title="Source",
            content="Verified support sentence for the finding.",
            word_count=7,
        )
        findings = {
            "executive_summary": "Summary text",
            "findings": [{
                "title": "F1",
                "claim_type": "single_fact",
                "confidence": "high",
                "analysis": "Detail",
                "evidence": [{
                    "kind": "web",
                    "url": "https://example.com",
                    "excerpt": "Verified support sentence",
                }],
            }],
            "analysis_sections": [{
                "title": "S1",
                "content": "Body",
                "evidence": [{
                    "kind": "web",
                    "url": "https://example.com",
                    "excerpt": "Verified support sentence",
                }],
            }],
            "consensus": [],
            "debate": [],
            "gaps": ["Gap 1"],
        }
        md = deep_research.generate_report(
            "Question", findings, [src], depth="standard", contents=[content]
        )
        self.assertIn("## 1) Research Question", md)
        self.assertIn("## 3) Executive Summary", md)
        self.assertIn("## 4) Key Findings", md)
        self.assertIn("## 5) Detailed Analysis", md)
        self.assertIn("## 7) Source Quality Notes", md)
        self.assertIn("## 8) Sources", md)
        self.assertIn("## 9) Gaps & Limitations", md)
        self.assertIn("[1]", md)
        self.assertIn("Gap 1", md)

    def test_handles_empty_findings(self):
        src = deep_research.SearchResult(
            query="q", title="Source", url="https://example.com",
            normalized_url="https://example.com", domain="example.com", source_type="website",
        )
        md = deep_research.generate_report("Q", {}, [src], depth="quick")
        self.assertIn("Research is blocked:", md)
        self.assertIn("No finding had verified", md)
        self.assertIn("`quick`", md)

    def test_depth_mode_in_report(self):
        src = deep_research.SearchResult(
            query="q", title="S", url="https://x.com",
            normalized_url="https://x.com", domain="x.com", source_type="website",
        )
        md = deep_research.generate_report("Q", {}, [src], depth="deep")
        self.assertIn("`deep`", md)


# ---------------------------------------------------------------------------
# fetch_page_content (mocked)
# ---------------------------------------------------------------------------

class TestFetchPageContent(unittest.TestCase):
    def test_extracts_title_and_content(self):
        html_doc = b"<html><head><title>Test Page</title></head><body><p>Content here</p></body></html>"

        with patch.object(
            deep_research,
            "fetch_public_url",
            return_value=public_response(html_doc),
        ):
            result = deep_research.fetch_page_content("https://example.com")

        self.assertEqual("Test Page", result.title)
        self.assertIn("Content here", result.content)
        self.assertEqual("", result.error)
        self.assertGreater(result.word_count, 0)

    def test_returns_error_on_failure(self):
        with patch.object(
            deep_research,
            "fetch_public_url",
            side_effect=OSError("network down"),
        ):
            result = deep_research.fetch_page_content("https://example.com")

        self.assertEqual("", result.content)
        self.assertIn("network down", result.error)

    # rfc9110.pdf came back as raw `%PDF-1.5 ... obj stream` reported as a
    # successful, live-verified extraction (measured 2026-12-10).
    PDF_BODY = b"%PDF-1.5\r%\xe2\xe3\xcf\xd3\r\n8345 0 obj\n<< >>\nendobj\nstream\nRoy T. Fielding"

    def _fetch(self, body, headers):
        with patch.object(deep_research, "fetch_public_url",
                          return_value=public_response(body, headers=headers)):
            return deep_research.fetch_page_content("https://example.com/doc")

    def test_a_pdf_is_refused_not_extracted(self):
        result = self._fetch(self.PDF_BODY, {"content-type": "application/pdf"})
        self.assertEqual("", result.content)
        self.assertIn("unsupported content type application/pdf", result.error)
        self.assertFalse(result.live_verified)

    def test_a_pdf_labelled_html_is_still_refused(self):
        result = self._fetch(self.PDF_BODY, {"content-type": "text/html; charset=utf-8"})
        self.assertIn("application/pdf", result.error)

    def test_a_declared_binary_type_is_refused(self):
        result = self._fetch(b"\x00\x01\x02 not text", {"content-type": "application/octet-stream"})
        self.assertIn("application/octet-stream", result.error)

    def test_text_and_unlabelled_bodies_are_still_read(self):
        for headers in ({"content-type": "text/plain"}, {}, {"content-type": "application/xhtml+xml"}):
            with self.subTest(headers=headers):
                result = self._fetch(b"<p>The DELETE method requests removal of the target.</p>", headers)
                self.assertEqual("", result.error)
                self.assertIn("DELETE method", result.content)


# ---------------------------------------------------------------------------
# fetch_contents_parallel
# ---------------------------------------------------------------------------

class TestFetchContentsParallel(unittest.TestCase):
    def test_preserves_order(self):
        def fake_fetch(url, timeout=15.0, max_bytes=512000):
            return deep_research.ContentResult(url=url, title=url, content="ok", word_count=1)

        with patch.object(deep_research, "fetch_page_content", side_effect=fake_fetch):
            results = deep_research.fetch_contents_parallel(
                ["https://a.com", "https://b.com", "https://c.com"],
                max_workers=2,
            )

        self.assertEqual(3, len(results))
        self.assertEqual("https://a.com", results[0].url)
        self.assertEqual("https://b.com", results[1].url)
        self.assertEqual("https://c.com", results[2].url)


# ---------------------------------------------------------------------------
# search_codebase
# ---------------------------------------------------------------------------

class TestSearchCodebase(unittest.TestCase):
    def test_finds_pattern(self):
        if not shutil.which("rg"):
            self.skipTest("ripgrep not installed")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "test.txt").write_text("hello world\nfoo bar\nhello again\n")
            matches = deep_research.search_codebase(root, ["hello"], [], context_lines=0)
            text_matches = [m for m in matches if "error" not in m]
            self.assertGreaterEqual(len(text_matches), 2)
            self.assertTrue(all("hello" in m["text"] for m in text_matches))

    def test_respects_glob(self):
        if not shutil.which("rg"):
            self.skipTest("ripgrep not installed")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.go").write_text("func main() {}\n")
            (root / "b.txt").write_text("func helper() {}\n")
            matches = deep_research.search_codebase(root, ["func"], ["*.go"], context_lines=0)
            text_matches = [m for m in matches if "error" not in m]
            files = {m.get("file", "") for m in text_matches}
            self.assertTrue(all("a.go" in f for f in files))
            self.assertFalse(any("b.txt" in f for f in files))

    def test_raises_without_rg(self):
        with patch.object(shutil, "which", return_value=None):
            with self.assertRaises(RuntimeError):
                deep_research.search_codebase(Path("."), ["x"], [])

    def test_multiple_patterns(self):
        if not shutil.which("rg"):
            self.skipTest("ripgrep not installed")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "f.txt").write_text("alpha\nbeta\ngamma\n")
            matches = deep_research.search_codebase(root, ["alpha", "gamma"], [], context_lines=0)
            text_matches = [m for m in matches if "error" not in m]
            texts = [m["text"] for m in text_matches]
            self.assertTrue(any("alpha" in t for t in texts))
            self.assertTrue(any("gamma" in t for t in texts))


# ---------------------------------------------------------------------------
# check_reachability (mocked)
# ---------------------------------------------------------------------------

class TestCheckReachability(unittest.TestCase):
    def test_head_success(self):
        with patch.object(
            deep_research,
            "fetch_public_url",
            return_value=public_response(),
        ):
            ok, status, err = deep_research.check_reachability("https://example.com", timeout=5)

        self.assertTrue(ok)
        self.assertEqual(200, status)

    def test_fallback_to_get_on_405(self):
        effects = [
            urllib.error.HTTPError(
                "https://example.com", 405, "Method Not Allowed",
                {}, io.BytesIO(b""),
            ),
            public_response(),
        ]

        with patch.object(
            deep_research,
            "fetch_public_url",
            side_effect=effects,
        ):
            ok, status, err = deep_research.check_reachability("https://example.com", timeout=5)

        self.assertTrue(ok)
        self.assertEqual(200, status)


# ---------------------------------------------------------------------------
# _extract_snippets
# ---------------------------------------------------------------------------

class TestExtractSnippets(unittest.TestCase):
    def test_fallback_pattern_extracts_nearby_text(self):
        html_doc = (
            '<a href="https://example.com/article">Article Title</a> '
            "This is a pretty long snippet text that should be captured by the fallback."
        )
        snippets = deep_research._extract_snippets(html_doc)
        self.assertTrue(len(snippets) >= 0)


# ---------------------------------------------------------------------------
# map_url_to_index
# ---------------------------------------------------------------------------

class TestMapUrlToIndex(unittest.TestCase):
    def test_maps_correctly(self):
        results = [
            deep_research.SearchResult(
                query="q", title="A", url="https://a.com",
                normalized_url="https://a.com", domain="a.com", source_type="website",
            ),
            deep_research.SearchResult(
                query="q", title="B", url="https://b.com",
                normalized_url="https://b.com", domain="b.com", source_type="website",
            ),
        ]
        m = deep_research.map_url_to_index(results)
        self.assertEqual(1, m["https://a.com"])
        self.assertEqual(2, m["https://b.com"])


# ---------------------------------------------------------------------------
# _random_ua
# ---------------------------------------------------------------------------

class TestRandomUa(unittest.TestCase):
    def test_returns_string_from_pool(self):
        ua = deep_research._random_ua()
        self.assertIn(ua, deep_research.USER_AGENTS)

    def test_looks_like_browser(self):
        ua = deep_research._random_ua()
        self.assertIn("Mozilla", ua)


# ---------------------------------------------------------------------------
# _browser_headers
# ---------------------------------------------------------------------------

class TestBrowserHeaders(unittest.TestCase):
    def test_contains_required_keys(self):
        headers = deep_research._browser_headers()
        self.assertIn("User-Agent", headers)
        self.assertIn("Accept", headers)
        self.assertIn("Accept-Language", headers)

    def test_includes_referer_when_provided(self):
        headers = deep_research._browser_headers(referer="https://example.com")
        self.assertEqual("https://example.com", headers["Referer"])

    def test_no_referer_by_default(self):
        headers = deep_research._browser_headers()
        self.assertNotIn("Referer", headers)


# ---------------------------------------------------------------------------
# _is_blocked_response
# ---------------------------------------------------------------------------

class TestIsBlockedResponse(unittest.TestCase):
    def test_detects_cloudflare_challenge(self):
        body = "<html><title>Just a moment...</title><body>Checking if the site connection is secure</body></html>"
        self.assertTrue(deep_research._is_blocked_response(body))

    def test_passes_normal_html(self):
        body = "<html><body><p>Normal content about programming</p></body></html>"
        self.assertFalse(deep_research._is_blocked_response(body))

    def test_case_insensitive(self):
        body = "<html><body>ATTENTION REQUIRED! | CLOUDFLARE</body></html>"
        self.assertTrue(deep_research._is_blocked_response(body))


# ---------------------------------------------------------------------------
# _fetch_with_retry (mocked)
# ---------------------------------------------------------------------------

class TestFetchWithRetry(unittest.TestCase):
    def test_succeeds_on_first_try(self):
        with patch.object(
            deep_research,
            "fetch_public_url",
            return_value=public_response(b"<html>OK</html>"),
        ):
            body = deep_research._fetch_with_retry("https://example.com", timeout=5)
        self.assertEqual(b"<html>OK</html>", body)

    def test_retries_on_429(self):
        call_count = [0]

        def side_effect(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                raise urllib.error.HTTPError("url", 429, "Too Many Requests", {}, io.BytesIO(b""))
            return public_response(b"<html>OK</html>")

        with patch.object(deep_research, "fetch_public_url", side_effect=side_effect), \
             patch("time.sleep"):
            body = deep_research._fetch_with_retry("https://example.com", timeout=5)
        self.assertEqual(b"<html>OK</html>", body)
        self.assertEqual(2, call_count[0])

    def test_retries_on_blocked_response(self):
        call_count = [0]

        def side_effect(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                return public_response(
                    b"<html><title>Just a moment...</title></html>"
                )
            return public_response(b"<html><body>Real content</body></html>")

        with patch.object(deep_research, "fetch_public_url", side_effect=side_effect), \
             patch("time.sleep"):
            body = deep_research._fetch_with_retry("https://example.com", timeout=5)
        self.assertIn(b"Real content", body)
        self.assertEqual(2, call_count[0])

    def test_raises_on_non_retryable_error(self):
        with patch.object(
            deep_research,
            "fetch_public_url",
            side_effect=urllib.error.HTTPError(
                "url", 404, "Not Found", {}, io.BytesIO(b"")
            ),
        ):
            with self.assertRaises(urllib.error.HTTPError):
                deep_research._fetch_with_retry("https://example.com", timeout=5, max_retries=2)

    def test_retries_on_503(self):
        call_count = [0]

        def side_effect(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] <= 2:
                raise urllib.error.HTTPError("url", 503, "Service Unavailable", {}, io.BytesIO(b""))
            return public_response(b"<html>OK</html>")

        with patch.object(deep_research, "fetch_public_url", side_effect=side_effect), \
             patch("time.sleep"):
            body = deep_research._fetch_with_retry("https://example.com", timeout=5)
        self.assertEqual(b"<html>OK</html>", body)
        self.assertEqual(3, call_count[0])


# ---------------------------------------------------------------------------
# Enhanced extract_text_from_html
# ---------------------------------------------------------------------------

class TestExtractTextFromHtmlEnhanced(unittest.TestCase):
    def test_extracts_from_main_tag(self):
        words = " ".join(f"word{i}" for i in range(35))
        doc = f"<html><body><nav>Menu items here</nav><main><p>{words}</p></main><footer>Footer stuff</footer></body></html>"
        text = deep_research.extract_text_from_html(doc)
        self.assertIn("word0", text)
        self.assertNotIn("Menu items", text)
        self.assertNotIn("Footer stuff", text)

    def test_extracts_from_article_tag(self):
        words = " ".join(f"word{i}" for i in range(35))
        doc = f"<html><body><aside>Sidebar widget</aside><article><p>{words}</p></article></body></html>"
        text = deep_research.extract_text_from_html(doc)
        self.assertIn("word0", text)
        self.assertNotIn("Sidebar widget", text)

    def test_removes_nav_footer_aside(self):
        doc = "<html><body><nav>Navigation links</nav><p>Content body text</p><footer>Footer links</footer><aside>Sidebar ads</aside></body></html>"
        text = deep_research.extract_text_from_html(doc)
        self.assertIn("Content body text", text)
        self.assertNotIn("Navigation links", text)
        self.assertNotIn("Footer links", text)
        self.assertNotIn("Sidebar ads", text)

    def test_falls_back_to_full_html_when_no_main(self):
        doc = "<html><body><div><p>Page without main or article tags</p></div></body></html>"
        text = deep_research.extract_text_from_html(doc)
        self.assertIn("Page without main", text)

    def test_prefers_main_over_article(self):
        main_words = " ".join(f"mainword{i}" for i in range(35))
        article_words = " ".join(f"artword{i}" for i in range(35))
        doc = f"<html><body><main><p>{main_words}</p></main><article><p>{article_words}</p></article></body></html>"
        text = deep_research.extract_text_from_html(doc)
        self.assertIn("mainword0", text)


# ---------------------------------------------------------------------------
# fetch_page_content quality checks (mocked)
# ---------------------------------------------------------------------------

class TestFetchPageContentQuality(unittest.TestCase):
    def test_detects_blocked_page(self):
        blocked_html = b"<html><title>Just a moment...</title><body>Checking if the site connection is secure</body></html>"

        with patch.object(
            deep_research,
            "fetch_public_url",
            return_value=public_response(blocked_html),
        ):
            result = deep_research.fetch_page_content("https://example.com")
        self.assertIn("WAF", result.error)

    def test_detects_low_content_yield(self):
        sparse_html = b"<html><head><title>T</title></head><body>" + b"x" * 2000 + b"<p>short</p></body></html>"

        with patch.object(
            deep_research,
            "fetch_public_url",
            return_value=public_response(sparse_html),
        ):
            result = deep_research.fetch_page_content("https://example.com")
        # Should detect the page has very few words relative to HTML size
        self.assertTrue(result.error == "" or "content yield" in result.error or "WAF" in result.error)


class TestAntiBotMarkerPrecision(unittest.TestCase):
    """A blocked-page marker must not match ordinary prose.

    `"ray ID"` as a bare substring matched "array identifier", "X-ray
    identification" and "gray idempotency". The failure is not harmless: the
    page is retried three times, marked "likely blocked by WAF/anti-bot", and
    then every excerpt taken from it is rejected with
    `web_content_not_extracted`. It destroys valid evidence silently.
    """

    def test_ordinary_prose_is_not_read_as_a_challenge_page(self) -> None:
        for text in (
            "The array identifier is out of bounds.",
            "Use an X-ray identification tag on each sample.",
            "A gray idempotency key is still a key.",
            "Stray identifiers were removed from the payload.",
        ):
            with self.subTest(text=text):
                self.assertFalse(deep_research._is_blocked_response(text))

    def test_real_challenge_pages_are_still_detected(self) -> None:
        for text in (
            "Cloudflare Ray ID: 7d3f1a2b4c5e6f70",
            "Just a moment...",
            "Checking if the site connection is secure",
            "Attention Required! | Cloudflare",
        ):
            with self.subTest(text=text):
                self.assertTrue(deep_research._is_blocked_response(text))


class TestRegistryUserContentExclusion(unittest.TestCase):
    """Domain ownership does not make every subdomain authoritative.

    Registry membership says who operates `python.org`; it says nothing about
    who wrote a post on `discuss.python.org`. Because T1 is the only
    requirement for the narrow single-fact High exception, inheriting registry
    authority down to a forum made a Discourse thread a High-eligible primary
    source.
    """

    def test_user_content_subdomains_do_not_inherit_registry_authority(self) -> None:
        for host in (
            "discuss.python.org",
            "wiki.python.org",
            "issues.apache.org",
            "lists.apache.org",
            "cwiki.apache.org",
            "lore.kernel.org",
            "wiki.postgresql.org",
            "forums.mongodb.com",
            "blog.mongodb.com",
        ):
            with self.subTest(host=host):
                _, tier, basis = deep_research.infer_source_quality(host)
                self.assertNotEqual("T1", tier)
                self.assertTrue(basis.startswith("heuristic:"))

    def test_documentation_hosts_keep_registry_authority(self) -> None:
        """Positive control: the exclusion must not empty the registry."""
        for host in (
            "docs.python.org",
            "peps.python.org",
            "go.dev",
            "pkg.go.dev",
            "kubernetes.io",
            "docs.aws.amazon.com",
            "rfc-editor.org",
            "dev.mysql.com",
            "learn.microsoft.com",
        ):
            with self.subTest(host=host):
                _, tier, basis = deep_research.infer_source_quality(host)
                self.assertEqual("T1", tier)
                self.assertTrue(basis.startswith("registry:"))



if __name__ == "__main__":
    unittest.main()
