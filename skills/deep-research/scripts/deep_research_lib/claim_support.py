"""Claim-support review: does the excerpt actually support the claim?

Excerpt containment proves a quotation is real. It does not prove the quotation
supports the sentence built on top of it. A finding whose claim is the exact
negation of its own excerpt passes every containment check, so citation
integrity and claim support must be two separate verdicts.

This module supplies the second verdict. It is deliberately split in two:

1. An author attestation (`support_review` on the finding). Semantic entailment
   is not decidable here, so the author declares it and the declaration is
   recorded, required for High, and auditable. A missing declaration is
   `unreviewed`, never an implicit pass.
2. Mechanical screens that can only *remove* support, never grant it:
   polarity divergence, numeric drift, overstatement (the claim is stronger
   than any cited excerpt), a condition the source sentence attaches outside
   the quoted words, and an absence claim no excerpt can show. They are
   high-precision screens, not proofs; a screen that cannot decide returns
   "no signal" rather than a guess.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

SUPPORT_SCHEMA = "deep-research/support-review-v1"
VALID_STANCES = ("supports", "partial", "context-only", "contradicts")
STANCES_ALLOWING_HIGH = ("supports",)
MIN_OVERRIDE_RATIONALE = 20

# Standalone negators only. Bound prefixes ("non-", "un-") are excluded on
# purpose and the tokenizer keeps hyphenated compounds whole, so
# "non-idempotent" becomes one token that does not stem-match "idempotent".
# Reading the fragment as a negator produced a false conflict on a correct
# finding whose excerpt stated the negative complement of the claim.
NEGATORS = frozenset({
    "not", "no", "never", "cannot", "cant", "wont", "dont", "doesnt", "isnt",
    "arent", "wasnt", "werent", "without", "lacks", "lack", "fails", "unable",
    "excludes", "exclude", "prohibited", "forbidden", "refuses", "refuse",
    "不", "没有", "无", "未", "非", "禁止", "不会", "不能", "不可", "不得",
})

# Words too common to anchor on. An anchor built only from these would match
# unrelated sentences and produce noise in both directions.
ANCHOR_STOPWORDS = frozenset({
    "the", "a", "an", "of", "to", "in", "is", "are", "was", "were", "be",
    "been", "and", "or", "that", "this", "it", "its", "for", "on", "by",
    "with", "as", "at", "from", "all", "any", "will", "can", "may", "must",
    "should", "when", "if", "then", "than", "so", "such", "each", "every",
    "有", "的", "了", "和", "与", "在", "是", "会", "被", "对",
})

MIN_ANCHOR_TOKENS = 2
MIN_ANCHOR_CONTENT_WORDS = 2

# A shared six-token phrase is already decisive; longer ones only repeat the
# verdict a shorter anchor inside them already delivered. Without this cap the
# screen rebuilt both n-gram indexes once per anchor length, which is cubic in
# the input: a measured 760-word claim/excerpt pair took 26 seconds, and a Deep
# run pays that per finding per excerpt.
MAX_ANCHOR_TOKENS = 6

# Beyond this the screen is comparing an essay to an essay. Truncating bounds
# the work without changing any verdict a real citation would get, because a
# supporting excerpt has to overlap the claim near its start to be quotable.
MAX_SCREEN_TOKENS = 400

# An excerpt below this many content words cannot demonstrate support for
# anything: "the" is contained in almost every page, so containment alone
# proves only that the fetch succeeded.
MIN_EXCERPT_CONTENT_WORDS = 4

# Hyphenated compounds stay whole; a period splits a clause only at a real
# sentence boundary so identifiers like `t.Setenv` and `go.mod` survive intact.
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*|[一-鿿]")
_CLAUSE_RE = re.compile(
    r"[,;:!?()\[\]、。，；：]"
    r"|\.(?=\s|$)"
    r"|\b(?:and|but|so|while|whereas|although|though|because)\b"
)
_NUMBER_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)")

# --- Overstatement -----------------------------------------------------------
# Polarity and numbers were the only screens, so with an author attestation a
# claim could widen its excerpt's scope, drop its hedge, add a cause or invent a
# comparison and still be High: measured 2026-12-10, 5 of 7 such distortions
# came out `attested`. Each class below fires when the claim's own words use a
# member and no cited excerpt backs it. Tuned on three sets: the corpus
# `supported` class (0 of 18 flagged), its `overstated` class (all flagged),
# and 106 claim sentences from the 2026-09-08 live A/B answers, where the
# sentence-level, word-list first draft flagged 34 and this form flags 7 (five
# are causal explanations the authors added; two are quotations the harness
# split mid-sentence).
#
# A claim term in the universal class needs an excerpt with any backing term:
# "all requests" backs "every request".
UNIVERSAL_TERMS = (
    frozenset({"always", "never", "every", "everywhere", "entirely", "completely"}),
    ("总是", "始终", "永远", "一律", "从不", "所有"),
)
UNIVERSAL_BACKING = (
    UNIVERSAL_TERMS[0] | {"all", "any", "each", "none", "no"},
    UNIVERSAL_TERMS[1] + ("全部", "任何", "均", "都"),
)
# Phrases, not words: "result" and "due" are nouns as often as connectives.
CAUSAL_RE = re.compile(
    r"\b(?:because|caused|causes|causing|due to|leads? to|led to|results? in|"
    r"resulted in|as a result|therefore|consequently)\b"
)
CAUSAL_ZH = ("导致", "因为", "由于", "造成", "引起")
# "rather than" and "other than" are not comparisons.
COMPARATIVE_RE = re.compile(
    r"\b(?!rather\b|other\b|under\b|over\b|whether\b|either\b|neither\b)\w+er than\b"
    r"|\b(?:more|less|fewer)\b(?:\s+\w+){0,3}?\s+than\b"
    r"|\boutperform\w*|\bsuperior to\b|\binferior to\b"
)
COMPARATIVE_ZH = ("优于", "劣于", "快于", "慢于", "更快", "更慢", "更好", "不如")
# A hedge or scope limit in the excerpt clause the claim rests on, absent from
# the claim. "default" counts on the claim side only: a claim that says
# "default" already says the value can change, but a page that discusses a
# default is not hedging every sentence near it.
QUALIFIER_TERMS = (
    frozenset({"may", "might", "could", "sometimes", "occasionally", "often",
               "usually", "typically", "generally", "likely", "possibly",
               "potentially", "unless", "except", "only"}),
    ("可能", "除非", "仅", "只有", "通常", "一般", "部分", "某些"),
)
CLAIM_QUALIFIERS = (QUALIFIER_TERMS[0] | {"default"}, QUALIFIER_TERMS[1] + ("默认",))
# Clause, not sentence: RFC 9110 puts "likely" on 202 in the same sentence as
# the 200 case a claim is about, and the sentence-level draft read it as dropped.
MIN_QUALIFIER_CLAUSE_STEMS = 2
_QUOTED_RE = re.compile(r"`[^`]*`|\"[^\"]*\"|“[^”]*”|「[^」]*」")


def _tokens(text: str) -> List[str]:
    return [word.replace("-", "") for word in _TOKEN_RE.findall(str(text or "").lower())]


def _clauses(text: str) -> List[Tuple[List[str], bool]]:
    """Split into clauses and mark each one negated or not.

    Negation scope is clausal because the two simpler alternatives both
    regress, and `tests/test_claim_support.py` holds an executable record of
    each: a window of tokens before the anchor reads "math/rand is not secure"
    as positive, and judging the whole excerpt at once lets one negative
    sentence contradict a claim the neighbouring sentence supports. The clause
    is the smallest span that carries the polarity of the statement the anchor
    belongs to.
    """
    out: List[Tuple[List[str], bool]] = []
    for part in _CLAUSE_RE.split(str(text or "").lower()):
        if not part:
            continue
        tokens = [word.replace("-", "") for word in _TOKEN_RE.findall(part)]
        if tokens:
            out.append((tokens, any(word in NEGATORS for word in tokens)))
    return out


def _flatten(clauses: Sequence[Tuple[List[str], bool]]) -> List[str]:
    tokens: List[str] = []
    for clause_tokens, _ in clauses:
        tokens.extend(clause_tokens)
    return tokens


def _negated_at(clauses: Sequence[Tuple[List[str], bool]], position: int) -> bool:
    offset = 0
    for clause_tokens, negated in clauses:
        if offset <= position < offset + len(clause_tokens):
            return negated
        offset += len(clause_tokens)
    return False


def _stem(word: str) -> str:
    """Strip the few English inflections that break otherwise-identical anchors."""
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > 4 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _content_ngrams(tokens: Sequence[str], size: int) -> Dict[Tuple[str, ...], List[int]]:
    """Index stemmed n-grams that carry at least two real content words."""
    index: Dict[Tuple[str, ...], List[int]] = {}
    for start in range(len(tokens) - size + 1):
        window = tokens[start : start + size]
        content_words = sum(
            1
            for word in window
            if word not in ANCHOR_STOPWORDS and word not in NEGATORS
        )
        if content_words < MIN_ANCHOR_CONTENT_WORDS:
            continue
        index.setdefault(tuple(_stem(word) for word in window), []).append(start)
    return index


def _truncate_for_screen(text: str) -> str:
    """Bound screen input by word count, preserving clause punctuation."""
    words = str(text or "").split()
    if len(words) <= MAX_SCREEN_TOKENS:
        return str(text or "")
    return " ".join(words[:MAX_SCREEN_TOKENS])


def _content_stems(text: str) -> set:
    return {
        _stem(word)
        for word in _tokens(_truncate_for_screen(text))
        if word not in ANCHOR_STOPWORDS and word not in NEGATORS
    }


def content_anchor(claim: str, excerpt: str) -> Optional[str]:
    """Return a content word shared by claim and excerpt, if any.

    This answers the question `polarity_conflict` deliberately does not: is this
    excerpt lexically about the same subject as the claim at all? The polarity
    screen returns ``None`` both when the two texts agree and when it cannot
    align them, and scoring those two outcomes identically let an excerpt with
    no relationship to its claim pass as clean.

    The threshold is **one shared stemmed content word**, not a phrase. That is
    a measured choice, not a cautious guess: requiring a shared 2-gram
    false-downgraded 5 of the 18 `supported` cases in
    `tests/claim_support_corpus.json` (28%), because correct paraphrases
    routinely keep the subject and rewrite everything around it —
    "SetMaxOpenConns caps open database connections" against "SetMaxOpenConns
    sets the maximum number of open connections". At one token the same corpus
    yields zero false downgrades while still rejecting an excerpt that shares
    no vocabulary with its claim. The corpus enforces this; see
    `ScreenMutations` and `max_false_anchor_downgrades`.
    """
    shared = _content_stems(claim) & _content_stems(excerpt)
    if not shared:
        return None
    return sorted(shared)[0]


def excerpt_is_substantive(excerpt: str) -> bool:
    """Whether an excerpt carries enough content words to support anything."""
    tokens = _tokens(_truncate_for_screen(excerpt))
    content = sum(
        1 for word in tokens if word not in ANCHOR_STOPWORDS and word not in NEGATORS
    )
    return content >= MIN_EXCERPT_CONTENT_WORDS


def polarity_conflict(claim: str, excerpt: str) -> Optional[str]:
    """Return the shared anchor phrase when claim and excerpt disagree in polarity.

    Returns ``None`` for "no signal": either no shared anchor exists (the two
    texts are paraphrases the screen cannot align) or the polarities agree.
    A returned anchor means one text negates what the other asserts.

    This is a screen, not an entailment check. It has a known blind spot for
    statements that are semantically equal but lexically opposite — "cannot be
    used" versus "will panic" — which it reports as a conflict. That direction
    is the safe one: it demands an author attestation instead of passing
    silently. See `tests/claim_support_corpus.json`, class `lexically-opposed`.
    """
    claim_clauses = _clauses(_truncate_for_screen(claim))
    excerpt_clauses = _clauses(_truncate_for_screen(excerpt))
    claim_tokens = _flatten(claim_clauses)
    excerpt_tokens = _flatten(excerpt_clauses)
    if not claim_tokens or not excerpt_tokens:
        return None
    largest = min(len(claim_tokens), len(excerpt_tokens), MAX_ANCHOR_TOKENS)
    # Every anchor length is examined, not just the longest. In a multi-sentence
    # excerpt the longest shared phrase often sits in an unrelated sentence
    # while the sentence that actually contradicts the claim shares a shorter
    # one, so stopping at the first length that matches anything hides the
    # conflict that matters.
    for size in range(largest, MIN_ANCHOR_TOKENS - 1, -1):
        claim_index = _content_ngrams(claim_tokens, size)
        excerpt_index = _content_ngrams(excerpt_tokens, size)
        for anchor in sorted(set(claim_index) & set(excerpt_index)):
            claim_negated = all(
                _negated_at(claim_clauses, i) for i in claim_index[anchor]
            )
            excerpt_negated = all(
                _negated_at(excerpt_clauses, i) for i in excerpt_index[anchor]
            )
            if claim_negated != excerpt_negated:
                return " ".join(anchor)
    return None


def numbers_in(text: str) -> List[str]:
    """Return normalized standalone numbers, ignoring version-style dotted runs."""
    out: List[str] = []
    for raw in _NUMBER_RE.findall(str(text or "")):
        value = raw.rstrip("0").rstrip(".") if "." in raw else raw
        out.append(value or "0")
    return out


def numeric_drift(claim: str, excerpts: Sequence[str]) -> List[str]:
    """Return numbers asserted by the claim that no cited excerpt contains."""
    quoted = set()
    for excerpt in excerpts:
        quoted.update(numbers_in(excerpt))
    return [n for n in dict.fromkeys(numbers_in(claim)) if n not in quoted]


def _assertion(text: str) -> str:
    """The author's own words: quoted and code spans belong to someone else.

    `acks` defaults to `all` uses "all" as a value, not a quantifier.
    """
    return _QUOTED_RE.sub(" ", str(text or ""))


def _word_terms(text: str, terms: Tuple[Any, Tuple[str, ...]]) -> set:
    words, phrases = terms
    tokens = set(_tokens(text))
    return {w for w in words if w in tokens} | {p for p in phrases if p in str(text)}


def _pattern_terms(text: str, regex: "re.Pattern[str]", phrases: Tuple[str, ...]) -> set:
    low = str(text or "").lower()
    return {m.group(0) for m in regex.finditer(low)} | {p for p in phrases if p in str(text)}


def overstatement(claim: str, excerpts: Sequence[str]) -> List[str]:
    """Return `class:term` for each way the claim says more than its excerpts.

    Like the numeric screen, this only removes support. There is no override:
    a claim that needs the strength must quote the sentence that carries it.
    """
    excerpts = [str(e) for e in excerpts if str(e).strip()]
    own = _assertion(claim)
    if not own.strip() or not excerpts:
        return []
    joined = " \n".join(excerpts)
    found: List[str] = []
    hits = _word_terms(own, UNIVERSAL_TERMS)
    if hits and not _word_terms(joined, UNIVERSAL_BACKING):
        found.append(f"universal:{sorted(hits)[0]}")
    for name, regex, zh in (
        ("causal", CAUSAL_RE, CAUSAL_ZH),
        ("comparative", COMPARATIVE_RE, COMPARATIVE_ZH),
    ):
        hits = _pattern_terms(own, regex, zh)
        if hits and not _pattern_terms(joined, regex, zh):
            found.append(f"{name}:{sorted(hits)[0]}")
    claim_stems = _content_stems(own)
    relevant = [
        clause
        for excerpt in excerpts
        for clause in _CLAUSE_RE.split(_truncate_for_screen(excerpt))
        if clause
        and len(_content_stems(clause) & claim_stems) >= MIN_QUALIFIER_CLAUSE_STEMS
    ]
    if relevant and not _word_terms(own, CLAIM_QUALIFIERS):
        dropped: set = set()
        for clause in relevant:
            dropped |= _word_terms(clause, QUALIFIER_TERMS)
        if dropped:
            found.append(f"qualifier-dropped:{sorted(dropped)[0]}")
    return found


# --- Quote normalization -------------------------------------------------------
# Typographic variants that a page renders one way and an author types another.
# Folding these is not a loosening of the check: the word sequence still has to
# match exactly. Before this, a page rendering "LOW," with curly quotes rejected
# the same sentence typed with straight ones, and a live A/B measured 8 correct
# excerpts lost this way across 67 citations. The validator's excerpt match and
# the context screen below both use this one copy.
TYPOGRAPHIC_FOLDS = {
    "‘": "'", "’": "'", "‚": "'", "‛": "'",
    "“": '"', "”": '"', "„": '"', "‟": '"',
    "′": "'", "″": '"', "«": '"', "»": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-",
    "—": "-", "―": "-", "−": "-",
    " ": " ", " ": " ", " ": " ", " ": " ",
    "​": "", "﻿": "", "­": "",
    "…": "...", "`": "",
}
_TYPOGRAPHIC_TABLE = str.maketrans(TYPOGRAPHIC_FOLDS)


def normalize_quote(text: str) -> str:
    folded = str(text or "").translate(_TYPOGRAPHIC_TABLE)
    return " ".join(folded.split()).casefold()


# --- Context the excerpt leaves out --------------------------------------------
# Every screen above reads only the words the author chose to quote. Quoting the
# front of a sentence drops the condition at its end — "X is supported" out of
# "X is supported only on Linux" — and the screens then compare the claim with
# a fragment that never mentions the condition. The validator records the
# sentence each Web excerpt came from (`sentence` on the verified item); this
# screen reads the part of that sentence the excerpt left out. It looks at two
# places only: the rest of the excerpt's own clause, and the clause right next
# to it when that clause opens with a condition word. A condition in another
# sentence, another list item or a table header is out of its reach.
CONDITION_TERMS = (
    QUALIFIER_TERMS[0] | {"if", "when", "provided"},
    QUALIFIER_TERMS[1] + ("如果", "前提是", "仅当", "只要"),
)
# "when" opens temporal clauses as often as conditions, so a neighbouring clause
# counts only when it opens with one of these.
CONDITION_OPENERS = (
    frozenset({"if", "unless", "except", "only", "provided"}),
    ("如果", "除非", "仅", "只有", "前提是", "只要"),
)
_ZH_CLAUSE_LEADS = ("但是", "但", "不过", "并且", "而且", "而", "且")


def _opens_with_condition(clause: str) -> Optional[str]:
    stripped = clause.strip()
    tokens = _tokens(stripped)
    if tokens and tokens[0] in CONDITION_OPENERS[0]:
        return tokens[0]
    for lead in _ZH_CLAUSE_LEADS:
        if stripped.startswith(lead):
            stripped = stripped[len(lead):].lstrip()
            break
    return next((term for term in CONDITION_OPENERS[1] if stripped.startswith(term)), None)


def condition_outside_excerpt(claim: str, evidence: Sequence[Tuple[str, str]]) -> List[str]:
    """Return each condition word the source sentence attaches to an excerpt,
    outside the quoted words, that the claim does not carry.

    `evidence` holds `(excerpt, sentence)` pairs. A claim that states any
    qualifier or condition of its own is left to the qualifier screen, and a
    condition whose own content words appear in the claim counts as stated in
    other words. Unlike the qualifier screen, "default" in the claim does not
    count: "enabled by default" out of "enabled by default if no conflicting
    configurations are set" is the case this screen exists for.
    """
    own = _assertion(claim)
    if not own.strip():
        return []
    if _word_terms(own, CONDITION_TERMS):
        return []
    claim_stems = _content_stems(own)
    found: List[str] = []
    for excerpt, sentence in evidence:
        quote = normalize_quote(excerpt)
        whole = normalize_quote(sentence)
        at = whole.find(quote) if quote else -1
        if at < 0 or whole.strip(" .;:!?。") == quote.strip(" .;:!?。"):
            continue
        before = _CLAUSE_RE.split(whole[:at])
        after = _CLAUSE_RE.split(whole[at + len(quote):])
        pieces = [(before[-1] + " " + after[0], _word_terms(before[-1] + " " + after[0], CONDITION_TERMS))]
        neighbours = [p for p in before[:-1] if p.strip()][-1:] + [p for p in after[1:] if p.strip()][:1]
        for clause in neighbours:
            opener = _opens_with_condition(clause)
            if opener:
                pieces.append((clause, {opener}))
        quote_stems = _content_stems(quote)
        for text, terms in pieces:
            if not terms:
                continue
            added = _content_stems(text) - quote_stems
            if added & claim_stems:
                continue
            found.extend(sorted(terms))
    return list(dict.fromkeys(found))


# --- Absence -------------------------------------------------------------------
# "X is not documented" or "no source says X" is a claim about every page that
# could have said X, not about the page cited. An excerpt shows what a page
# says; it cannot show what no page says. Unless a cited excerpt itself states
# the absence, such a claim is capped below High and belongs in the report as
# "not found in the pages read".
ABSENCE_RE = re.compile(
    r"\bundocumented\b"
    r"|\bnowhere\b"
    r"|\b(?:is|are|was|were|be|been)\s+not\s+(?:documented|mentioned|specified|stated|described|listed|found)\b"
    r"|\b(?:isn't|aren't|wasn't|weren't)\s+(?:documented|mentioned|specified|stated|described|listed|found)\b"
    r"|\b(?:does|do|did)\s*(?:not|n't)\s+(?:mention|document|specify|state|say|list|describe)\b"
    r"|\bno\s+(?:official\s+|public\s+)?(?:documentation|mention|evidence|source|record)s?\b"
    r"|\bnone of the (?:docs|documents|documentation|sources|pages)\b"
)
ABSENCE_ZH = ("未提及", "没有提到", "没有提及", "未找到", "找不到", "没有文档", "未记载",
              "没有记载", "未说明", "没有说明", "无证据", "没有证据", "并未提到")


def absence_claim(claim: str, excerpts: Sequence[str]) -> List[str]:
    """Return the absence phrases the claim asserts that no cited excerpt states."""
    own = normalize_quote(_assertion(claim))
    hits = _pattern_terms(own, ABSENCE_RE, ABSENCE_ZH)
    if not hits:
        return []
    joined = " \n".join(normalize_quote(e) for e in excerpts)
    if _pattern_terms(joined, ABSENCE_RE, ABSENCE_ZH):
        return []
    return sorted(hits)


def claim_text(finding: Dict[str, Any]) -> str:
    """Return the claim sentence a finding asserts, across its schema variants."""
    parts = [
        str(finding.get("title", "")),
        str(finding.get("analysis", "")),
        str(finding.get("statement", "")),
        str(finding.get("content", "")),
    ]
    return " ".join(part for part in parts if part.strip())


def read_attestation(finding: Any) -> Dict[str, Any]:
    """Normalize the author-supplied `support_review` block.

    An absent or malformed block yields stance ``unreviewed``. It never yields
    a passing stance, so omitting the block cannot be mistaken for approval.
    """
    block = finding.get("support_review") if isinstance(finding, dict) else None
    if not isinstance(block, dict):
        return {"stance": "unreviewed", "rationale": "", "reviewed_by": "", "derived_numbers": False}
    stance = str(block.get("stance", "")).strip().lower()
    if stance not in VALID_STANCES:
        stance = "unreviewed"
    return {
        "stance": stance,
        "rationale": str(block.get("rationale", "")).strip(),
        "reviewed_by": str(block.get("reviewed_by", "")).strip(),
        "derived_numbers": bool(block.get("derived_numbers", False)),
    }


def review_claim_support(
    finding: Any,
    verified_evidence: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Produce the claim-support verdict for one finding.

    The verdict is independent of citation integrity: `verified_evidence` has
    already proved every excerpt was really read. This answers the separate
    question of whether those excerpts back the sentence.

    Returned ``state``:

    - ``contradicted`` — a screen or the author says the excerpt opposes the
      claim. The finding is not publishable.
    - ``disputed`` — a screen flagged a conflict the author explicitly
      overrode with a rationale. Publishable, capped below High.
    - ``unreviewed`` — no attestation. Publishable, capped below High.
    - ``qualified`` — attested as partial or context-only. Capped below High.
    - ``attested`` — attested as supporting and no screen objected. High-eligible.
    """
    attestation = read_attestation(finding)
    excerpts = [
        str(item.get("excerpt", ""))
        for item in verified_evidence
        if str(item.get("excerpt", "")).strip()
    ]
    # The lexical screens only have purchase on prose. A code excerpt shares no
    # content phrase with the sentence built on it, so applying the same floor
    # to repository evidence would reject every legitimate code finding. Those
    # are corroborated structurally instead — the validator rereads the pinned
    # blob, and a runtime claim needs a receipt covering every cited code ID.
    web_excerpts = [
        str(item.get("excerpt", ""))
        for item in verified_evidence
        if item.get("kind") == "web" and str(item.get("excerpt", "")).strip()
    ]
    claim = claim_text(finding if isinstance(finding, dict) else {})

    conflicts: List[str] = []
    for excerpt in excerpts:
        anchor = polarity_conflict(claim, excerpt)
        if anchor:
            conflicts.append(anchor)
    drift = numeric_drift(claim, excerpts) if excerpts and not attestation["derived_numbers"] else []
    # Prose only: a claim built on code is corroborated structurally, and a code
    # excerpt shares no hedges or connectives with the sentence about it.
    overstated = overstatement(claim, web_excerpts)
    outside = condition_outside_excerpt(
        claim,
        [
            (str(item.get("excerpt", "")), str(item.get("sentence", "")))
            for item in verified_evidence
            if item.get("kind") == "web" and str(item.get("sentence", "")).strip()
        ],
    )
    absent = absence_claim(claim, web_excerpts) if web_excerpts else []

    # A Web excerpt only counts toward support when it is substantive *and*
    # lexically about the claim. Without this, containment alone carried the
    # verdict: the excerpt "the" is contained in almost every page, so it
    # proved the fetch succeeded and nothing else.
    substantive = [e for e in web_excerpts if excerpt_is_substantive(e)]
    # `derived_numbers` is the author declaring the claim is computed from the
    # excerpt rather than quoted from it. That already exempts the numeric
    # screen, and a derived claim ("3 times faster" from "90ms to 30ms")
    # legitimately shares no vocabulary with its source, so it exempts this one
    # for the same reason.
    anchored = (
        list(substantive)
        if attestation["derived_numbers"]
        else [e for e in substantive if content_anchor(claim, e)]
    )
    # Distinguish "the screens examined this and did not object" from "no
    # screen could apply". Reporting both as zero conflicts let an
    # uncorroborated attestation read like a checked one. `structural` means a
    # repository artifact the validator rereads — never a Web excerpt the
    # screens simply could not align.
    repository_backed = any(
        item.get("kind") in {"code", "commit", "test"} for item in verified_evidence
    )
    if anchored:
        corroboration = "lexical"
    elif repository_backed:
        corroboration = "structural"
    else:
        corroboration = "none"

    screens = {
        "polarity_conflicts": list(dict.fromkeys(conflicts)),
        "unquoted_numbers": drift,
        "overstatement": overstated,
        "condition_outside_excerpt": outside,
        "absence": absent,
        "excerpts_reviewed": len(excerpts),
        "web_excerpts_reviewed": len(web_excerpts),
        "thin_web_excerpts": len(web_excerpts) - len(substantive),
        "unanchored_web_excerpts": len(substantive) - len(anchored),
        "anchored_web_excerpts": len(anchored),
        "corroboration": corroboration,
    }

    if attestation["stance"] == "contradicts":
        state = "contradicted"
    elif conflicts and attestation["stance"] not in STANCES_ALLOWING_HIGH:
        state = "contradicted"
    elif conflicts:
        state = (
            "disputed"
            if len(attestation["rationale"]) >= MIN_OVERRIDE_RATIONALE
            else "contradicted"
        )
    elif attestation["stance"] == "unreviewed":
        state = "unreviewed"
    elif attestation["stance"] in {"partial", "context-only"}:
        state = "qualified"
    elif drift:
        state = "qualified"
    elif overstated or outside or absent:
        state = "qualified"
    elif web_excerpts and not anchored:
        # Every cited Web excerpt is either too thin to support anything or
        # shares no content phrase with the claim. The author may still be
        # right, so this stays publishable — but an attestation no screen could
        # corroborate must not be worth the same as one they examined.
        state = "qualified"
    else:
        state = "attested"

    return {
        "schema": SUPPORT_SCHEMA,
        "state": state,
        "stance": attestation["stance"],
        "rationale": attestation["rationale"],
        "reviewed_by": attestation["reviewed_by"],
        "high_eligible": state == "attested",
        "publishable": state != "contradicted",
        "screens": screens,
    }


