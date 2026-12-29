#!/usr/bin/env python3
"""Deterministic PII / secret redaction for log lines.

The log-analyzer skill treats redaction as a hard gate (SKILL.md Gate 2). A gate
enforced only by prose is not enforced, so this script is the executable form of
that gate: pipe every log source through it once, before quoting anything.

Three subcommands, split by CAPABILITY rather than by task, because the skill's
permission grant is a prefix glob and cannot exclude a flag:

    redact_log.py scan   app.log            # redact to stdout      -- READ-ONLY
    redact_log.py verify app.redacted.log   # exit 1 on residue     -- READ-ONLY
    redact_log.py write  app.log -o out.log # redact to a file      -- WRITES

`scan` and `verify` have no write-capable option at all -- the parser rejects
`--output` on them, so their read-only-ness is enforced by argparse rather than by
convention. Only those two are auto-approved in SKILL.md; `write` creates a file
and therefore prompts. Do not "fix" that by widening the grant to the script path:
that would auto-approve arbitrary file creation, which is exactly what the earlier
single-entry-point version did while claiming to be stdout-only.

Correlation identifiers (trace_id, request_id, span_id, ...) are never redacted
-- they carry no secret and the whole investigation depends on them.

A per-category count is written to stderr so the analyst can fill in
`Execution Status -> PII redaction applied: yes (categories: ...)`.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
from typing import Callable, Iterable

# Word boundaries for the rules that know a value by its shape. `\b` and `\w` also count
# Chinese and accented letters, so a value written directly behind one, as in Chinese
# text (`手机号13812345678`, `用户alice@example.com`), had no boundary and stayed.
_START = r"(?<![A-Za-z0-9_])"
_END = r"(?![A-Za-z0-9_])"

# A key name is secret when its LAST segment names a secret. Segments split on `_`,
# `-`, `.` and camelCase humps, so DB_PASSWORD, dbPassword, X-Auth-Token and
# aws_secret_access_key all qualify, while mypassword, max_tokens and token_type do
# not. `\b` before the term would miss every `_`-prefixed name, because `_` is a word
# character.
#
# Two names are too short for that rule. `auth` counts only as the whole name
# (basic_auth is a setting), and `sid` not after `_` or a hump (connect.sid is a
# session, ORACLE_SID and MessageSid are not).
#
# ONE definition for the text rules, the JSON walker and `verify`. A list per mode
# drifts, and then `verify` calls a file clean that the other mode would not.
_SECRET_TERM = (
    r"(?:password|passwd|passphrase|pwd|pass|secret|token|signature|credentials?"
    r"|authorization|cookie|session|session[_-]?id|jsessionid|phpsessid"
    r"|(?:api|private|secret|access|signing|client)[_-]?key|credit[_-]?card|ssn)"
)
_NEW_SEGMENT = r"(?:(?<![A-Za-z0-9])|(?-i:(?<=[a-z0-9])(?=[A-Z])))"
_SECRET_NAME = (r"(?:" + _NEW_SEGMENT + _SECRET_TERM
                + r"|(?<![A-Za-z0-9_])sid|(?<![A-Za-z0-9_.-])auth)")
_SECRET_KEY = re.compile(_SECRET_NAME + r"\Z", re.IGNORECASE)

# What a secret-named key may show, in either mode: the state of the secret
# (`auth=ok`, `"token": null`), or a mask that is already there.
_HARMLESS = (
    r"(?:true|false|null|none|nil|undefined|unknown|yes|no|on|off|enabled|disabled"
    r"|ok|success|succeeded|valid|granted|failed|failure|error|denied|rejected"
    r"|invalid|expired|revoked|missing|required"
    r"|\*+|\*\*\*REDACTED[A-Z-]*\*\*\*)"
)
_HARMLESS_VALUE = re.compile(_HARMLESS, re.IGNORECASE)


def is_secret_key(name: str) -> bool:
    """True when a field called NAME carries a secret, whatever its value looks like."""
    return _SECRET_KEY.search(name) is not None


def is_harmless(value: object) -> bool:
    """True when VALUE gives nothing away even under a secret-named key."""
    return not isinstance(value, (dict, list)) and _HARMLESS_VALUE.fullmatch(str(value)) is not None


# Keys that must survive untouched: the analysis is built on them.
PRESERVED_KEYS = frozenset({
    "correlation_id", "parent_id", "request_id", "span_id", "trace_id",
    "traceparent", "tracestate", "x_request_id",
})

# Redacted only under --redact-user-id, i.e. for a report leaving the company.
# Internally these are kept: user_id walks traces, tenant_id confirms blast
# radius. Externally they identify a customer, which is what makes them PII.
#
# One entry stands for every spelling: user_id, userId, UserID, user-id, user.id. The
# whole name has to fit, so superuser_idle is not user_id.
EXTERNAL_ONLY_KEYS = frozenset({
    "account_id", "customer_id", "email", "org_id", "organization_id",
    "tenant", "tenant_id", "user", "user_email", "user_id", "user_name",
})
_EXTERNAL_NAME = (_START + r"(?:"
                  + "|".join(k.replace("_", "[_.-]?")
                             for k in sorted(EXTERNAL_ONLY_KEYS, key=len, reverse=True)) + r")")
_EXTERNAL_KEY = re.compile(_EXTERNAL_NAME + r"\Z", re.IGNORECASE)

# Keys whose values are numeric and must never be mistaken for a card number.
# Epoch-millisecond timestamps are 13 digits and ~10% of them pass Luhn by
# chance, so the Luhn check alone is not enough -- the field name decides.
_NUMERIC_KEY = re.compile(
    r"(?i)(time|timestamp|ts|epoch|date|millis|nanos|seq|offset|size|bytes|"
    r"count|len|length|duration|port|pid|code|status|_at|_ms|_us|_ns|_id|id)$"
)

# A bare JSON number is a size or a duration more often than a phone or card number
# (16 GiB in bytes has the shape of a mobile number), so the walker reads its digits
# only under a name that says what they are.
_PHONE_OR_CARD_KEY = re.compile(
    r"(?:phone|mobile|msisdn|card|" + _NEW_SEGMENT + r"(?:tel|cell|pan))"
    r"(?:[_-]?(?:no|num|number))?\Z", re.IGNORECASE)

# Optional `key=` / `"key":` prefix captured so _pan_sub can inspect the field
# name. Python's re has no variable-width lookbehind, hence the capture group. Behind a
# letter of another script the name is only part of one (`手机id=138…`), so it does not count.
_KEY_PREFIX = r"""((?<!\w)["']?[A-Za-z_][A-Za-z0-9_.-]*["']?\s*[:=]\s*)?"""

REDACTED = "***REDACTED***"

# Stands for a JSON object while the text around it is redacted. A noncharacter, so no
# log contains it.
_OBJECT = "\uffff"

# --- `key=value` in text ---------------------------------------------------------
#
# Only the value is replaced, so whatever surrounds it stays as the log had it.

# Where an unquoted value ends although no delimiter says so: at `trace_id=` in any
# spelling (traceId, X-Request-ID, trace.id), whatever stands before it, because no rule
# may take a correlation ID along; and at the next pair of a pipe-delimited line.
_STOP = (r"(?!\W?(?:" + "|".join(k.replace("_", "[_.-]?") for k in sorted(PRESERVED_KEYS))
         + r""")(?:\\?["'])?\s*[:=]|\|[\w.-]+\s*[:=])""")

# `key=`, `key: `, `"key":`, `"key"=>`, then the quote that opens the value: a plain
# one, or \" inside another string. `key= next=1` is an empty value (logrus writes it
# that way), so the separator does not reach over to the next pair.
_SEP = (r"""(?:\\?["'])?(?:\s*(?:=>|:=|:(?!=))|\s+=+(?![=>])|=+(?![=>]|\s+[\w.-]+\s*=))"""
        r"""\s*(?P<q>\\?["'])?""")

# Nothing to mask: the value is masked already, or harmless up to its end. Without the
# first half a rule would fire on its own output, and `verify`, which defines residue as
# "the redactor would still act here", would never come clean. A mask from a rule for one
# kind of value, with Chinese text right behind it (`user=***REDACTED-ID***张三`), hides
# only the first part.
_GUARD = (r"(?!\*\*\*REDACTED(?!-[A-Z-]+\*\*\*[^\x00-\x7f])|" + _HARMLESS
          + r"""(?(q)(?:(?P=q)|$)|(?=[\s,;&"'}\])]|\|[\w.-]+\s*[:=]|$)))""")

# A value in quotes or brackets runs to the closing one; \" does not close ", nor does
# \\\" close \". Where the closing one is missing, because the line was cut or the
# brackets are nested, the value is the rest of the line.
_REST = r"(?:" + _STOP + r"[^\n])+"
_ESCAPE = r"""(?:\\\\\\["']|\\(?!\\\\["']).)"""
_QUOTED = r"(?:(?:(?!(?P=q))(?:" + _ESCAPE + r"|[^\\\n]))*(?=(?P=q))|" + _REST + r")"
_BRACKETED = r"""(?:\{[^{}\n]*\}|\[[^\[\]\n]*\]|(?=[\[{]\s*["'\[{])""" + _REST + r")"
# Any other value is one word, or two after an authentication scheme (`Basic dXNl…`).
_WORD = r"(?:" + _STOP + r"""[^\s,;&"'}\]])+"""
_NEXT_WORD = r"\s+(?![\w.-]+(?:=[^=\s]|\s+=|:(?:\s|$)))" + _WORD
_SCHEME = r"(?:basic|bearer|digest|negotiate|ntlm)"
# An empty value may have the next secret right behind it (`password: token: abc`). In a
# cookie only the colon says so: `Cookie: session=abc` starts with a secret name, too.
_NEXT_SECRET = r"(?<=\s)[\w.-]*?" + _SECRET_NAME
_NOT_EMPTY = r"(?!" + _NEXT_SECRET + r"""(?:\s*=|:[\s"']))"""
_NOT_EMPTY_COOKIE = r"(?!" + _NEXT_SECRET + r""":[\s"'])"""
_COOKIE_PART = r"(?:" + _STOP + r"""(?!"\s*[,}\]])[^;\s])+"""
# In text a bare `auth:` is mostly the component that wrote the line (`auth: token
# expired`, `auth: user=bob`). What follows it is a credential only when it is quoted,
# contains a digit, or is an encoded word after a scheme. The search for the digit has a
# limit, because it starts again at every `auth:`; no ordinary word is that long.
_NOT_A_COMPONENT = (r"""(?!auth\s*:\s*(?!\s)(?:[\w.-]+=[^=\s]|(?!["']|\S{0,99}\d|\S{100}|""" + _SCHEME
                    + r"""\s+(?-i:\S*(?:[a-z][A-Z]|=)))))""")


def _pairs(name: str, words: str) -> re.Pattern[str]:
    """Every NAME=value in a line. Group 1 is everything up to the value; WORDS matches
    a value that is neither quoted nor bracketed."""
    return re.compile(r"(?i)(" + name + _SEP + r")" + _GUARD
                      + r"(?(q)" + _QUOTED + r"""|(?!\\?["'])(?:""" + _BRACKETED + "|" + words + r"))")


def _pair_sub(m: re.Match[str]) -> str:
    # A function, not r"\1…": for a template `re` hashes the whole pattern on every call,
    # which doubled the time per line.
    return m.group(1) + REDACTED


def _luhn_ok(digits: str) -> bool:
    """Standard Luhn checksum. Cuts the card-number false-positive rate ~10x."""
    total, alt = 0, False
    for ch in reversed(digits):
        d = ord(ch) - 48
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def _iban_ok(s: str) -> bool:
    """ISO 13616 MOD-97 check: move the first 4 chars to the end, map letters to
    two-digit numbers (A=10 .. Z=35), and require the integer mod 97 == 1.

    Without the checksum, `\\b[A-Z]{2}\\d{2}[A-Z0-9]{10,30}\\b` also matches
    build IDs, container tags and AWS resource names.
    """
    s = s.replace(" ", "").upper()
    if not (15 <= len(s) <= 34):
        return False
    rot = s[4:] + s[:4]
    digits = "".join(str(ord(c) - 55) if c.isalpha() else c for c in rot)
    if not digits.isdigit():
        return False
    # Chunked to avoid building one enormous int for a long IBAN.
    rem = 0
    for ch in digits:
        rem = (rem * 10 + int(ch)) % 97
    return rem == 1


# IBAN: shape first, MOD-97 checksum decides.
#
# IGNORECASE because _iban_ok() upcases before checking: without it the helper
# accepted `gb82west…` while the pattern never offered it, so a log normalised
# to lower case leaked. The checksum still does the real filtering, so widening
# the shape costs nothing.
#
# A trace ID (32 hex digits) or span ID (16) passes the checksum one time in 97. No
# country issues an IBAN of that length and alphabet, except Belgium: BE + 14 digits.
_IBAN_HEAD = (r"(?!(?:[0-9a-f]{32}|(?!be\d{14})[0-9a-f]{16})(?![A-Za-z0-9_-]))"
              r"[A-Z]{2}\d{2}")
_IBAN = re.compile(r"(?i)(?<![A-Za-z0-9_-])" + _IBAN_HEAD
                   + r"(?:[ ]?[A-Z0-9]{4}){2,}[ ]?[A-Z0-9]{1,4}(?![A-Za-z0-9_-])")
_IBAN_FIRST_WORD = re.compile(_IBAN_HEAD, re.IGNORECASE)


def _iban_sub(m: re.Match[str]) -> str:
    """The pattern allows spaces between the groups, so it also takes the words behind an
    IBAN (`BE68539007547034 failed`), and those may be the next IBAN. So any word of the
    match can start one, and every word of every valid run is masked. One run in 97 is
    valid by chance: an IBAN with the first groups of the next one, say. To go on behind
    it would leave the other groups of that IBAN; its own run covers them."""
    words = m.group(0).split(" ")
    out = []
    masked = 0  # words[:masked] are written
    for i, word in enumerate(words):
        # 34 characters in groups of four are nine words at most.
        n = _IBAN_FIRST_WORD.match(word) and next(
            (n for n in range(9, 0, -1) if _iban_ok(" ".join(words[i:i + n]))), 0)
        if i >= masked:
            out.append("***REDACTED-IBAN***" if n else word)
        masked = max(masked, i + (n or 1))
    return " ".join(out)


def _pan_sub(m: re.Match[str]) -> str:
    """Redact only if it is Luhn-valid AND not the value of a numeric field."""
    raw = m.group(0)
    prefix = m.group(1) or ""
    if prefix:
        key = prefix.strip().rstrip(":=").strip().strip("\"'")
        if _NUMERIC_KEY.search(key):
            return raw
    digits = re.sub(r"[ -]", "", m.group(2))
    if not (13 <= len(digits) <= 19) or not _luhn_ok(digits):
        return raw
    return prefix + "***REDACTED-PAN***"


# Both patterns below are built so that a long run of their characters is read once. With
# a plain `\bNAME+@`, each `_-` in a run is a new place to start, and each start reads to
# the end of the run: 20 KB of `_-` took more than a second.
#
# E-mail: a match begins only where the run begins. An address that touches the one
# before it (`a@x.com-b@y.com`) begins inside a run, so the pattern takes both.
_EMAIL = (r"([.%+-]*)([A-Za-z0-9_])[A-Za-z0-9._%+-]*"
          r"@([A-Za-z0-9.-]+\.[A-Za-z]{2,})" + _END)
_EMAIL_ONE = re.compile(_EMAIL)
_EMAILS = re.compile(r"(?<![A-Za-z0-9._%+-])(?:" + _EMAIL + r")+")

# JWT: the first part is taken even when no second part follows, so the search goes on
# behind it. Header and payload are base64url JSON, so both start `eyJ`; the signature
# may be empty (alg=none).
_JWT = re.compile(_START + r"eyJ[A-Za-z0-9_-]{5,}(\.eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*)?")


def _email_sub(m: re.Match[str]) -> str:
    return _EMAIL_ONE.sub(r"\1\2***@\3", m.group(0))


def _jwt_sub(m: re.Match[str]) -> str:
    return "***REDACTED-JWT***" if m.group(1) else m.group(0)


def _cn_mobile_sub(m: re.Match[str]) -> str:
    """Mainland-China mobile (11 digits, 1[3-9]…). No `+` prefix and no dashes, so
    neither phone rule above sees it. Same key guard as the card rule: an 11-digit
    value under `order_id=` / `seq=` is an identifier, not a phone."""
    raw = m.group(0)
    prefix = m.group(1) or ""
    if prefix:
        key = prefix.strip().rstrip(":=").strip().strip("\"'")
        if _NUMERIC_KEY.search(key):
            return raw
    return prefix + "***-***-" + m.group(2)[-4:]


_CN_ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)


def _cn_id_ok(s: str) -> bool:
    """GB 11643 resident ID: a real birth date at positions 7-14 AND the ISO 7064
    MOD 11-2 check character. Either test alone lets build numbers and snowflake IDs
    through; together a random 18-digit run passes well under 0.1% of the time."""
    y, mo, d = int(s[6:10]), int(s[10:12]), int(s[12:14])
    if not 1900 <= y <= 2099:
        return False
    try:
        datetime.date(y, mo, d)
    except ValueError:
        return False
    total = sum(int(c) * w for c, w in zip(s[:17], _CN_ID_WEIGHTS))
    return "10X98765432"[total % 11] == s[17].upper()


def _cn_id_sub(m: re.Match[str]) -> str:
    raw = m.group(0)
    return "***REDACTED-ID***" if _cn_id_ok(raw) else raw


# Order matters. Broad structural secrets (private keys, headers) are redacted
# before narrow value-shaped ones, so a token inside a header is not partially
# rewritten by an earlier rule.
_RULES: list[tuple[str, re.Pattern[str], Callable[[re.Match[str]], str] | str]] = [
    ("private_key",
     re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)",
                re.DOTALL),
     "***REDACTED-PRIVATE-KEY***"),

    ("bearer",
     re.compile(_START + r"Bearer\s+[A-Za-z0-9._~+/-]+=*"),
     "Bearer " + REDACTED),

    # Any other Authorization scheme (Basic, Digest, AWS4-HMAC-SHA256, ...).
    ("authorization",
     _pairs(_NEW_SEGMENT + r"authorization", _NOT_EMPTY + _WORD + r"(?:" + _NEXT_WORD + r")?"),
     _pair_sub),

    # Scoped to the cookie pair list itself: `name=v; name2=v2`. Consuming to
    # end-of-line would also swallow the fields that usually follow in a log line. The
    # list ends at the quote that closes a JSON string, too: in a cut-off line it ran on
    # into `"password":"my`, and the rest of that password stayed in the output.
    ("cookie",
     _pairs(_NEW_SEGMENT + r"cookie",
            _NOT_EMPTY_COOKIE + _COOKIE_PART + r"(?:\s*;\s*" + _COOKIE_PART + r")*"),
     _pair_sub),

    # The user part may be empty: `redis://:pw@host` is the normal Redis/AMQP form.
    ("url_password",
     re.compile(r"://([^:/@\s]*):(?!\*\*\*@)[^@/\s]+@"),
     r"://\1:***@"),

    ("api_key",
     re.compile(_START + r"(?:sk-[A-Za-z0-9_-]{20,}"
                r"|AKIA[0-9A-Z]{16}"
                r"|ASIA[0-9A-Z]{16}"
                r"|xox[bpasr]-[A-Za-z0-9-]{10,}"
                # GitHub: personal (ghp), OAuth (gho), user-to-server (ghu),
                # app installation (ghs), refresh (ghr).
                r"|gh[pousr]_[A-Za-z0-9]{30,}"
                r"|github_pat_[A-Za-z0-9_]{20,}"
                r"|glpat-[A-Za-z0-9_-]{20,}"
                # Stripe secret and restricted keys. `pk_` is publishable by design.
                r"|[sr]k_(?:live|test)_[A-Za-z0-9]{10,}"
                r"|AIza[A-Za-z0-9_-]{30,})"),
     "***REDACTED-API-KEY***"),

    # A JWT outside an Authorization header (`jwt=…`, a callback URL, a message).
    # Runs after `bearer`, which keeps its own form.
    ("jwt", _JWT, _jwt_sub),

    # Values of secret-named keys (password=hunter2, db_password: "a b", sid=9f8e).
    ("secret_kv",
     _pairs(_NOT_A_COMPONENT + _SECRET_NAME,
            _NOT_EMPTY + r"(?:" + _SCHEME + _NEXT_WORD + r"|" + _WORD + r")"),
     _pair_sub),

    ("govt_id",
     re.compile(_START + r"\d{3}-\d{2}-\d{4}" + _END),
     "***REDACTED-ID***"),

    # Mainland-China resident ID: 17 digits + a check character. Runs before the
    # card rules, which would otherwise eat an all-digit ID that happens to pass Luhn.
    ("cn_id",
     re.compile(r"(?<![A-Za-z0-9_.-])\d{17}[\dXx](?![A-Za-z0-9_.-])"),
     _cn_id_sub),

    # Runs before the PAN rules so a numeric IBAN body is not partially eaten as a card
    # number.
    ("iban", _IBAN, _iban_sub),

    # Card numbers: grouped or contiguous, Luhn-checked, and skipped when the
    # preceding field name says the value is numeric (epoch millis are 13 digits).
    ("pan",
     re.compile(r"(?<![A-Za-z0-9_.-])" + _KEY_PREFIX
                + r"(\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{1,7})(?![A-Za-z0-9_.-])"),
     _pan_sub),
    ("pan",
     re.compile(r"(?<![A-Za-z0-9_.-])" + _KEY_PREFIX + r"(\d{13,19})(?![A-Za-z0-9_.-])"),
     _pan_sub),

    # Phones require an explicit international prefix or NANP shape, so that
    # ISO-8601 timestamps and version strings are not mangled.
    #
    # The middle digits are masked and the LAST FOUR are kept, which is what both
    # SKILL.md Gate 2 and log-pii-redaction.md promise ("mask middle digits").
    # An earlier version masked everything, quietly contradicting both.
    ("phone",
     re.compile(r"\+\d{1,3}[- ]?\(?\d{2,4}\)?[- ]?\d{3,4}[- ]?(\d{4})" + _END),
     r"+***-***-\1"),
    ("phone",
     re.compile(r"(?<![A-Za-z0-9_.-])\d{3}-\d{3}-(\d{4})(?![A-Za-z0-9_.-])"),
     r"***-***-\1"),
    ("phone",
     re.compile(r"(?<![A-Za-z0-9_.+-])" + _KEY_PREFIX + r"(1[3-9]\d{9})(?![A-Za-z0-9_.-])"),
     _cn_mobile_sub),

    ("email", _EMAILS, _email_sub),
]

