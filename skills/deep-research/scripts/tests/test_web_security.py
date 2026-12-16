"""Security boundaries for all deep-research Web egress."""

import contextlib
import importlib.util
import io
import json
import socket
import sys
import tempfile
import unittest
# Guards added after an audit found 14 of 18 raises in web.py never executing.
# Each test below fires exactly one of them; without a test that reaches the
# raise, deleting the guard is a silent no-op on a green suite.
from pathlib import Path
from unittest.mock import patch

LIB = (
    Path(__file__).resolve().parents[1]
    / "deep_research_lib"
    / "web.py"
)
spec = importlib.util.spec_from_file_location("deep_research_web_security", LIB)
web = importlib.util.module_from_spec(spec)
assert spec and spec.loader
sys.modules[spec.name] = web
spec.loader.exec_module(web)

SCRIPT = Path(__file__).resolve().parents[1] / "deep_research.py"
_cli_spec = importlib.util.spec_from_file_location("deep_research_network_tests", SCRIPT)
deep_research = importlib.util.module_from_spec(_cli_spec)
assert _cli_spec and _cli_spec.loader
sys.modules[_cli_spec.name] = deep_research
_cli_spec.loader.exec_module(deep_research)


def _no_dns(*_args, **_kwargs):
    raise socket.gaierror(8, "nodename nor servname provided, or not known")


def _dns_except(dead_host: str):
    def resolve(host, *_args, **_kwargs):
        if host == dead_host:
            _no_dns()
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
    return resolve


class TestPublicTargetPolicy(unittest.TestCase):
    def test_rejects_non_http_schemes_and_credentials(self) -> None:
        for url in (
            "file:///etc/hosts",
            "ftp://example.com/archive",
            "gopher://example.com/1",
            "http://user:pass@example.com/",
        ):
            with self.subTest(url=url):
                with self.assertRaises(web.UnsafeWebTargetError):
                    web.resolve_public_target(url)

    def test_rejects_literal_non_public_addresses(self) -> None:
        for url in (
            "http://127.0.0.1/",
            "http://10.0.0.1/",
            "http://169.254.169.254/latest/meta-data/",
            "http://[::1]/",
            "http://[fe80::1]/",
            "http://0.0.0.0/",
            "http://224.0.0.1/",
        ):
            with self.subTest(url=url):
                with self.assertRaises(web.UnsafeWebTargetError):
                    web.resolve_public_target(url)

    def test_rejects_hostname_if_any_dns_answer_is_non_public(self) -> None:
        with patch.object(
            web,
            "_resolve_addresses",
            return_value=("93.184.216.34", "169.254.169.254"),
        ):
            with self.assertRaises(web.UnsafeWebTargetError):
                web.resolve_public_target("https://example.com/path")


class TestSafeRedirectAndPinning(unittest.TestCase):
    def test_redirect_is_revalidated_before_second_request(self) -> None:
        redirect = web.HopResponse(
            status=302,
            reason="Found",
            headers={"location": "http://169.254.169.254/latest/meta-data/"},
            body=b"",
        )
        with patch.object(
            web,
            "_resolve_addresses",
            return_value=("93.184.216.34",),
        ), patch.object(
            web,
            "_request_target",
            return_value=redirect,
        ) as request:
            with self.assertRaises(web.UnsafeWebTargetError):
                web.fetch_public_url("https://example.com/start")
        request.assert_called_once()

    def test_connection_uses_the_validated_ip(self) -> None:
        response = web.HopResponse(
            status=200,
            reason="OK",
            headers={"content-type": "text/html"},
            body=b"<html>safe</html>",
        )
        with patch.object(
            web,
            "_resolve_addresses",
            return_value=("93.184.216.34",),
        ), patch.object(
            web,
            "_request_target",
            return_value=response,
        ) as request:
            result = web.fetch_public_url("https://example.com/page")
        self.assertEqual(("93.184.216.34",), result.resolved_ips)
        self.assertEqual(
            "93.184.216.34",
            request.call_args.kwargs["connect_ip"],
        )





