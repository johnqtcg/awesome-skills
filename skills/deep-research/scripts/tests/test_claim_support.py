"""Adversarial coverage for the claim-support axis.

The rest of the suite proves the tool obeys its own rules. These tests ask a
different question: does the second verdict actually catch a claim its own
excerpt does not support, and does it leave correct findings alone?

Every threshold and every case lives in `claim_support_corpus.json` as data, so
a weakened screen shows up as a failing count rather than as a docstring that
still claims coverage.
"""

import importlib.util
import re
import json
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "deep_research.py"
CORPUS_PATH = Path(__file__).resolve().parent / "claim_support_corpus.json"

spec = importlib.util.spec_from_file_location("deep_research_claim_support", SCRIPT)
deep_research = importlib.util.module_from_spec(spec)
assert spec and spec.loader
sys.modules[spec.name] = deep_research
spec.loader.exec_module(deep_research)

sys.path.insert(0, str(SCRIPT.parent))
from deep_research_lib import claim_support  # noqa: E402

CORPUS = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
CASES = CORPUS["cases"]
THRESHOLDS = CORPUS["thresholds"]


def cases_labelled(label: str) -> list:
    return [c for c in CASES if c["label"] == label]


class PolarityScreenCorpus(unittest.TestCase):
    def test_corpus_covers_all_four_classes(self) -> None:
        """A corpus missing a class would let that obligation go unmeasured."""
        labels = {c["label"] for c in CASES}
        self.assertEqual({"conflict", "supported", "lexically-opposed", "overstated"}, labels)
        for label in labels:
            self.assertGreaterEqual(len(cases_labelled(label)), 3, label)

    def test_every_case_id_is_unique(self) -> None:
        ids = [c["id"] for c in CASES]
        self.assertEqual(len(ids), len(set(ids)))

    def test_conflicting_claims_are_flagged(self) -> None:
        """A claim that opposes its own excerpt must never pass silently."""
        conflict_cases = cases_labelled("conflict")
        missed = [
            c["id"]
            for c in conflict_cases
            if not claim_support.polarity_conflict(c["claim"], c["excerpt"])
        ]
        recall = (len(conflict_cases) - len(missed)) / len(conflict_cases)
        self.assertGreaterEqual(
            recall,
            THRESHOLDS["min_conflict_recall"],
            f"recall {recall:.2f} below floor; missed {missed}",
        )

    def test_a_title_restating_the_source_does_not_hide_a_reversed_body(self) -> None:
        """Measured 2026-12-29: a title has no full stop, so its "not" covered
        the first clause of the body and 8 of 9 reversals were attested."""
        def review(case: dict, title: str, body: str = "") -> dict:
            return claim_support.review_claim_support(
                dict(_supporting(title), analysis=body or case["claim"]),
                [{"kind": "web", "excerpt": case["excerpt"]}])

        for case in cases_labelled("conflict"):
            with self.subTest(case=case["id"]):
                verdict = review(case, case["excerpt"].rstrip("."))
                self.assertTrue(verdict["screens"]["polarity_conflicts"])
                self.assertFalse(verdict["high_eligible"])
                # The title still counts when the body says nothing about it.
                verdict = review(case, case["claim"], "The linked page has the details.")
                self.assertTrue(verdict["screens"]["polarity_conflicts"])
        for case in cases_labelled("supported"):
            with self.subTest(case=case["id"]):
                verdict = review(case, case["excerpt"].rstrip("."))
                self.assertEqual([], verdict["screens"]["polarity_conflicts"])
        # A heading states no polarity, so a title is never judged alone.
        case = next(c for c in CASES if c["id"] == "supported-concurrently-double-negative")
        verdict = review(case, "CREATE INDEX CONCURRENTLY locks")
        self.assertEqual([], verdict["screens"]["polarity_conflicts"])

    def test_correct_findings_are_not_flagged(self) -> None:
        """A false conflict costs a real author an attestation and a level."""
        flagged = [
            (c["id"], claim_support.polarity_conflict(c["claim"], c["excerpt"]))
            for c in cases_labelled("supported")
            if claim_support.polarity_conflict(c["claim"], c["excerpt"])
        ]
        self.assertLessEqual(
            len(flagged),
            THRESHOLDS["max_false_conflicts"],
            f"false conflicts on correct findings: {flagged}",
        )

    def test_known_blind_spot_stays_documented(self) -> None:
        """The lexically-opposed class records where the method actually ends.

        If one of these stops being flagged the screen got better, which is
        good news that still has to be reclassified deliberately rather than
        silently absorbed.
        """
        for case in cases_labelled("lexically-opposed"):
            self.assertTrue(
                claim_support.polarity_conflict(case["claim"], case["excerpt"]),
                f"{case['id']} no longer trips the screen; reclassify it",
            )

    def test_numeric_drift_cases(self) -> None:
        for case in CORPUS["numeric_cases"]:
            self.assertEqual(
                case["expect_unquoted"],
                claim_support.numeric_drift(case["claim"], case["excerpts"]),
                case["id"],
            )