_IP_RULE = ("ip", re.compile(r"(?<![A-Za-z0-9_.])(?:\d{1,3}\.){3}\d{1,3}(?![A-Za-z0-9_.])"),
            "<masked-ip>")

# --redact-user-id in TEXT logs. The JSON walker matches EXTERNAL_ONLY_KEYS by
# field name, but plain-text lines (and the non-JSON continuation lines inside a
# JSON stream, e.g. a stack trace) never reach it. Without this rule an external
# report leaked `user_id=u-17 tenant_id=acme` verbatim while verify said clean.
#
# As with the secrets, an empty value may have the next key right behind it
# (`tenant_id: user_id: 42`).
_EXTERNAL_KV_RULE = (
    "external_kv",
    _pairs(_EXTERNAL_NAME,
           r"(?!(?<=\s)[A-Za-z0-9_.-]*?" + _EXTERNAL_NAME + r"""(?:\s*=|:[\s"']))""" + _WORD),
    _pair_sub)

# Rules that indicate a genuine secret whatever the surrounding field is called.
# Applied even to PRESERVED_KEYS, because "the key is named trace_id" is not
# evidence that its value is safe -- an email or token parked in a correlation
# field is still a leak.
_SECRET_RULE_NAMES = frozenset({
    "private_key", "bearer", "authorization", "cookie",
    "url_password", "api_key", "jwt", "secret_kv", "email", "govt_id",
    # IBAN belongs here even though it is value-shaped: MOD-97 makes a false
    # positive very unlikely, so it is safe to run over preserved correlation
    # fields. Without it, a valid IBAN misfiled into trace_id survived verbatim.
    # `pan` and `phone` stay out: a decimal trace_id can pass Luhn.
    "iban",
})