def support_reasons(review: Dict[str, Any]) -> List[str]:
    """Human-readable downgrade reasons for one claim-support verdict."""
    state = review.get("state")
    screens = review.get("screens", {})
    conflicts = screens.get("polarity_conflicts", [])
    drift = screens.get("unquoted_numbers", [])
    overstated = screens.get("overstatement", [])
    reasons: List[str] = []
    if state == "contradicted":
        if review.get("stance") == "contradicts":
            reasons.append("author review records that the excerpt contradicts the claim")
        elif conflicts:
            reasons.append(
                "excerpt polarity opposes the claim at: "
                + ", ".join(conflicts)
                + "; supply support_review with stance=supports and a rationale to override"
            )
    elif state == "disputed":
        reasons.append(
            "polarity screen flagged "
            + ", ".join(conflicts)
            + "; author override recorded, so this claim cannot be High"
        )
    elif state == "unreviewed":
        reasons.append(
            "claim support was not reviewed; excerpt containment alone does not "
            "prove the excerpt supports the claim"
        )
    elif state == "qualified":
        outside = screens.get("condition_outside_excerpt", [])
        absent = screens.get("absence", [])
        if drift:
            reasons.append(
                "claim asserts numbers no cited excerpt contains: " + ", ".join(drift)
            )
        if overstated:
            reasons.append(
                "claim says more than any cited excerpt ("
                + ", ".join(overstated)
                + "); quote the sentence that carries that strength, or weaken "
                "the claim to what the excerpt says"
            )
        if outside:
            reasons.append(
                "the source sentence attaches a condition the excerpt leaves out ("
                + ", ".join(outside)
                + "); quote the whole sentence, or state the condition in the claim"
            )
        if absent:
            reasons.append(
                "claim asserts an absence (" + ", ".join(absent) + "); excerpt matching "
                "shows what a page says, never what it leaves out, so this cannot reach "
                "High — keep it scoped to the pages actually read and name them, or "
                "cite a source that states the absence itself"
            )
        if not reasons and review.get("stance") in {"partial", "context-only"}:
            reasons.append(
                f"author review recorded stance={review.get('stance')}, which is "
                "weaker than full support"
            )
        elif not reasons:
            thin = screens.get("thin_web_excerpts", 0)
            detail = (
                f"{thin} Web excerpt(s) carry fewer than "
                f"{MIN_EXCERPT_CONTENT_WORDS} content words"
                if thin
                else "no cited Web excerpt shares a content phrase with the claim"
            )
            reasons.append(
                "claim support could not be corroborated by any screen: "
                + detail
                + "; the attestation stands alone and cannot reach High"
            )
    return reasons


def summarize_claim_support(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate per-finding verdicts into the report-level second axis."""
    counts = {"attested": 0, "qualified": 0, "unreviewed": 0, "disputed": 0, "contradicted": 0}
    for row in rows:
        review = row.get("claim_support") if isinstance(row, dict) else None
        if isinstance(review, dict):
            counts[review.get("state", "unreviewed")] = (
                counts.get(review.get("state", "unreviewed"), 0) + 1
            )
    if counts["contradicted"]:
        state = "conflicted"
    elif counts["disputed"]:
        state = "disputed"
    elif counts["unreviewed"] or counts["qualified"]:
        state = "partially-reviewed"
    elif counts["attested"]:
        state = "reviewed"
    else:
        state = "none"
    return {"state": state, "counts": counts}