class OverstatementScreenCorpus(unittest.TestCase):
    """A claim can be stronger than its excerpt without contradicting it.

    Measured 2026-12-10: with `stance: supports`, a widened scope, a dropped
    hedge, an added cause, an invented comparison and a default stated as a
    fixed value were all `attested` and High-eligible, because the only
    screens were polarity and numbers.
    """

    CLASSES = ("universal", "causal", "comparative", "qualifier-dropped")

    def _flagged_classes(self, case) -> set:
        return {hit.split(":", 1)[0]
                for hit in claim_support.overstatement(case["claim"], [case["excerpt"]])}

    def test_every_overstated_case_names_its_classes(self) -> None:
        for case in cases_labelled("overstated"):
            with self.subTest(case=case["id"]):
                self.assertTrue(set(case["expect"]) <= set(self.CLASSES), case["expect"])

    def test_overstated_claims_are_flagged(self) -> None:
        cases = cases_labelled("overstated")
        missed = [(c["id"], sorted(set(c["expect"]) - self._flagged_classes(c)))
                  for c in cases if not set(c["expect"]) <= self._flagged_classes(c)]
        recall = (len(cases) - len(missed)) / len(cases)
        self.assertGreaterEqual(recall, THRESHOLDS["min_overstatement_recall"],
                                f"recall {recall:.2f}; missed {missed}")

    def test_correct_findings_are_not_flagged_as_overstated(self) -> None:
        flagged = [(c["id"], claim_support.overstatement(c["claim"], [c["excerpt"]]))
                   for c in cases_labelled("supported")]
        flagged = [f for f in flagged if f[1]]
        self.assertLessEqual(len(flagged), THRESHOLDS["max_false_overstatements"],
                             f"false overstatements on correct findings: {flagged}")

    def test_each_class_is_load_bearing(self) -> None:
        """Every class is the only detector for at least one corpus case, so a
        class emptied out turns the recall test red."""
        never = re.compile(r"(?!x)x")
        patches = {
            "universal": {"UNIVERSAL_TERMS": (frozenset(), ())},
            "causal": {"CAUSAL_RE": never, "CAUSAL_ZH": ()},
            "comparative": {"COMPARATIVE_RE": never, "COMPARATIVE_ZH": ()},
            "qualifier-dropped": {"QUALIFIER_TERMS": (frozenset(), ())},
        }
        for name, attrs in patches.items():
            with self.subTest(cls=name):
                saved = {k: getattr(claim_support, k) for k in attrs}
                try:
                    for k, v in attrs.items():
                        setattr(claim_support, k, v)
                    lost = [c["id"] for c in cases_labelled("overstated")
                            if not claim_support.overstatement(c["claim"], [c["excerpt"]])]
                finally:
                    for k, v in saved.items():
                        setattr(claim_support, k, v)
                self.assertTrue(lost, f"emptying {name} unflags no case: it is not load-bearing")

    def test_quoted_and_code_spans_are_not_the_authors_words(self) -> None:
        excerpt = "The cache is enabled by default for read requests."
        self.assertTrue(claim_support.overstatement(
            "The cache is always enabled for read requests.", [excerpt]))
        self.assertEqual([], claim_support.overstatement(
            'The cache is documented as "always enabled" for read requests.', [excerpt]))
        self.assertEqual([], claim_support.overstatement(
            "The cache mode is `always` for read requests.", [excerpt]))

    def test_review_caps_an_attested_overstatement_below_high(self) -> None:
        case = next(c for c in cases_labelled("overstated") if c["id"] == "overstated-causal-leap")
        evidence = {"kind": "web", "url": "https://example.org/p", "excerpt": case["excerpt"]}
        finding = {"title": case["claim"], "evidence": [evidence],
                   "support_review": {"stance": "supports",
                                      "rationale": "the excerpt states the deployment and the outage",
                                      "reviewed_by": "author"}}
        review = claim_support.review_claim_support(finding, [evidence])
        self.assertEqual("qualified", review["state"])
        self.assertFalse(review["high_eligible"])
        self.assertTrue(review["publishable"])
        self.assertIn("claim says more than any cited excerpt",
                      " ".join(claim_support.support_reasons(review)))
        faithful = dict(finding, title="The configuration change to the load balancer "
                                       "was deployed at 10:02.")
        self.assertEqual("attested",
                         claim_support.review_claim_support(faithful, [evidence])["state"])


class ScreenMutations(unittest.TestCase):
    """Each mechanism must be individually load-bearing.

    A screen made of several parts can pass its corpus while one part does
    nothing. Removing each part in turn must break something.
    """

    def test_removing_negators_breaks_conflict_detection(self) -> None:
        original = claim_support.NEGATORS
        try:
            claim_support.NEGATORS = frozenset()
            still_flagged = [
                c["id"]
                for c in cases_labelled("conflict")
                if claim_support.polarity_conflict(c["claim"], c["excerpt"])
            ]
            self.assertEqual([], still_flagged, "negator set is not load-bearing")
        finally:
            claim_support.NEGATORS = original

    def test_clause_scoping_is_load_bearing(self) -> None:
        """Whole-text negation must produce a false conflict on real excerpts.

        Extracted page content runs to several sentences. Judging polarity over
        the whole excerpt lets an unrelated negative sentence contradict a
        claim the excerpt actually supports.
        """
        original = claim_support._clauses
        try:
            claim_support._clauses = lambda text: (
                [(
                    claim_support._tokens(text),
                    any(w in claim_support.NEGATORS
                        for w in claim_support._tokens(text)),
                )]
                if claim_support._tokens(text)
                else []
            )
            regressions = [
                c["id"]
                for c in cases_labelled("supported")
                if claim_support.polarity_conflict(c["claim"], c["excerpt"])
            ]
            self.assertTrue(
                regressions,
                "clause scoping is not load-bearing; simplify it away instead",
            )
        finally:
            claim_support._clauses = original

    def test_searching_every_anchor_length_is_load_bearing(self) -> None:
        """Stopping at the longest shared anchor must miss a real conflict.

        In `conflict-multi-sentence` the longest shared phrase sits in the
        sentence that agrees with the claim, so a longest-anchor-only search
        reports alignment and never reaches the sentence that contradicts it.
        """
        case = next(c for c in CASES if c["id"] == "conflict-multi-sentence")
        self.assertTrue(
            claim_support.polarity_conflict(case["claim"], case["excerpt"])
        )

        def longest_anchor_only(claim: str, excerpt: str):
            claim_clauses = claim_support._clauses(claim)
            excerpt_clauses = claim_support._clauses(excerpt)
            claim_tokens = claim_support._flatten(claim_clauses)
            excerpt_tokens = claim_support._flatten(excerpt_clauses)
            largest = min(len(claim_tokens), len(excerpt_tokens))
            for size in range(largest, claim_support.MIN_ANCHOR_TOKENS - 1, -1):
                ci = claim_support._content_ngrams(claim_tokens, size)
                ei = claim_support._content_ngrams(excerpt_tokens, size)
                shared = set(ci) & set(ei)
                if not shared:
                    continue
                for anchor in sorted(shared):
                    if all(
                        claim_support._negated_at(claim_clauses, i) for i in ci[anchor]
                    ) != all(
                        claim_support._negated_at(excerpt_clauses, i) for i in ei[anchor]
                    ):
                        return " ".join(anchor)
                return None
            return None

        self.assertIsNone(longest_anchor_only(case["claim"], case["excerpt"]))

    def test_before_window_scoping_would_regress(self) -> None:
        """The original before-the-anchor window produced a false conflict.

        Kept as an executable record of why negation scope is measured over the
        whole clause rather than a fixed span of preceding tokens.
        """
        case = next(c for c in CASES if c["id"] == "supported-crypto-rand")
        self.assertIsNone(
            claim_support.polarity_conflict(case["claim"], case["excerpt"])
        )

        original = claim_support._clauses
        try:
            def before_window(text: str):
                tokens = claim_support._tokens(text)
                return [
                    (
                        [token],
                        any(
                            w in claim_support.NEGATORS
                            for w in tokens[max(0, i - 3):i]
                        ),
                    )
                    for i, token in enumerate(tokens)
                ]

            claim_support._clauses = before_window
            self.assertTrue(
                claim_support.polarity_conflict(case["claim"], case["excerpt"]),
                "before-window scoping no longer regresses; drop this guard",
            )
        finally:
            claim_support._clauses = original

    def test_hyphen_joining_is_load_bearing(self) -> None:
        """Splitting `non-idempotent` re-creates a known false positive."""
        claim = "Retries apply only to idempotent methods."
        excerpt = "Do not retry non-idempotent methods such as POST."
        self.assertIsNone(claim_support.polarity_conflict(claim, excerpt))
        self.assertIn("nonidempotent", claim_support._tokens(excerpt))