# Numeric-shape rules that a numeric field name (order_id, ts, seq) vetoes. Text
# mode applies the veto inside the callbacks via the captured key; the JSON walker
# has the key separately and passes it as numeric_field.
_NUMERIC_SHAPE_RULES = frozenset({"pan", "phone"})

# A private key spans many lines, but the CLI reads one line at a time, so the
# DOTALL rule above can never match through a stream. These anchors drive a
# small state machine in Redactor.line().
_KEY_BEGIN = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
_KEY_END = re.compile(r"-----END [A-Z ]*PRIVATE KEY-----")

# `verify` deliberately has NO pattern list of its own. An earlier version kept a
# separate six-entry table, which silently omitted `secret_kv`, `cookie`,
# `session`, `pan` and `phone` -- so `password=hunter2` and `Cookie: session=abc`
# were reported as "verify: clean". A verifier that misses a category the
# redactor advertises is worse than none, because it turns an unchecked leak into
# a positive assurance.
#
# Instead, residue is defined as "the redactor would still change this", which
# cannot drift from _RULES because it IS _RULES. This requires the rules to be
# idempotent at the counter level, which test_redact_log.py pins per category.


class Redactor:
    """Applies the rule set to text or parsed JSON, counting what it changed."""

    def __init__(self, mask_ip: bool = False, redact_user_id: bool = False) -> None:
        self.rules = list(_RULES)
        if mask_ip:
            self.rules.append(_IP_RULE)
        if redact_user_id:
            self.rules.append(_EXTERNAL_KV_RULE)
        self.redact_user_id = redact_user_id
        self.counts: dict[str, int] = {}
        self.lines = 0
        self.json_parsed = 0
        self.json_failed = 0
        self._in_private_key = False

    def _bump(self, name: str, n: int) -> None:
        if n:
            self.counts[name] = self.counts.get(name, 0) + n

    def text(self, s: str, secrets_only: bool = False, numeric_field: bool = False) -> str:
        """Apply the rule set. secrets_only skips the numeric-shape PII rules
        (card, phone), which produce false positives on identifier values.

        Counts CHANGES, not matches. `re.subn` reports how often the pattern
        matched, but the callback rules (pan, iban) deliberately decline when the
        checksum fails and return the text unchanged. Counting matches made
        `verify` -- which defines residue as "the redactor would still act here"
        -- fail on any log containing a 13-19 digit order number or an epoch
        timestamp, because the PAN rule matched and then declined.
        """
        for name, pattern, repl in self.rules:
            if secrets_only and name not in _SECRET_RULE_NAMES:
                continue
            if numeric_field and name in _NUMERIC_SHAPE_RULES:
                continue
            if callable(repl):
                changed = 0

                def _counting(m: re.Match[str], _r=repl) -> str:
                    nonlocal changed
                    out = _r(m)
                    if out != m.group(0):
                        changed += 1
                    return out

                s = pattern.sub(_counting, s)
                n = changed
            else:
                s, n = pattern.subn(repl, s)
            self._bump(name, n)
        return s

    def _private_key_block(self, raw: str) -> str | None:
        """Streaming state machine for PEM blocks spanning multiple lines.

        Returns the replacement line, or None if this line is not part of a
        multi-line key block. Single-line BEGIN...END pairs are left to the
        ordinary rule so the surrounding text on that line survives.
        """
        ends = [m.end() for m in _KEY_END.finditer(raw)]
        # A BEGIN that no END follows: the block is still open after this line.
        begin = _KEY_BEGIN.search(raw, ends[-1] if ends else 0)
        if self._in_private_key:
            self._in_private_key = not ends or begin is not None
            return ""  # body and END line are dropped entirely
        if begin is None:
            return None
        self._in_private_key = True
        self._bump("private_key", 1)
        # What follows on the same line is key material, too: a JSON log writes the
        # block with \n in it, and the collector may have cut the line.
        return self.text(raw[:begin.start()]) + "***REDACTED-PRIVATE-KEY***"

    def _walk(self, node: object, key: str = "") -> object:
        if isinstance(node, dict):
            out = {}
            for k, v in node.items():
                if k.lower() in PRESERVED_KEYS and isinstance(v, str):
                    # Preserve the field, but still scan its value: a correlation
                    # key is not a licence to emit whatever it happens to hold.
                    # Numeric-shape rules stay off so a decimal trace_id is not
                    # eaten as a card number.
                    v = self.text(v, secrets_only=True)
                elif is_secret_key(k) or (self.redact_user_id and _EXTERNAL_KEY.search(k)):
                    # A state (`true`, null, "expired") carries no secret; erasing it
                    # only hides what happened. Nor may the rule fire on its own mask:
                    # verify() would report a permanent false leak.
                    if not is_harmless(v):
                        v = REDACTED
                        self._bump("json_key:" + k.lower(), 1)
                else:
                    v = self._walk(v, k)
                # A key can be data itself: {"alice@example.com": 3}. One made of digits
                # is judged like a bare number, by the name above it. Ordinary names are
                # skipped: the shortest value a rule knows by its shape has 15 characters.
                if len(k) > 14 or not (k.isascii() and k.isidentifier()):
                    k = self.text(k, numeric_field=k.isdigit() and not _PHONE_OR_CARD_KEY.search(key))
                    if k in out:  # two addresses can share one mask
                        k = f"{k}#{len(out)}"
                out[k] = v
            return out
        if isinstance(node, list):
            return [self._walk(v, key) for v in node]
        if isinstance(node, str) or (type(node) is int and _PHONE_OR_CARD_KEY.search(key)):
            # The text rules see only the value, so the key guard that keeps
            # `order_id=4111…` out of the card rule in text mode is applied here.
            value = self.text(str(node), numeric_field=bool(_NUMERIC_KEY.search(key)))
            return node if value == str(node) else value
        return node

    def _find_json(self, raw: str, json_mode: bool) -> tuple[int, object, int]:
        """Start, value and end of the JSON in RAW; ValueError when there is none.

        --json says that the whole line is JSON. Without it, and behind the prefix that
        `kubectl logs --timestamps` adds, it is the first object on the line.
        """
        if json_mode:
            try:
                obj = json.loads(raw)
                self.json_parsed += 1
                return 0, obj, len(raw)
            except (ValueError, RecursionError):
                self.json_failed += 1
        start = raw.index("{")
        obj, end = json.JSONDecoder().raw_decode(raw, start)
        return start, obj, end

    def line(self, raw: str, json_mode: bool) -> str:
        self.lines += 1
        block = self._private_key_block(raw)
        if block is not None:
            return block
        if not raw.strip():
            return raw
        # An object is walked as JSON even when --json was forgotten. The text rules know
        # neither nesting nor escapes: they would leave a line that no longer parses, and
        # `verify` would judge it differently from `verify --json`.
        try:
            start, obj, end = self._find_json(raw, json_mode)
            # The object stands in for a value, so `credentials={…}` is masked whole, as
            # it is under a JSON key.
            around = self.text(raw[:start] + _OBJECT + raw[end:])
            if _OBJECT not in around:
                return around
            walked, source = self._walk(obj), raw[start:end]
            if json_mode or walked != obj:
                spaced = not json_mode and '": ' in source  # keep `grep '"level": "ERROR"'` working
                source = json.dumps(walked, ensure_ascii=False,
                                    separators=(", ", ": ") if spaced else (",", ":"))
                source.encode("utf-8")  # half an emoji cannot be written: a ValueError
            return around.replace(_OBJECT, source, 1)
        except (ValueError, RecursionError):
            # Stack-trace continuation lines and mixed formats land here.
            return self.text(raw)

    def summary(self) -> dict[str, object]:
        return {
            "lines": self.lines,
            "json_parsed": self.json_parsed,
            "json_unparsed": self.json_failed,
            "categories": dict(sorted(self.counts.items())),
        }