class TestPreviouslyUncoveredGuards(unittest.TestCase):
    """One test per guard that a coverage trace showed never executing.

    A guard with no test that reaches it can be deleted without turning the
    suite red, which is the same as not having it. Each case below was
    confirmed to fail when its guard is removed.
    """

    def test_localhost_and_dotted_localhost_are_rejected(self) -> None:
        for url in ("http://localhost/", "http://app.localhost/", "https://LOCALHOST/x"):
            with self.subTest(url=url):
                with self.assertRaises(web.UnsafeWebTargetError) as ctx:
                    web.resolve_public_target(url)
                self.assertIn("non-public", str(ctx.exception))

    def test_ipv4_mapped_ipv6_literals_are_rejected(self) -> None:
        """`::ffff:127.0.0.1` is loopback wearing an IPv6 costume.

        Honest scope note: on current CPython this passes with or without the
        `_canonical_ip` unwrap, because `IPv6Address.is_global` already
        delegates for mapped addresses. It is a version-independence check on
        the outcome, not proof that the unwrap is load-bearing. The assertion
        that does pin the unwrap is `test_mapped_literal_pins_the_ipv4_form`.
        """
        for url in (
            "http://[::ffff:127.0.0.1]/",
            "http://[::ffff:169.254.169.254]/latest/meta-data/",
            "http://[::ffff:10.0.0.1]/",
        ):
            with self.subTest(url=url):
                with self.assertRaises(web.UnsafeWebTargetError):
                    web.resolve_public_target(url)

    def test_mapped_literal_pins_the_ipv4_form(self) -> None:
        """The unwrap decides which address string the socket is pinned to.

        Deleting `_canonical_ip`'s ipv4_mapped branch makes this fail: the
        target would carry `::ffff:8.8.8.8`, so the connection would be opened
        over a different address family than the one that was validated.
        """
        target = web.resolve_public_target("http://[::ffff:8.8.8.8]/x")
        self.assertEqual(("8.8.8.8",), target.addresses)

    def test_malformed_target_is_rejected_before_any_lookup(self) -> None:
        with self.assertRaises(web.UnsafeWebTargetError):
            web.resolve_public_target("http://example.com:not-a-port/")

    def test_hostname_is_required(self) -> None:
        with self.assertRaises(web.UnsafeWebTargetError) as ctx:
            web.resolve_public_target("http:///just-a-path")
        self.assertIn("hostname", str(ctx.exception))

    def test_unresolvable_hostname_fails_closed(self) -> None:
        with patch.object(web.socket, "getaddrinfo", side_effect=web.socket.gaierror("nope")):
            with self.assertRaises(web.UnsafeWebTargetError) as ctx:
                web.resolve_public_target("https://example.com/")
        self.assertIn("unable to resolve", str(ctx.exception))

    def test_empty_resolution_fails_closed(self) -> None:
        """An empty answer must not read as "nothing disallowed, proceed"."""
        with patch.object(web.socket, "getaddrinfo", return_value=[]):
            with self.assertRaises(web.UnsafeWebTargetError) as ctx:
                web.resolve_public_target("https://example.com/")
        self.assertIn("did not resolve", str(ctx.exception))

    def test_public_hostname_still_resolves(self) -> None:
        """Positive control: the guards above must not reject everything.

        Without this, returning `raise` unconditionally would satisfy every
        negative test in this class and read as a hardened boundary.
        """
        answer = [(web.socket.AF_INET, web.socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        with patch.object(web.socket, "getaddrinfo", return_value=answer):
            target = web.resolve_public_target("https://example.com/path")
        self.assertIn("93.184.216.34", str(target))



class TestNetworkAvailability(unittest.TestCase):
    """No DNS is an environment, not an unsafe target, and must cost no budget.

    Measured 2026-12-10 in Claude Code's sandbox: the host's WebSearch/WebFetch
    work through its proxy, but scripts get no DNS. `retrieve` spent a
    retrieval call per query on "unable to resolve", and `fetch-content`
    reported the same failure as "unsafe Web target".
    """

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.session = self.root / "plan.json"
        deep_research.initialize_session(
            self.session,
            deep_research.plan_research("network availability", explicit_mode="quick"),
        )

    def _usage(self) -> dict:
        return json.loads(self.session.read_text(encoding="utf-8"))["usage"]

    def _run(self, *argv: str):
        args = deep_research.build_parser().parse_args(list(argv))
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rc = int(args.func(args))
        return rc, err.getvalue()

    def test_an_unresolvable_host_has_its_own_error_type(self) -> None:
        with patch("socket.getaddrinfo", _no_dns):
            with self.assertRaises(web.WebTargetUnresolvedError) as caught:
                web.resolve_public_target("https://go.dev/doc/")
        # Still a refusal before any budget is reserved.
        self.assertIsInstance(caught.exception, web.UnsafeWebTargetError)

    def test_retrieve_without_dns_reserves_nothing(self) -> None:
        with patch("socket.getaddrinfo", _no_dns):
            rc, err = self._run("retrieve", "--session", str(self.session),
                                "--query", "a", "--query", "b",
                                "--output", str(self.root / "results.json"))
        self.assertEqual(2, rc)
        self.assertIn("Nothing was reserved", err)
        self.assertEqual(0, self._usage()["retrieval_calls"])

    def test_fetch_without_dns_says_so_and_reserves_nothing(self) -> None:
        with patch("socket.getaddrinfo", _no_dns), \
                patch.object(deep_research, "fetch_contents_parallel") as fetch:
            rc, err = self._run("fetch-content", "--session", str(self.session),
                                "--url", "https://go.dev/a", "--url", "https://kubernetes.io/b",
                                "--output", str(self.root / "content.json"))
        self.assertEqual(2, rc)
        self.assertIn("cannot fetch", err)
        self.assertNotIn("unsafe Web target", err)
        fetch.assert_not_called()
        self.assertEqual(0, self._usage()["content_extractions"])

    def test_one_dead_host_costs_only_its_own_entry(self) -> None:
        fresh = deep_research.ContentResult(url="https://go.dev/a", title="t",
                                            content="enough words here", word_count=3)
        with patch("socket.getaddrinfo", _dns_except("dead.example")), \
                patch.object(deep_research, "fetch_contents_parallel",
                             return_value=[fresh]) as fetch:
            rc, _ = self._run("fetch-content", "--session", str(self.session),
                              "--url", "https://go.dev/a", "--url", "https://dead.example/b",
                              "--output", str(self.root / "content.json"))
        self.assertEqual(0, rc)
        self.assertEqual(["https://go.dev/a"], fetch.call_args[0][0])
        items = json.loads((self.root / "content.json").read_text())["items"]
        errors = {i["url"]: i["error"] for i in items}
        self.assertIn("unable to resolve", errors["https://dead.example/b"])
        self.assertEqual(1, self._usage()["content_extractions"])

    def test_an_unsafe_target_still_refuses_the_whole_batch(self) -> None:
        with patch("socket.getaddrinfo", _dns_except("none")), \
                patch.object(deep_research, "fetch_contents_parallel") as fetch:
            rc, err = self._run("fetch-content", "--session", str(self.session),
                                "--url", "https://go.dev/a", "--url", "http://127.0.0.1/secret",
                                "--output", str(self.root / "content.json"))
        self.assertEqual(2, rc)
        self.assertIn("unsafe Web target", err)
        fetch.assert_not_called()
        self.assertEqual(0, self._usage()["content_extractions"])

    def test_live_verification_without_dns_spends_nothing(self) -> None:
        findings = {"findings": [{"evidence": [{"kind": "web", "url": "https://go.dev/a"}]}]}
        with patch("socket.getaddrinfo", _no_dns), \
                patch.object(deep_research, "fetch_contents_parallel") as fetch:
            with self.assertRaises(deep_research.NetworkUnavailableError):
                deep_research._live_verify_web_contents(
                    findings, [], session_path=self.session, timeout=3)
        fetch.assert_not_called()
        self.assertEqual(0, self._usage()["live_verifications"])

    def test_a_cited_unsafe_url_is_still_judged_per_url(self) -> None:
        """Refusing a cited private URL is a verdict on that URL, not a reason
        to abort the whole verification."""
        findings = {"findings": [{"evidence": [{"kind": "web", "url": "http://127.0.0.1/x"}]}]}
        with patch.object(deep_research, "fetch_contents_parallel", return_value=[]) as fetch:
            deep_research._live_verify_web_contents(
                findings, [], session_path=self.session, timeout=3)
        fetch.assert_called_once()

    def test_every_query_parsing_to_zero_results_is_an_error(self) -> None:
        with patch.object(deep_research, "assert_network_reachable", lambda urls: None), \
                patch.object(deep_research, "fetch_duckduckgo_lite", return_value=[]):
            rc, _ = self._run("retrieve", "--session", str(self.session),
                              "--query", "a", "--query", "b",
                              "--output", str(self.root / "results.json"))
        self.assertEqual(2, rc)
        errors = json.loads((self.root / "results.json").read_text())["retrieval_errors"]
        self.assertTrue(any("zero results" in e for e in errors), errors)


class TestOutboundQueryHygiene(unittest.TestCase):
    """A search query leaves the machine; a pasted error line can carry a secret.

    The credential samples are assembled at run time so this file never holds
    a string a secret scanner reads as a live token.
    """

    SHAPES = {
        "URL with a password": "dial tcp: postgres://app:" + "s3cretpw" + "@db.internal:5432 refused",
        "private key": "-----BEGIN " + "RSA PRIVATE KEY-----",
        "AWS access key ID": "InvalidClientTokenId " + "AKIA" + "ABCDEFGHIJKLMNOP",
        "GitHub token": "bad credentials " + "ghp_" + "a1B2" * 9,
        "Slack token": "invalid_auth " + "xoxb-" + "1234567890-abcdef",
        "bearer token": "401 Authorization: Bearer " + "abcDEF123456" * 2,
        "JWT": "token expired " + "eyJ" + "hbGciOiJIUzI1" + "." + "eyJzdWIiOiIxMjM0" + "." + "SflKxwRJSMeKKF2QT4",
        "secret assignment": "startup failed DB_PASSWORD=" + "hunter2hunter2",
    }

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.session = self.root / "plan.json"
        deep_research.initialize_session(
            self.session,
            deep_research.plan_research("query hygiene", explicit_mode="quick"),
        )

    def _run(self, *argv: str):
        args = deep_research.build_parser().parse_args(list(argv))
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rc = int(args.func(args))
        return rc, err.getvalue()

    def test_each_credential_shape_is_named(self) -> None:
        for label, query in self.SHAPES.items():
            with self.subTest(label=label):
                problem = web.outbound_query_problem(query)
                self.assertIsNotNone(problem)
                self.assertIn(label, problem)

    def test_ordinary_queries_about_credentials_pass(self) -> None:
        for query in (
            "password hashing bcrypt cost factor",
            "DB_PASSWORD environment variable docker compose",
            "postgres connection string format user password host",
            "RFC 6750 bearer token usage",
            "api_key rotation best practice",
            "nginx 404 not found location block",
            "golang context deadline exceeded grpc",
        ):
            with self.subTest(query=query):
                self.assertIsNone(web.outbound_query_problem(query))

    def test_retrieve_refuses_before_reserving_or_sending(self) -> None:
        with patch.object(deep_research, "assert_network_reachable", lambda urls: None), \
                patch.object(deep_research, "fetch_duckduckgo_lite") as search:
            rc, err = self._run("retrieve", "--session", str(self.session),
                                "--query", "go grpc keepalive",
                                "--query", self.SHAPES["URL with a password"],
                                "--output", str(self.root / "results.json"))
        self.assertEqual(2, rc)
        self.assertIn("third-party engine", err)
        search.assert_not_called()
        self.assertEqual(0, json.loads(self.session.read_text())["usage"]["retrieval_calls"])
        self.assertFalse((self.root / "results.json").exists())

    def test_quick_check_refuses_before_writing_a_session(self) -> None:
        workdir = self.root / "qc"
        with patch.object(deep_research, "fetch_duckduckgo_lite") as search:
            rc, err = self._run("quick-check", "--request", self.SHAPES["secret assignment"],
                                "--claim", "x", "--workdir", str(workdir))
        self.assertEqual(2, rc)
        self.assertIn("third-party engine", err)
        search.assert_not_called()
        self.assertFalse((workdir / "session.json").exists())

    def test_quick_check_with_explicit_urls_sends_no_query(self) -> None:
        """With --url the request is never searched, so it is not screened."""
        with patch.object(deep_research, "split_resolvable",
                          side_effect=deep_research.NetworkUnavailableError("no dns")):
            rc, err = self._run("quick-check", "--request", self.SHAPES["secret assignment"],
                                "--claim", "x", "--url", "https://go.dev/doc/",
                                "--workdir", str(self.root / "qc2"))
        self.assertEqual(2, rc)
        self.assertNotIn("third-party engine", err)


if __name__ == "__main__":
    unittest.main()