class SupportVerdictStateMachine(unittest.TestCase):
    CLAIM = {
        "title": "Log retention",
        "analysis": "The service permanently retains all request logs.",
    }
    EVIDENCE = [
        {"kind": "web", "excerpt": "The service does not retain request logs."}
    ]

    def test_unattested_contradiction_is_not_publishable(self) -> None:
        review = claim_support.review_claim_support(self.CLAIM, self.EVIDENCE)
        self.assertEqual("contradicted", review["state"])
        self.assertFalse(review["publishable"])
        self.assertFalse(review["high_eligible"])

    def test_attested_contradiction_is_publishable_but_never_high(self) -> None:
        finding = dict(
            self.CLAIM,
            support_review={
                "stance": "supports",
                "rationale": "a later paragraph on the same page states the opposite",
            },
        )
        review = claim_support.review_claim_support(finding, self.EVIDENCE)
        self.assertEqual("disputed", review["state"])
        self.assertTrue(review["publishable"])
        self.assertFalse(review["high_eligible"])

    def test_a_bare_override_without_reasoning_does_not_count(self) -> None:
        finding = dict(self.CLAIM, support_review={"stance": "supports", "rationale": "ok"})
        review = claim_support.review_claim_support(finding, self.EVIDENCE)
        self.assertEqual("contradicted", review["state"])

    def test_missing_review_is_unreviewed_not_approved(self) -> None:
        finding = {"title": "x", "analysis": "The API returns 404 for missing users."}
        evidence = [{"kind": "web", "excerpt": "The API returns 404 for missing users."}]
        review = claim_support.review_claim_support(finding, evidence)
        self.assertEqual("unreviewed", review["state"])
        self.assertTrue(review["publishable"])
        self.assertFalse(review["high_eligible"])

    def test_malformed_review_block_cannot_approve(self) -> None:
        for bad in ("supports", ["supports"], {"stance": "yes"}, {}, None):
            finding = {
                "title": "x",
                "analysis": "The API returns 404 for missing users.",
                "support_review": bad,
            }
            evidence = [
                {"kind": "web", "excerpt": "The API returns 404 for missing users."}
            ]
            review = claim_support.review_claim_support(finding, evidence)
            self.assertFalse(review["high_eligible"], repr(bad))

    def test_author_declared_contradiction_blocks_the_finding(self) -> None:
        finding = dict(
            self.CLAIM,
            analysis="The API returns 404 for missing users.",
            support_review={"stance": "contradicts", "rationale": "it says 410"},
        )
        evidence = [{"kind": "web", "excerpt": "The API returns 410 for missing users."}]
        review = claim_support.review_claim_support(finding, evidence)
        self.assertEqual("contradicted", review["state"])
        self.assertFalse(review["publishable"])

    def test_unquoted_number_qualifies_but_does_not_block(self) -> None:
        finding = {
            "title": "Shutdown deadline",
            "analysis": "The default shutdown deadline is 30 seconds.",
            "support_review": {"stance": "supports",
                               "rationale": "the page states the shutdown deadline"},
        }
        evidence = [
            {"kind": "web", "excerpt": "The server waits for connections to drain."}
        ]
        review = claim_support.review_claim_support(finding, evidence)
        self.assertEqual("qualified", review["state"])
        self.assertTrue(review["publishable"])
        self.assertFalse(review["high_eligible"])

    def test_derived_numbers_flag_clears_the_numeric_screen(self) -> None:
        finding = {
            "title": "Speedup",
            "analysis": "The new path is 3 times faster.",
            "support_review": {
                "stance": "supports",
                "rationale": "computed from the two latencies quoted below",
                "derived_numbers": True,
            },
        }
        evidence = [{"kind": "web", "excerpt": "Latency fell from 90ms to 30ms."}]
        review = claim_support.review_claim_support(finding, evidence)
        self.assertEqual("attested", review["state"])
        self.assertTrue(review["high_eligible"])


class EndToEndThroughTheValidator(unittest.TestCase):
    """The axis must reach the real bundle validator, not just the module."""

    URL = "https://www.nist.gov/policy"

    def _bundle(self, finding: dict) -> dict:
        source = deep_research.SearchResult(
            query="log retention",
            title="Policy",
            url=self.URL,
            normalized_url=self.URL,
            domain="nist.gov",
            source_type="government",
        )
        content = deep_research.ContentResult(
            url=self.URL,
            final_url=self.URL,
            title="Policy",
            content="The service does not retain request logs.",
            word_count=8,
            error="",
            http_status=200,
            fetched_at="2026-09-08T00:00:00+00:00",
            capture_method="validator-live-fetch",
            live_verified=True,
        )
        return deep_research.validate_research_bundle(
            research_kind="web",
            results=[source],
            contents=[content],
            code_evidence={},
            findings={"findings": [finding]},
        )

    def test_inverted_claim_cannot_reach_full_and_high(self) -> None:
        """The reference case from the external review.

        Excerpt containment passed, so the run reported Full, High and no
        issue for a claim that was the exact negation of its own quote.
        """
        summary = self._bundle({
            "title": "Log retention",
            "claim_type": "single_fact",
            "confidence": "high",
            "analysis": "The service permanently retains all request logs.",
            "evidence": [{
                "kind": "web",
                "url": self.URL,
                "excerpt": "The service does not retain request logs.",
            }],
        })
        self.assertNotEqual("Full", summary["degradation"])
        self.assertFalse(summary["findings"][0]["usable"])
        self.assertNotEqual("high", summary["findings"][0]["effective_confidence"])
        codes = {issue["code"] for issue in summary["issues"]}
        self.assertIn("claim_not_supported_by_excerpt", codes)
        self.assertEqual("conflicted", summary["claim_support"]["state"])

    def test_faithful_claim_without_review_is_capped_below_high(self) -> None:
        summary = self._bundle({
            "title": "Log retention",
            "claim_type": "single_fact",
            "confidence": "high",
            "analysis": "The service does not retain request logs.",
            "evidence": [{
                "kind": "web",
                "url": self.URL,
                "excerpt": "The service does not retain request logs.",
            }],
        })
        self.assertTrue(summary["findings"][0]["usable"])
        self.assertEqual("medium", summary["findings"][0]["effective_confidence"])
        self.assertEqual(
            "partially-reviewed", summary["claim_support"]["state"]
        )

    def test_faithful_and_reviewed_claim_reaches_high(self) -> None:
        summary = self._bundle({
            "title": "Log retention",
            "claim_type": "single_fact",
            "confidence": "high",
            "analysis": "The service does not retain request logs.",
            "support_review": {
                "stance": "supports",
                "rationale": "the excerpt is a direct restatement of the claim",
            },
            "evidence": [{
                "kind": "web",
                "url": self.URL,
                "excerpt": "The service does not retain request logs.",
            }],
        })
        self.assertEqual("Full", summary["degradation"])
        self.assertEqual("high", summary["findings"][0]["effective_confidence"])
        self.assertEqual("reviewed", summary["claim_support"]["state"])

    def test_report_states_both_verdicts_separately(self) -> None:
        """A reader must never read citation integrity as claim support."""
        summary = self._bundle({
            "title": "Log retention",
            "claim_type": "single_fact",
            "confidence": "high",
            "analysis": "The service does not retain request logs.",
            "evidence": [{
                "kind": "web",
                "url": self.URL,
                "excerpt": "The service does not retain request logs.",
            }],
        })
        report = deep_research.generate_report(
            "Does the service retain logs?",
            {"findings": []},
            [
                deep_research.SearchResult(
                    query="q", title="Policy", url=self.URL,
                    normalized_url=self.URL, domain="nist.gov",
                    source_type="government",
                )
            ],
            "quick",
            validation=summary,
            research_kind="web",
        )
        self.assertIn("Citation integrity", report)
        self.assertIn("Claim support", report)
        self.assertIn("not machine-verified", report)