def verify(stream: Iterable[str], json_mode: bool = False, *,
           mask_ip: bool = False, redact_user_id: bool = False) -> dict[str, int]:
    """Return residual-secret hits per category. Empty dict means clean.

    Residue is whatever the redactor would still act on, so the check can never
    cover fewer categories than the redactor implements.

    The policy flags MUST be passed through. Verifying an external-facing file
    with a default Redactor checks a weaker policy than the one that produced it
    and reports `clean` on output still carrying user_id, tenant_id and IPs --
    the verifier has to know which policy it is verifying against.
    """
    red = Redactor(mask_ip=mask_ip, redact_user_id=redact_user_id)
    for raw in stream:
        red.line(raw.rstrip("\n"), json_mode)
    return dict(sorted(red.counts.items()))


def _open_exclusive(path: str):
    """Create PATH for writing, refusing to clobber or follow anything.

    O_EXCL fails if the path exists at all, which also defeats a symlink planted
    at the destination -- the redacted copy of a log must never be able to
    overwrite the log itself, or any other existing file.
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    return os.fdopen(fd, "w", encoding="utf-8")


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("path", nargs="?", default="-", help="log file, or - for stdin")
    p.add_argument("--json", action="store_true",
                   help="every line is JSON: print it compact and count the lines that "
                        "do not parse. What is redacted is the same without this flag")
    p.add_argument("--mask-ip", action="store_true",
                   help="also mask IPv4 addresses (do this for reports leaving the company)")
    p.add_argument("--redact-user-id", action="store_true",
                   help="also redact user_id / email / tenant_id / org_id "
                        "(external-facing reports)")
    p.add_argument("--summary-json", action="store_true",
                   help="emit the stderr summary as JSON")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    # scan and verify deliberately have NO output option. Their read-only-ness is
    # enforced by the parser, which is what makes it safe to auto-approve them.
    _add_common(sub.add_parser("scan", help="redact to stdout (read-only)"))
    _add_common(sub.add_parser("verify", help="report residual secrets (read-only); "
                                              "exit 1 if any are found"))

    w = sub.add_parser("write", help="redact to a file (WRITES; not auto-approved)")
    _add_common(w)
    w.add_argument("-o", "--output", metavar="PATH", required=True,
                   help="destination, created with O_EXCL|O_NOFOLLOW: an existing "
                        "path, symlink, or non-regular file is refused, so a "
                        "redaction pass can never overwrite the log it is reading")

    args = ap.parse_args(argv)

    src = sys.stdin if args.path == "-" else open(args.path, encoding="utf-8", errors="replace")
    try:
        if args.cmd == "verify":
            # The verifier must apply the SAME policy as the redaction it checks.
            # Verifying an external-facing file without these flags reported
            # `clean` on output still containing user_id and IP addresses.
            hits = verify(src, args.json, mask_ip=args.mask_ip,
                          redact_user_id=args.redact_user_id)
            if hits:
                print("RESIDUAL SECRETS FOUND: "
                      + ", ".join(f"{k}={v}" for k, v in hits.items()), file=sys.stderr)
                return 1
            print("verify: clean", file=sys.stderr)
            return 0

        out = sys.stdout
        if args.cmd == "write":
            try:
                out = _open_exclusive(args.output)
            except OSError as e:
                print(f"refusing to write {args.output!r}: {e}", file=sys.stderr)
                return 2

        red = Redactor(mask_ip=args.mask_ip, redact_user_id=args.redact_user_id)
        try:
            for raw in src:
                out.write(red.line(raw.rstrip("\n"), args.json) + "\n")
        finally:
            if out is not sys.stdout:
                out.close()
    finally:
        if src is not sys.stdin:
            src.close()

    summary = red.summary()
    if args.summary_json:
        print(json.dumps(summary), file=sys.stderr)
    else:
        cats = summary["categories"]
        rendered = ", ".join(f"{k}={v}" for k, v in cats.items()) if cats else "none detected"
        print(f"redacted {summary['lines']} lines; categories: {rendered}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