class AuthorityRegistryContract(unittest.TestCase):
    """The registry must add reach without reopening the self-declared hole."""

    def test_registry_file_is_loadable_and_every_entry_is_dated(self) -> None:
        sys.path.insert(0, str(SCRIPT.parent))
        from deep_research_lib import authority

        entries = authority.load_registry()
        self.assertGreaterEqual(len(entries), 20)
        for entry in entries:
            self.assertTrue(entry["domains"], entry)
            self.assertTrue(entry["basis"], entry)
            self.assertRegex(entry["verified_on"], r"^\d{4}-\d{2}-\d{2}$")

    def test_unreadable_registry_fails_closed(self) -> None:
        from deep_research_lib import authority

        authority.load_registry.cache_clear()
        try:
            self.assertEqual([], authority.load_registry("/nonexistent/registry.json"))
        finally:
            authority.load_registry.cache_clear()

    def test_confidence_gate_fails_closed_without_a_support_verdict(self) -> None:
        """A finding carrying no claim-support verdict must not reach High.

        `assess_finding` always attaches one, so this guards the gate itself
        against a future caller that forgets to run the review.
        """
        unit = {
            "kind": "web",
            "primary": True,
            "vendor_self": False,
            "source_tier": "T1",
            "live_verified": True,
        }
        effective, _ = deep_research._effective_confidence(
            {"confidence": "high", "claim_type": "single_fact"},
            [unit],
            ["web:nist.gov"],
        )
        self.assertEqual("medium", effective)

    def test_project_domain_is_not_an_independent_primary_source(self) -> None:
        """Vendor-self docs are authoritative about the vendor, not neutral."""
        unit = {
            "kind": "web",
            "primary": True,
            "vendor_self": True,
            "source_tier": "T1",
            "live_verified": True,
        }
        effective, reasons = deep_research._effective_confidence(
            {"confidence": "high", "claim_type": "analysis", "claim_support":
                {"high_eligible": True}},
            [unit, dict(unit, url="https://go.dev/b")],
            ["web:go.dev", "web:other.example"],
        )
        self.assertEqual("medium", effective)
        self.assertTrue(any("own" in r for r in reasons))


class RelevanceFloorOnWebExcerpts(unittest.TestCase):
    """"No signal" from the screens must not be scored as "no objection".

    `polarity_conflict` returns None both when the texts agree and when it
    cannot align them. Treating those identically meant containment alone
    carried the verdict: the excerpt "the" is present on nearly every page, so
    it proved the fetch succeeded and nothing more.
    """

    @staticmethod
    def _finding(claim: str) -> dict:
        return {
            "title": claim,
            "analysis": "",
            "support_review": {
                "stance": "supports",
                "rationale": "the cited excerpt supports this claim as written",
            },
        }

    def test_thin_excerpt_cannot_reach_attested(self) -> None:
        review = claim_support.review_claim_support(
            self._finding("Go generics are production ready for all workloads."),
            [{"kind": "web", "excerpt": "the"}],
        )
        self.assertEqual("qualified", review["state"])
        self.assertFalse(review["high_eligible"])
        self.assertEqual(1, review["screens"]["thin_web_excerpts"])

    def test_excerpt_unrelated_to_the_claim_cannot_reach_attested(self) -> None:
        review = claim_support.review_claim_support(
            self._finding("Go generics are production ready for all workloads."),
            [{"kind": "web", "excerpt": "Shutdown waits for in-flight requests to drain."}],
        )
        self.assertEqual("qualified", review["state"])
        self.assertEqual("none", review["screens"]["corroboration"])

    def test_a_faithful_excerpt_is_still_attested(self) -> None:
        """Positive control: the floor must not reject correct citations."""
        review = claim_support.review_claim_support(
            self._finding("GOMAXPROCS defaults to the number of visible CPUs."),
            [{
                "kind": "web",
                "excerpt": "The default value of GOMAXPROCS is the number of CPUs visible to the program.",
            }],
        )
        self.assertEqual("attested", review["state"])
        self.assertEqual("lexical", review["screens"]["corroboration"])

    def test_repository_evidence_is_corroborated_structurally_not_lexically(self) -> None:
        """Code shares no prose phrase with the sentence built on it.

        Applying the Web floor to repository evidence would reject every
        legitimate code finding, so the state stays attested — but the
        corroboration label must say `structural`, so the report cannot imply
        a lexical screen examined it.
        """
        review = claim_support.review_claim_support(
            self._finding("The lookup entry point is a module-level function."),
            [{"kind": "code", "excerpt": "def lookup(hostname: str) -> Optional[Dict[str, Any]]:"}],
        )
        self.assertEqual("attested", review["state"])
        self.assertEqual("structural", review["screens"]["corroboration"])

    def test_anchor_threshold_does_not_false_downgrade_the_corpus(self) -> None:
        """The one-token threshold is a measured choice; keep it measured.

        A shared 2-gram false-downgraded 5 of the 18 `supported` cases (28%).
        This asserts the shipped threshold stays at zero on that same corpus,
        so a future tightening cannot be made quietly.
        """
        supported = [c for c in CORPUS["cases"] if c["label"] == "supported"]
        self.assertGreaterEqual(len(supported), 3)
        false_downgrades = [
            case
            for case in supported
            if not claim_support.content_anchor(case["claim"], case["excerpt"])
        ]
        self.assertEqual(
            [],
            [c["claim"] for c in false_downgrades],
            "relevance floor rejects correct findings; re-measure before tightening",
        )


def _supporting(claim: str) -> dict:
    return {
        "title": claim,
        "support_review": {
            "stance": "supports",
            "rationale": "the cited excerpt states this claim directly",
            "reviewed_by": "author",
        },
    }


class ContextOutsideExcerptCorpus(unittest.TestCase):
    """A real link, real text, and the source's condition left out of the quote.

    Before this screen every check read only the words the author chose to
    quote, so "X is supported" cut from "X is supported only on Linux" was
    attested and High-eligible.
    """

    CASES = CORPUS["context_cases"]

    def _flagged(self, case) -> list:
        return claim_support.condition_outside_excerpt(
            case["claim"], [(case["excerpt"], case["sentence"])])

    def test_every_excerpt_is_really_in_its_sentence(self) -> None:
        for case in self.CASES:
            with self.subTest(case=case["id"]):
                self.assertIn(claim_support.normalize_quote(case["excerpt"]),
                              claim_support.normalize_quote(case["sentence"]))

    def test_dropped_conditions_are_named(self) -> None:
        positive = [c for c in self.CASES if c["expect"]]
        self.assertGreaterEqual(len(positive), 4)
        missed = [(c["id"], c["expect"], self._flagged(c))
                  for c in positive if not set(c["expect"]) <= set(self._flagged(c))]
        recall = (len(positive) - len(missed)) / len(positive)
        self.assertGreaterEqual(recall, THRESHOLDS["min_context_recall"], missed)

    def test_carried_or_absent_conditions_are_not_flagged(self) -> None:
        negative = [c for c in self.CASES if not c["expect"]]
        self.assertGreaterEqual(len(negative), 4)
        flagged = [(c["id"], self._flagged(c)) for c in negative if self._flagged(c)]
        self.assertLessEqual(len(flagged), THRESHOLDS["max_false_context_flags"], flagged)

    def test_each_place_the_screen_reads_is_load_bearing(self) -> None:
        """The excerpt's own clause and the neighbouring clause are separate
        detectors; emptying either must lose a corpus case."""
        for attr, empty in (("CONDITION_TERMS", (frozenset(), ())),
                            ("CONDITION_OPENERS", (frozenset(), ()))):
            with self.subTest(attr=attr):
                saved = getattr(claim_support, attr)
                setattr(claim_support, attr, empty)
                try:
                    lost = [c["id"] for c in self.CASES if c["expect"] and not self._flagged(c)]
                finally:
                    setattr(claim_support, attr, saved)
                self.assertTrue(lost, f"emptying {attr} unflags nothing")

    def test_the_verdict_names_the_fix(self) -> None:
        case = next(c for c in self.CASES if c["id"] == "context-only-dropped")
        item = {"kind": "web", "excerpt": case["excerpt"], "sentence": case["sentence"]}
        review = claim_support.review_claim_support(_supporting(case["claim"]), [item])
        self.assertEqual("qualified", review["state"])
        self.assertFalse(review["high_eligible"])
        self.assertEqual(["only"], review["screens"]["condition_outside_excerpt"])
        self.assertIn("quote the whole sentence", " ".join(claim_support.support_reasons(review)))
        whole = dict(item, excerpt=case["sentence"])
        self.assertEqual("attested", claim_support.review_claim_support(
            _supporting(case["sentence"]), [whole])["state"])


class AbsenceScreenCorpus(unittest.TestCase):
    """An excerpt shows what a page says, never what no page says."""

    CASES = CORPUS["absence_cases"]

    def test_absence_claims_are_flagged_and_nothing_else(self) -> None:
        missed = [c["id"] for c in self.CASES
                  if c["expect_absent"] and not claim_support.absence_claim(c["claim"], c["excerpts"])]
        false = [c["id"] for c in self.CASES
                 if not c["expect_absent"] and claim_support.absence_claim(c["claim"], c["excerpts"])]
        positives = sum(1 for c in self.CASES if c["expect_absent"])
        self.assertGreaterEqual((positives - len(missed)) / positives,
                                THRESHOLDS["min_absence_recall"], missed)
        self.assertLessEqual(len(false), THRESHOLDS["max_false_absence_flags"], false)

    def test_an_attested_absence_claim_stays_below_high(self) -> None:
        # The excerpt shares the claim's phrase and the claim carries no
        # negator, so neither the relevance floor nor the polarity screen can
        # cap it: only the absence screen does. An unrelated excerpt made this
        # test pass with the absence screen switched off.
        claim = "Partition count guidance for small topics is undocumented."
        excerpt = "Partition count guidance for small topics depends on consumer parallelism."
        review = claim_support.review_claim_support(
            _supporting(claim), [{"kind": "web", "excerpt": excerpt}])
        self.assertEqual("lexical", review["screens"]["corroboration"])
        self.assertEqual([], review["screens"]["polarity_conflicts"])
        self.assertEqual(["undocumented"], review["screens"]["absence"])
        self.assertEqual("qualified", review["state"])
        self.assertTrue(review["publishable"])
        self.assertIn("claim asserts an absence", " ".join(claim_support.support_reasons(review)))
        stated = claim_support.review_claim_support(_supporting(excerpt), [{"kind": "web", "excerpt": excerpt}])
        self.assertEqual("attested", stated["state"])

    def test_a_negated_absence_claim_is_already_held_by_polarity(self) -> None:
        """"does not mention X" next to an excerpt about X trips the polarity
        screen first; the absence screen adds its reason, not a second cap."""
        review = claim_support.review_claim_support(
            _supporting("The Kafka documentation does not mention a partition count for small topics."),
            [{"kind": "web", "excerpt": "The partition count for small topics determines consumer parallelism."}])
        self.assertTrue(review["screens"]["polarity_conflicts"])
        self.assertEqual(["does not mention"], review["screens"]["absence"])
        self.assertFalse(review["high_eligible"])


class SourceSentenceAndEvidenceChains(unittest.TestCase):
    """The validator half: where the sentence comes from, and how sources count."""

    GOV = "https://www.nist.gov/policy"
    BLOG = "https://blog.example.com/retention"

    def _bundle(self, finding: dict, pages: dict) -> dict:
        results, contents = [], []
        for url, text in pages.items():
            host = url.split("/")[2]
            results.append(deep_research.SearchResult(
                query="q", title=host, url=url, normalized_url=url, domain=host,
                source_type="government" if "nist" in host else "blog"))
            contents.append(deep_research.ContentResult(
                url=url, final_url=url, title=host, content=text,
                word_count=len(text.split()), error="", http_status=200,
                fetched_at="2026-12-16T00:00:00+00:00",
                capture_method="validator-live-fetch", live_verified=True))
        return deep_research.validate_research_bundle(
            research_kind="web", results=results, contents=contents,
            code_evidence={}, findings={"findings": [finding]})

    def test_sentence_stops_at_line_and_sentence_boundaries(self) -> None:
        page = ("Producer defaults\n"
                "- acks=all if idempotence is enabled\n"
                "- retries=2147483647\n"
                "Retries apply to transient errors. They stop at the delivery timeout.")
        self.assertEqual("- acks=all if idempotence is enabled",
                         deep_research._source_sentence("acks=all", page))
        self.assertEqual("retries apply to transient errors.",
                         deep_research._source_sentence("Retries apply", page))
        self.assertEqual("retries apply to transient errors. they stop at the delivery timeout.",
                         deep_research._source_sentence("errors. They stop", page))

    def test_sentence_is_bounded_on_unpunctuated_text(self) -> None:
        page = " ".join(["cell"] * 2000) + " needle " + " ".join(["cell"] * 2000)
        sentence = deep_research._source_sentence("needle", page)
        self.assertLessEqual(len(sentence),
                             len("needle") + 2 * deep_research.SENTENCE_CONTEXT_CHARS)

    def test_fragment_quote_cannot_reach_high_through_the_validator(self) -> None:
        page = "Request logs are retained for 30 days only when auditing is enabled."
        fragment = {
            **_supporting("Request logs are retained for 30 days."),
            "claim_type": "single_fact", "confidence": "high",
            "evidence": [{"kind": "web", "url": self.GOV,
                          "excerpt": "Request logs are retained for 30 days"}],
        }
        summary = self._bundle(fragment, {self.GOV: page})
        row = summary["findings"][0]
        self.assertEqual("medium", row["effective_confidence"])
        self.assertTrue(row["usable"])
        self.assertIn("leaves out", " ".join(row["downgrade_reasons"]))
        whole = {**_supporting(page), "claim_type": "single_fact", "confidence": "high",
                 "evidence": [{"kind": "web", "url": self.GOV, "excerpt": page}]}
        self.assertEqual("high", self._bundle(whole, {self.GOV: page})["findings"][0]["effective_confidence"])

    def test_same_sentence_on_two_sites_is_one_evidence_chain(self) -> None:
        sentence = "Federal agencies must retain request logs for at least 30 days."
        finding = {**_supporting(sentence), "claim_type": "analysis", "confidence": "high",
                   "evidence": [{"kind": "web", "url": self.GOV, "excerpt": sentence},
                                {"kind": "web", "url": self.BLOG, "excerpt": sentence}]}
        summary = self._bundle(finding, {self.GOV: sentence, self.BLOG: "Quoted: " + sentence})
        self.assertEqual("medium", summary["findings"][0]["effective_confidence"])
        self.assertIn("same_text_counted_once", {i["code"] for i in summary["issues"]})
        # Positive control: an independently worded second source still counts.
        own = "Our audit found agencies retain request logs for at least 30 days."
        finding["evidence"][1]["excerpt"] = own
        summary = self._bundle(finding, {self.GOV: sentence, self.BLOG: own})
        self.assertEqual("high", summary["findings"][0]["effective_confidence"])
        self.assertNotIn("same_text_counted_once", {i["code"] for i in summary["issues"]})

    def test_chain_keys(self) -> None:
        keys = deep_research._independence_keys
        long_a = "An error is thrown if `a` and `b` have different byte lengths."
        long_b = "An error is thrown if a and b have different byte lengths"
        self.assertEqual(1, len(keys([{"kind": "web", "domain": "nodejs.org", "excerpt": long_a},
                                      {"kind": "web", "domain": "bun.com", "excerpt": long_b}])[0]))
        self.assertEqual(1, len(keys([{"kind": "web", "domain": "a.org", "excerpt": "x " + long_a + " y"},
                                      {"kind": "web", "domain": "b.org", "excerpt": long_a}])[0]))
        self.assertEqual(2, len(keys([{"kind": "web", "domain": "a.org", "excerpt": "enabled by default here"},
                                      {"kind": "web", "domain": "b.org", "excerpt": "enabled by default"}])[0]))
        self.assertEqual((["web:a.org"], 0), keys([{"kind": "web", "domain": "a.org", "excerpt": "one"},
                                                  {"kind": "web", "domain": "a.org", "excerpt": "two"}]))

    def test_chain_keys_read_the_source_sentence(self) -> None:
        """Measured 2026-12-16: chains were keyed on the author's excerpts, so
        two halves of one copied sentence, one quoted per site, were two
        chains, and so was a copy with one word edited."""
        keys = deep_research._independence_keys
        sentence = ("The timingSafeEqual function compares the bytes of two buffers using "
                    "a constant-time algorithm so that timing does not leak the contents.")
        halves = [
            {"kind": "web", "domain": "nodejs.org", "sentence": sentence,
             "excerpt": "The timingSafeEqual function compares the bytes of two buffers"},
            {"kind": "web", "domain": "bun.com", "sentence": sentence,
             "excerpt": "using a constant-time algorithm so that timing does not leak the contents"},
        ]
        self.assertEqual((["web:nodejs.org"], 1), keys(halves))
        edited = sentence.replace("compares", "checks")
        relayed = [
            {"kind": "web", "domain": "nodejs.org", "sentence": sentence, "excerpt": sentence},
            {"kind": "web", "domain": "mirror.example", "sentence": edited, "excerpt": edited},
        ]
        self.assertEqual((["web:nodejs.org"], 1), keys(relayed))
        independent = [
            {"kind": "web", "domain": "nodejs.org",
             "sentence": "timingSafeEqual compares two buffers in constant time.",
             "excerpt": "timingSafeEqual compares two buffers in constant time."},
            {"kind": "web", "domain": "owasp.org",
             "sentence": "Use a constant-time comparison such as crypto.timingSafeEqual when checking secrets.",
             "excerpt": "Use a constant-time comparison such as crypto.timingSafeEqual when checking secrets."},
        ]
        self.assertEqual(2, len(keys(independent)[0]))


class SupportRationaleIsRequired(unittest.TestCase):
    """`supports` is the stance that unlocks High, so it has to say why.

    Measured 2026-12-16: an empty rationale and the quick-check template's own
    placeholder were both `attested`.
    """

    EXCERPT = "PostgreSQL supports adding a column with a default value without a table rewrite."

    def _state(self, rationale) -> dict:
        block = {"stance": "supports", "reviewed_by": "author"}
        if rationale is not None:
            block["rationale"] = rationale
        finding = {"title": self.EXCERPT, "support_review": block}
        return claim_support.review_claim_support(finding, [{"kind": "web", "excerpt": self.EXCERPT}])

    def test_supports_without_a_reason_is_unreviewed(self) -> None:
        for rationale in (None, "", "   ", "<why this excerpt entails the claim>",
                          "states it", "x" * (claim_support.MIN_SUPPORT_RATIONALE - 1),
                          "<why> <entails>"):
            with self.subTest(rationale=rationale):
                review = self._state(rationale)
                self.assertEqual("unreviewed", review["state"])
                self.assertFalse(review["high_eligible"])
                self.assertIn("gives no reason of its own",
                              " ".join(claim_support.support_reasons(review)))

    def test_a_reasoned_supports_is_attested(self) -> None:
        review = self._state("the excerpt is this exact sentence")
        self.assertEqual("attested", review["state"])
        self.assertEqual("attested", self._state("x" * claim_support.MIN_SUPPORT_RATIONALE)["state"])

    def test_weaker_stances_need_no_reason(self) -> None:
        finding = {"title": self.EXCERPT, "support_review": {"stance": "partial"}}
        review = claim_support.review_claim_support(finding, [{"kind": "web", "excerpt": self.EXCERPT}])
        self.assertEqual("qualified", review["state"])


def alteration_cases(label: str) -> list:
    return [c for c in CORPUS["alteration_cases"] if c["label"] == label]


class AlteredWordingCorpus(unittest.TestCase):
    """A claim that copies its excerpt and changes one word passed every
    other screen: measured 2026-12-16, 10 of 10 such pairs were `attested`,
    and 22 of 23 on a set written by an agent that never saw the screens."""

    def _flags(self, case) -> list:
        return claim_support.altered_wording(case["claim"], [case["excerpt"]])

    def test_altered_claims_are_flagged(self) -> None:
        cases = alteration_cases("altered")
        missed = [c["id"] for c in cases if not self._flags(c)]
        recall = (len(cases) - len(missed)) / len(cases)
        self.assertGreaterEqual(recall, THRESHOLDS["min_alteration_recall"], f"missed {missed}")

    def test_faithful_near_copies_are_not_flagged(self) -> None:
        faithful = alteration_cases("faithful") + [
            c for c in CASES if c["label"] == "supported" and "alteration" not in c
        ]
        flagged = [(c["id"], self._flags(c)) for c in faithful if self._flags(c)]
        self.assertLessEqual(len(flagged), THRESHOLDS["max_false_alterations"], flagged)

    # A finding has a title and a body, and either can restate the source next
    # to the claim. The cases above put the claim alone in the title.
    LAYOUTS = {
        "title is a heading": lambda c: {
            "title": " ".join(c["excerpt"].split()[:3]), "analysis": c["claim"]},
        "title repeats the source": lambda c: {"title": c["excerpt"], "analysis": c["claim"]},
        "body repeats the source": lambda c: {"title": c["claim"], "analysis": c["excerpt"]},
        "one paragraph holds both": lambda c: {"analysis": f"**{c['excerpt']}** {c['claim']}"},
        "one list holds both": lambda c: {
            "content": "- " + c["excerpt"].rstrip(".。") + "\n- " + c["claim"]},
    }

    @staticmethod
    def _finding_flags(finding: dict, excerpt: str) -> list:
        review = claim_support.review_claim_support(finding, [{"kind": "web", "excerpt": excerpt}])
        return review["screens"]["altered_wording"]

    def test_a_restated_source_does_not_hide_a_changed_sentence(self) -> None:
        """Measured 2026-12-29: with the source restated beside the claim, the
        joined text matched the restatement and 0 of 33 changes were seen."""
        for layout, build in self.LAYOUTS.items():
            with self.subTest(layout=layout):
                missed = {c["id"] for c in alteration_cases("altered")
                          if not self._finding_flags(build(c), c["excerpt"])}
                # These two only drop "can", which the restatement still states.
                self.assertEqual({"found-can-be-configured", "heldout-D12-modal-can-does"}, missed)

    def test_faithful_findings_stay_unflagged_in_every_layout(self) -> None:
        faithful = alteration_cases("faithful") + [
            c for c in CASES if c["label"] == "supported" and "alteration" not in c
        ]
        for layout, build in self.LAYOUTS.items():
            with self.subTest(layout=layout):
                flagged = [(c["id"], self._finding_flags(build(c), c["excerpt"])) for c in faithful]
                flagged = [f for f in flagged if f[1]]
                self.assertLessEqual(len(flagged), THRESHOLDS["max_false_alterations"], flagged)

    def test_a_change_split_from_its_subject_is_flagged(self) -> None:
        """One part of the finding names the subject, another changes the word: alone,
        neither resembles the excerpt. Comparing only single sentences let these
        reach High."""
        excerpt = "The request coalescing flag is disabled by default in the proxy."
        for title, body in (
            ("Request coalescing flag", "It is {} by default in the proxy."),
            ("Is the request coalescing flag {} by default in the proxy?", "Yes."),
            ("Is the request coalescing flag {} by default in the proxy?",
             "Yes, the proxy documentation states the default."),
            ("Request coalescing default",
             "The proxy has a request coalescing flag. It is {} by default."),
            ("Request coalescing default",
             "The request coalescing flag is\n{} by default in the proxy."),
        ):
            with self.subTest(title=title, body=body):
                def flags(word: str) -> list:
                    return self._finding_flags(
                        {"title": title.format(word), "analysis": body.format(word)}, excerpt)

                self.assertEqual(["disabled -> enabled"], flags("enabled"))
                self.assertEqual([], flags("disabled"))

    def test_only_what_a_sentence_asserts_is_compared(self) -> None:
        excerpt = "The request coalescing flag is disabled by default in the proxy."
        question = "Is the request coalescing flag enabled by default in the proxy?"
        self.assertEqual([], self._finding_flags({"title": question, "analysis": excerpt}, excerpt))
        # A later sentence may leave out a modal the finding has already stated.
        excerpt = "The client can retry failed idempotent requests automatically."
        later = "The client retries failed idempotent requests automatically."
        self.assertEqual(["-can"], self._finding_flags({"analysis": later}, excerpt))
        self.assertEqual([], self._finding_flags({"analysis": f"{excerpt} {later}"}, excerpt))
        # From a recorded answer: the full stops inside the code span are not
        # the end of a sentence.
        self.assertEqual([], self._finding_flags(
            {"analysis": "It is disallowed inside an explicit transaction block (`BEGIN ... COMMIT`), "
                         "unlike a regular `CREATE INDEX`, which can run within a transaction block."},
            "ERROR: CREATE INDEX CONCURRENTLY cannot run inside a transaction block"))

    def test_recorded_limits_stay_recorded(self) -> None:
        """If a label here stops matching the screen, the screen changed:
        update the label and the reference doc together."""
        for case in alteration_cases("known-miss"):
            with self.subTest(case=case["id"]):
                self.assertEqual([], self._flags(case))
        flagged = (alteration_cases("synonym-swap") + alteration_cases("known-false-flag")
                   + [c for c in CASES if c.get("alteration") == "synonym-swap"])
        for case in flagged:
            with self.subTest(case=case["id"]):
                self.assertTrue(self._flags(case))

    def test_a_swap_named_on_both_sides_is_acknowledged(self) -> None:
        case = next(c for c in CASES if c["id"] == "supported-govulncheck-negative")
        evidence = [{"kind": "web", "excerpt": case["excerpt"]}]

        def state(rationale: str) -> str:
            finding = {"title": case["claim"],
                       "support_review": {"stance": "supports", "rationale": rationale}}
            return claim_support.review_claim_support(finding, evidence)["state"]

        self.assertEqual("qualified", state("the excerpt says govulncheck emits no CVSS"))
        self.assertEqual("attested", state("'emit' restates the excerpt's 'report': same output"))

    def test_an_addition_cannot_be_acknowledged(self) -> None:
        case = next(c for c in alteration_cases("altered") if c["id"] == "found-scope-existing")
        finding = {"title": case["claim"],
                   "support_review": {"stance": "supports",
                                      "rationale": "existing modules: the excerpt covers existing modules"}}
        review = claim_support.review_claim_support(finding, [{"kind": "web", "excerpt": case["excerpt"]}])
        self.assertEqual("qualified", review["state"])
        self.assertIn("changes its words", " ".join(claim_support.support_reasons(review)))

    def test_role_reversal_is_flagged_but_voice_change_is_not(self) -> None:
        # The voice change is a positive control, not a guard: the matcher
        # aligns its single-word roles without mirroring them.
        excerpt = "In mutual TLS, the server also requests a certificate from the client during the handshake."
        reversed_roles = "In mutual TLS, the client also requests a certificate from the server during the handshake."
        self.assertTrue(claim_support.altered_wording(reversed_roles, [excerpt]))
        self.assertEqual([], claim_support.altered_wording(
            "The goroutine is preempted by the scheduler at a safe point.",
            ["The scheduler preempts the goroutine at a safe point."]))

    def test_dropping_a_modal_is_flagged_but_trimming_is_not(self) -> None:
        self.assertEqual(["-can"], claim_support.altered_wording(
            "The client retries failed idempotent requests automatically.",
            ["The client can retry failed idempotent requests automatically."]))
        self.assertEqual([], claim_support.altered_wording(
            "CREATE INDEX CONCURRENTLY does not take an exclusive lock.",
            ["CREATE INDEX CONCURRENTLY does not block writes and does not take an exclusive lock."]))

    def test_derived_numbers_exempt_changed_figures(self) -> None:
        claim = "p99 latency fell by 60 ms after the change."
        excerpt = "p99 latency fell from 90 ms to 30 ms after the change."
        self.assertTrue(claim_support.altered_wording(claim, [excerpt]))
        self.assertEqual([], claim_support.altered_wording(claim, [excerpt], derived_numbers=True))

    def test_screen_feeds_the_verdict(self) -> None:
        case = next(c for c in alteration_cases("altered") if c["id"] == "found-enabled-disabled")
        finding = {"title": case["claim"],
                   "support_review": {"stance": "supports",
                                      "rationale": "the excerpt states the default directly"}}
        review = claim_support.review_claim_support(finding, [{"kind": "web", "excerpt": case["excerpt"]}])
        self.assertEqual("qualified", review["state"])
        self.assertEqual(["disabled -> enabled"], review["screens"]["altered_wording"])


class NumberForms(unittest.TestCase):
    """The numeric screen read "1,000" as 1 and 000, and a page's "thirty"
    as no number at all, so faithful claims lost High."""

    def test_thousands_separator_is_one_number(self) -> None:
        self.assertEqual([], claim_support.numeric_drift("Limit: 1,000 requests.", ["Limit: 1000 requests."]))
        self.assertEqual([], claim_support.numeric_drift("Limit: 1000 requests.", ["Limit: 1,000 requests."]))
        self.assertEqual(["8080", "9090"], claim_support.numbers_in("ports 8080,9090"))

    def test_excerpt_number_words_back_digits(self) -> None:
        self.assertEqual([], claim_support.numeric_drift("Grace period: 30 seconds.", ["a grace period of thirty seconds"]))
        self.assertEqual([], claim_support.numeric_drift("It took 41 seconds.", ["It took forty-one seconds."]))
        self.assertEqual(["60"], claim_support.numeric_drift("Grace period: 60 seconds.", ["a grace period of thirty seconds"]))

    def test_a_version_form_backs_a_version_in_the_claim(self) -> None:
        """Until 2026-12-29 "v3.0" was no number at all: an honest "Kafka 3.0"
        lost High, and a claim that wrote "v3.1" for 3.0 kept it."""
        def drift(claim: str, excerpt: str) -> list:
            return claim_support.numeric_drift(claim, [excerpt])

        for excerpt in ("Changed in v3.0.", "Changed in V3.0.", "Changed in v3.0.x.", "Changed in kafka3.0."):
            with self.subTest(excerpt=excerpt):
                for claim in ("It changed in Kafka {}.", "It changed in version {}.", "It changed in {} 版.",
                              "It changed in Kafka v{}."):
                    self.assertEqual([], drift(claim.format("3.0"), excerpt))
                    self.assertEqual(["3.1"], drift(claim.format("3.1"), excerpt))
        # A sentence starts with a capital, so there the source has to use the
        # word as a name, or have the same words around the number.
        self.assertEqual([], drift("Kafka 3.0 changed it.", "Changed in v3.0 of Kafka."))
        self.assertEqual([], drift("Kafka 3.0 changed it.", "Kafka v3.0\nchanged it."))
        self.assertEqual(["3"], drift("Takes 3.0 seconds.", "With v3.0 it takes 5 seconds."))
        self.assertEqual(["3"], drift("The v3 API changed it.", "The v2 API changed it."))
        # Digits inside a name are not a figure, on either side.
        self.assertEqual([], claim_support.numbers_in("int64, IPv6, x86_64, rfc9110, sha256"))
        self.assertEqual(["64"], drift("It holds 64 entries.", "The size is an int64."))

    def _state(self, claim: str, excerpt: str) -> str:
        return claim_support.review_claim_support(
            _supporting(claim), [{"kind": "web", "excerpt": excerpt}])["state"]

    def test_a_version_prefix_does_not_cost_a_faithful_claim_high(self) -> None:
        """Through the whole verdict: the wording screen splits "go1.22" and
        "TLSv1.2" too."""
        kafka = next(c for c in CORPUS["alteration_cases"] if c["id"] == "faithful-version-prefix")
        for claim, excerpt, altered in (
            (kafka["claim"], kafka["excerpt"], "The default changed in Kafka 3.1."),
            ("Go 1.22 gives each loop iteration its own variable.",
             "go1.22 gives each loop iteration its own variable.",
             "Go 1.21 gives each loop iteration its own variable."),
            ("TLS 1.2 is the minimum version the server accepts.",
             "TLSv1.2 is the minimum version the server accepts.",
             "TLS 1.3 is the minimum version the server accepts."),
            ("TLSv1.2 is the minimum version the server accepts.",
             "TLS 1.2 is the minimum version the server accepts.",
             "TLSv1.3 is the minimum version the server accepts."),
        ):
            with self.subTest(claim=claim):
                self.assertEqual("attested", self._state(claim, excerpt))
                self.assertEqual("qualified", self._state(altered, excerpt))

    def test_a_version_in_the_source_does_not_back_an_altered_quantity(self) -> None:
        """The 3 of "v3 client" is not the source of "retries 3 times"."""
        for claim, excerpt in (
            ("The v3 client retries 3 times by default.", "The v3 client retries 5 times by default."),
            ("The /v1/orders endpoint returns 1 item per page.", "The /v1/orders endpoint returns 20 items per page."),
            ("The rate limit of API v2 is 2 requests per second.",
             "The rate limit of API v2 is 100 requests per second."),
            ("Requests time out after 1.22 seconds.", "With go1.22 requests time out after 30 seconds."),
            ("After 1.22 seconds requests time out.", "After v1.22 requests time out in 30 seconds."),
            ("The pool keeps Kafka 1.22 partitions open.", "In API v1.22 the pool keeps Kafka 57 partitions open."),
            ("The gateway uses 3 clients by default.", "The gateway uses v3 clients by default, 5 of them."),
        ):
            with self.subTest(claim=claim):
                self.assertEqual("qualified", self._state(claim, excerpt))


if __name__ == "__main__":
    unittest.main()
