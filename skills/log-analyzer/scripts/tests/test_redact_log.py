"""Behavioural tests for scripts/redact_log.py.

These tests EXECUTE the redactor. The previous test suite only asserted that the
string "REDACTED" appeared somewhere in the documentation, which is why two
non-working redaction recipes shipped undetected. Every assertion here is about
observed output, and every category promised by SKILL.md Gate 2 has both a
positive (it is redacted) and a negative (it is not over-redacted) case.
"""

from __future__ import annotations

import importlib.util
import io
import json
import pathlib
import re
import subprocess
import sys
import time

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1]
SCRIPT_PATH = SCRIPTS / "redact_log.py"


def _load():
    # This repo runs pytest with --import-mode=importlib, so a bare sibling
    # import does not resolve. Load by path and register before executing.
    spec = importlib.util.spec_from_file_location("redact_log", SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["redact_log"] = mod
    spec.loader.exec_module(mod)
    return mod


R = _load()


def red(text: str, **kw) -> str:
    return R.Redactor(**kw).text(text)


def red_json(line: str, **kw) -> dict:
    return json.loads(R.Redactor(**kw).line(line, json_mode=True))


# ──────────────────────────────────────────────────────────────────────
class TestSecretsAreRedacted:
    """Positive cases: every Gate 2 class must actually disappear."""

    def test_bearer_token(self):
        out = red("auth failed Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJhIjoxfQ.sig")
        assert "eyJhbGciOiJIUzI1NiJ9" not in out
        assert "REDACTED" in out

    def test_basic_auth_scheme(self):
        out = red("Authorization: Basic YWxpY2U6aHVudGVyMg==")
        assert "YWxpY2U6aHVudGVyMg" not in out

    @pytest.mark.parametrize("secret", [
        "sk-abcdefghijklmnopqrstuvwxyz012345",
        "AKIAIOSFODNN7EXAMPLE",
        "xoxb-123456789012-abcdefghijkl",
        "ghp_abcdefghijklmnopqrstuvwxyz0123456789",
        "glpat-abcdefghijklmnopqrstu",
        "AIzaSyA1234567890abcdefghijklmnopqrstuv",
    ])
    def test_api_keys(self, secret):
        out = red(f"call failed key={secret} status=401")
        assert secret not in out, f"{secret!r} survived redaction"

    def test_url_password(self):
        out = red('dial error dsn="postgres://appuser:hunter2@db.internal:5432/orders"')
        assert "hunter2" not in out
        assert "appuser" in out, "username is not a secret and aids debugging"

    def test_cookie_header(self):
        out = red("req Cookie: session=abc123; theme=dark")
        assert "abc123" not in out

    def test_bare_session_id(self):
        out = red("resume sessionid=9f8e7d6c5b4a3210 ok")
        assert "9f8e7d6c5b4a3210" not in out

    def test_password_key_value(self):
        out = red("login attempt user=bob password=hunter2 result=fail")
        assert "hunter2" not in out
        assert "bob" in out

    def test_email(self):
        out = red("notify alice@example.com failed")
        assert "alice@example.com" not in out
        assert "a***@example.com" in out, "domain must survive for triage"

    def test_ssn(self):
        assert "123-45-6789" not in red("kyc record 123-45-6789 rejected")

    def test_credit_card_luhn_valid(self):
        # 4111111111111111 is the canonical Luhn-valid test PAN.
        out = red("charge failed card=4111111111111111 amount=20")
        assert "4111111111111111" not in out
        assert "REDACTED-PAN" in out

    def test_grouped_credit_card(self):
        out = red("card 4111 1111 1111 1111 declined")
        assert "4111 1111 1111 1111" not in out

    def test_international_phone(self):
        assert "+1-555-123-4567" not in red("sms to +1-555-123-4567 failed")

    def test_private_key_block(self):
        blob = ("-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA\n"
                "-----END RSA PRIVATE KEY-----")
        out = red(blob)
        assert "MIIEowIBAAKCAQEA" not in out
        assert "REDACTED-PRIVATE-KEY" in out


# ──────────────────────────────────────────────────────────────────────
class TestNoOverRedaction:
    """Negative cases. Over-redaction destroys the investigation."""

    def test_trace_id_survives(self):
        tid = "4bf92f3577b34da6a3ce929d0e0e4736"
        assert tid in red(f"timeout trace_id={tid} svc=checkout")

    def test_request_id_survives(self):
        assert "req-01HX8Z9K2M" in red("fail request_id=req-01HX8Z9K2M")

    def test_iso8601_timestamp_survives(self):
        line = "2026-04-28T08:14:31.047Z ERROR reserveStock deadline"
        assert "2026-04-28T08:14:31.047Z" in red(line), \
            "a greedy phone regex mangles ISO timestamps"

    def test_epoch_millis_not_treated_as_card(self):
        # 1714298071049 is a real epoch-ms value that ALSO passes Luhn, so only
        # the field-name guard can save it. Do not swap in a Luhn-failing value:
        # that silently turns this test into a duplicate of the Luhn test below.
        assert R._luhn_ok("1714298071049"), "fixture must be Luhn-valid to be meaningful"
        for key in ("time", "ts", "timestamp", "epoch_ms"):
            line = f"{key}=1714298071049 level=error"
            assert "1714298071049" in red(line), f"{key} value was eaten as a PAN"

    def test_luhn_invalid_long_digits_survive(self):
        # An internal 16-digit order number that fails Luhn is not a card.
        assert not R._luhn_ok("1234567890123456")
        assert "1234567890123456" in red("order=1234567890123456 failed")

    def test_cookie_rule_stops_at_the_cookie_list(self):
        """Consuming to end-of-line swallowed the correlation IDs that follow,
        contradicting the promise to preserve them."""
        out = red("GET /x Cookie: session=abc; theme=dark "
                  "trace_id=4bf92f35 request_id=req-77 status=500")
        assert "abc" not in out and "theme=dark" not in out
        for keep in ("trace_id=4bf92f35", "request_id=req-77", "status=500"):
            assert keep in out, f"cookie rule ate {keep}"

    def test_numeric_correlation_id_survives_in_json(self):
        # Some tracing SDKs emit decimal trace IDs. 1234567890123452 is
        # Luhn-valid, so PRESERVED_KEYS is the only thing protecting it.
        assert R._luhn_ok("1234567890123452"), "fixture must be Luhn-valid"
        out = red_json('{"trace_id":"1234567890123452","msg":"ok"}')
        assert out["trace_id"] == "1234567890123452", \
            "a numeric trace_id must not be redacted as a card number"

    def test_semver_and_ports_survive(self):
        line = "inventory-svc v1.23.4 listening on 0.0.0.0:8080 pid=41235"
        assert "v1.23.4" in red(line)
        assert "8080" in red(line)

    def test_ip_kept_by_default_masked_on_request(self):
        line = "peer 203.0.113.42 reset"
        assert "203.0.113.42" in red(line), "internal reports keep IPs"
        assert "203.0.113.42" not in red(line, mask_ip=True)

    def test_already_redacted_text_is_idempotent(self):
        once = red("Authorization: Bearer eyJabcdefghijklmnop")
        assert red(once) == once, "re-running the redactor must be a no-op"


# ──────────────────────────────────────────────────────────────────────
class TestJsonMode:

    def test_sensitive_key_redacted_regardless_of_value_shape(self):
        out = red_json('{"password":"a","level":"ERROR"}')
        assert out["password"] == R.REDACTED
        assert out["level"] == "ERROR"

    def test_correlation_keys_preserved(self):
        tid = "4bf92f3577b34da6a3ce929d0e0e4736"
        out = red_json(f'{{"trace_id":"{tid}","span_id":"00f067aa","msg":"x"}}')
        assert out["trace_id"] == tid
        assert out["span_id"] == "00f067aa"

    @pytest.mark.parametrize("secret,marker", [
        # For email the domain is deliberately retained everywhere (it aids
        # triage); the identifying local part is what must not survive.
        ("alice@example.com", "alice"),
        ("Bearer eyJhbGciOiJIUzI1NiJ9.abc", "eyJhbGciOiJIUzI1NiJ9"),
        ("sk-abcdefghijklmnopqrstuvwxyz012345", "sk-abcdefghij"),
        ("postgres://u:hunter2@db/orders", "hunter2"),
    ])
    def test_preserved_key_is_not_a_bypass(self, secret, marker):
        """Preserving the FIELD must not mean trusting its VALUE. Anything that
        lands in a correlation field -- misconfigured propagation, a caller
        stuffing user input -- is still a leak."""
        out = red_json(json.dumps({"trace_id": secret, "msg": "x"}))
        assert marker not in out["trace_id"], \
            f"secret survived because the key was named trace_id: {out['trace_id']!r}"

    def test_nested_values_redacted(self):
        out = red_json('{"http":{"headers":{"authorization":"Bearer eyJabc"}},"n":1}')
        assert "eyJabc" not in json.dumps(out)

    def test_secret_inside_free_text_message(self):
        out = red_json('{"msg":"failed for alice@example.com","level":"WARN"}')
        assert "alice@example.com" not in out["msg"]
        assert out["level"] == "WARN"

    def test_numeric_epoch_field_untouched(self):
        out = red_json('{"time":1714298071040,"msg":"ok"}')
        assert out["time"] == 1714298071040

    def test_non_json_line_falls_back_to_text_mode(self):
        r = R.Redactor()
        out = r.line("\tat com.example.Foo(Foo.java:42) user=bob@example.com", json_mode=True)
        assert "bob@example.com" not in out
        assert r.json_failed == 1, "stack-trace lines must be counted, not dropped"


# ──────────────────────────────────────────────────────────────────────
class TestVerifyMode:

    def test_detects_residual_secret(self):
        hits = R.verify(["Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc"])
        assert hits, "verify must flag an unredacted bearer token"

    def test_clean_after_redaction(self):
        raw = ("2026-04-28T08:14:31Z ERROR auth Bearer eyJhbGciOiJIUzI1NiJ9.sig "
               "user alice@example.com ssn 123-45-6789 "
               "dsn postgres://u:pw@h/db trace_id=4bf92f35")
        assert R.verify([red(raw)]) == {}, "redactor output must pass its own verifier"

    @pytest.mark.parametrize("line,category", [
        ("login user=bob password=hunter2", "secret_kv"),
        ("req Cookie: session=abc123; theme=dark", "cookie"),
        ("resume sessionid=9f8e7d6c5b4a3210", "secret_kv"),
        ("charge card=4111111111111111", "pan"),
        ("sms to +1-555-123-4567", "phone"),
        ("Authorization: Basic YWxpY2U6aHVudGVyMg==", "authorization"),
        ("kyc 123-45-6789", "govt_id"),
        ("notify alice@example.com", "email"),
        ("dsn postgres://u:pw@h/db", "url_password"),
        ("key=sk-abcdefghijklmnopqrstuvwxyz012345", "api_key"),
    ])
    def test_verify_covers_every_category(self, line, category):
        """A verifier narrower than the redactor converts an unchecked leak into
        a positive assurance. `password=` and `Cookie:` were both reported clean
        by an earlier six-entry residue table."""
        hits = R.verify([line])
        assert category in hits, f"verify missed {category}: {line!r} reported clean"

    def test_verify_covers_all_declared_rules(self):
        """Structural guard: no rule may exist that verify cannot detect."""
        rule_names = {name for name, _, _ in R._RULES}
        probes = {
            "private_key": "-----BEGIN RSA PRIVATE KEY-----",
            "bearer": "Bearer eyJhbGciOiJIUzI1NiJ9.abc",
            "authorization": "Authorization: Basic YWxpY2U=",
            "cookie": "Cookie: a=b",
            "url_password": "postgres://u:pw@h/db",
            "api_key": "sk-abcdefghijklmnopqrstuvwxyz012345",
            "secret_kv": "password=hunter2", "govt_id": "123-45-6789",
            "pan": "4111111111111111", "phone": "+1-555-123-4567",
            "email": "alice@example.com", "iban": "GB82WEST12345698765432",
            "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2ln",
            "cn_id": "11010519491231002X",
        }
        # Rules only active under a policy flag are probed in their own tests.
        rule_names -= {"ip", "external_kv"}
        assert rule_names <= set(probes), \
            f"new rule with no verify probe: {rule_names - set(probes)}"
        for name, probe in probes.items():
            assert name in R.verify([probe]), f"verify cannot detect rule {name!r}"

    @pytest.mark.parametrize("mode", [
        {}, {"mask_ip": True}, {"redact_user_id": True},
        {"mask_ip": True, "redact_user_id": True},
    ])
    def test_json_key_redaction_is_counter_idempotent(self, mode):
        """Key-based redaction must not re-fire on its own sentinel, or the
        external round trip (scan -> verify with the same flags) never converges."""
        line = json.dumps({"password": "x", "user_id": "u-1", "tenant_id": "acme",
                           "src_ip": "203.0.113.42", "trace_id": "t1"})
        once = R.Redactor(**mode).line(line, json_mode=True)
        r2 = R.Redactor(**mode)
        assert r2.line(once, json_mode=True) == once
        assert not r2.counts, f"re-fired with {mode}: {dict(r2.counts)}"

    @pytest.mark.parametrize("line", [
        "Authorization: Bearer eyJabcdefghijkl", "Authorization: Basic YWxpY2U6cHc=",
        "req Cookie: session=abc123; theme=dark", "resume sessionid=9f8e7d6c5b4a3210",
        "dsn postgres://appuser:hunter2@db/orders", "user=bob password=hunter2",
        "key=sk-abcdefghijklmnopqrstuvwxyz012345", "kyc 123-45-6789",
        "card=4111111111111111", "sms +1-555-123-4567", "notify alice@example.com",
    ])
    def test_rules_are_counter_idempotent(self, line):
        """verify() defines residue as 'the redactor would still act here', so a
        rule that re-fires on its own output reports a permanent false leak."""
        once = red(line)
        assert R.verify([once]) == {}, \
            f"redacting {line!r} yields {once!r}, which verify still flags"


# ──────────────────────────────────────────────────────────────────────
class TestCliContract:
    """The reference docs tell the user to run these exact invocations."""

    def _run(self, args, stdin):
        return subprocess.run(
            [sys.executable, str(SCRIPT_PATH), *args],
            input=stdin, capture_output=True, text=True, timeout=60,
        )

    def test_text_mode_stdin(self):
        p = self._run(["scan"], "user alice@example.com Bearer eyJabcdefghij\n")
        assert p.returncode == 0, p.stderr
        assert "alice@example.com" not in p.stdout
        assert "categories:" in p.stderr

    def test_json_mode_stdin(self):
        p = self._run(["scan", "--json"], '{"msg":"hi","password":"x","trace_id":"t1"}\n')
        assert p.returncode == 0, p.stderr
        out = json.loads(p.stdout)
        assert out["password"] == R.REDACTED
        assert out["trace_id"] == "t1"

    def test_verify_exit_codes(self):
        dirty = self._run(["verify"], "Bearer eyJhbGciOiJIUzI1NiJ9.abcdef\n")
        assert dirty.returncode == 1, "verify must exit non-zero on residue"
        clean = self._run(["verify"], "level=info msg=ok trace_id=abc\n")
        assert clean.returncode == 0, clean.stderr

    def test_summary_json_is_parseable(self):
        p = self._run(["scan", "--summary-json"], "user alice@example.com\n")
        summary = json.loads(p.stderr.strip().splitlines()[-1])
        assert summary["lines"] == 1
        assert summary["categories"].get("email") == 1

    def test_multiline_private_key_via_cli(self):
        """The PEM rule is DOTALL, but the CLI reads one line at a time, so the
        rule could never fire through the real entry point. The library-level
        test passed the whole blob as one string and so never caught it -- always
        exercise the shipped path, not just the function."""
        pem = ("2026-04-28T08:00:00Z ERROR key load failed\n"
               "-----BEGIN RSA PRIVATE KEY-----\n"
               "MIIEowIBAAKCAQEAsecretmaterialhere\n"
               "AnotherLineOfSecretMaterial\n"
               "-----END RSA PRIVATE KEY-----\n"
               "2026-04-28T08:00:01Z INFO continuing\n")
        p = self._run(["scan"], pem)
        assert p.returncode == 0, p.stderr
        assert "secretmaterial" not in p.stdout.lower(), "private key body leaked"
        assert "REDACTED-PRIVATE-KEY" in p.stdout
        assert "continuing" in p.stdout, "lines after the block must survive"

    def test_multiline_private_key_fails_verify(self):
        pem = ("-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBsecret\n"
               "-----END RSA PRIVATE KEY-----\n")
        assert self._run(["verify"], pem).returncode == 1

    def test_line_count_preserved_across_a_key_block(self):
        """Blank placeholders keep line offsets aligned with the original file,
        so `path:line` citations in a report still point at the right place."""
        src = "a\n-----BEGIN RSA PRIVATE KEY-----\nbody\n-----END RSA PRIVATE KEY-----\nz\n"
        p = self._run(["scan"], src)
        assert len(p.stdout.splitlines()) == len(src.splitlines())


# ──────────────────────────────────────────────────────────────────────
class TestOutputFlag:
    """--output exists so the mandatory redaction step needs no shell `>`,
    which the Command Safety Contract forbids."""

    def _run(self, args, stdin=""):
        return subprocess.run([sys.executable, str(SCRIPT_PATH), *args],
                              input=stdin, capture_output=True, text=True, timeout=60)

    def test_writes_the_file(self, tmp_path):
        dst = tmp_path / "clean.log"
        p = self._run(["write", "--output", str(dst)], "user alice@example.com\n")
        assert p.returncode == 0, p.stderr
        assert "alice@example.com" not in dst.read_text()
        assert "a***@example.com" in dst.read_text()

    def test_refuses_to_overwrite_existing(self, tmp_path):
        dst = tmp_path / "exists.log"
        dst.write_text("ORIGINAL LOG DATA")
        p = self._run(["write", "--output", str(dst)], "x\n")
        assert p.returncode == 2, "must refuse rather than clobber"
        assert dst.read_text() == "ORIGINAL LOG DATA", "existing file was modified"

    def test_refuses_symlink_destination(self, tmp_path):
        target = tmp_path / "victim.log"
        target.write_text("VICTIM")
        link = tmp_path / "link.log"
        link.symlink_to(target)
        p = self._run(["write", "--output", str(link)], "x\n")
        assert p.returncode == 2, "must not follow a symlink to an existing file"
        assert target.read_text() == "VICTIM"

    def test_cannot_redact_a_log_onto_itself(self, tmp_path):
        src = tmp_path / "app.log"
        src.write_text("user alice@example.com\n")
        p = self._run(["write", str(src), "--output", str(src)])
        assert p.returncode == 2
        assert "alice@example.com" in src.read_text(), "source log was destroyed"

    def test_verify_rejects_output_flag(self, tmp_path):
        p = self._run(["verify", "--output", str(tmp_path / "x")], "x\n")
        assert p.returncode != 0, "verify writes no output; combining is a mistake"

    @pytest.mark.parametrize("sub", ["scan", "verify"])
    def test_readonly_subcommands_cannot_write(self, sub, tmp_path):
        """These two are AUTO-APPROVED in SKILL.md, so their inability to create a
        file is a security property, not a convenience. Enforce it by execution:
        the previous single entry point was justified as 'stdout only' while
        accepting --output."""
        dest = tmp_path / "must_not_exist"
        p = self._run([sub, "--output", str(dest)], "x\n")
        assert p.returncode != 0
        assert not dest.exists(), f"{sub} created a file"
        p2 = self._run([sub, "-o", str(dest)], "x\n")
        assert p2.returncode != 0 and not dest.exists(), f"{sub} accepted -o"

    def test_write_requires_an_explicit_output(self):
        """`write` with no -o would silently behave like `scan`, blurring the
        very boundary the split exists to draw."""
        p = self._run(["write"], "x\n")
        assert p.returncode != 0, "write must demand --output"


# ──────────────────────────────────────────────────────────────────────
class TestVerifyMatchesRedactionPolicy:
    """`verify` checks the policy it is told about. Told the wrong policy, it
    reports `clean` on a file that is not clean for its intended audience."""

    EXTERNAL = ('{"user_id":"u-4471","tenant_id":"acme-corp","org_id":"org-991",'
                '"src_ip":"203.0.113.42","trace_id":"t-1","msg":"ok"}')

    def _run(self, args, stdin=""):
        return subprocess.run([sys.executable, str(SCRIPT_PATH), *args],
                              input=stdin, capture_output=True, text=True, timeout=60)

    def test_external_flags_are_honoured_by_verify(self):
        p = self._run(["verify", "--json", "--mask-ip", "--redact-user-id"],
                      self.EXTERNAL + "\n")
        assert p.returncode == 1, (
            "verify reported clean on a file carrying user_id, tenant_id and an IP "
            "while being asked to check the external policy"
        )
        for cat in ("user_id", "tenant_id", "ip"):
            assert cat in p.stderr, f"verify did not report residual {cat}"

    def test_internal_policy_still_passes_the_same_file(self):
        """Guards the over-correction: those fields are legitimately KEPT for an
        internal report, so the default policy must not flag them."""
        p = self._run(["verify", "--json"], self.EXTERNAL + "\n")
        assert p.returncode == 0, p.stderr

    @pytest.mark.parametrize("key", [
        "user_id", "tenant_id", "org_id", "account_id", "customer_id",
        "username", "user_email", "email",
    ])
    @pytest.mark.parametrize("fmt", ["json", "text", "text_in_json_stream"])
    def test_external_mode_covers_the_list_in_every_format(self, key, fmt):
        """EXTERNAL_ONLY_KEYS originally lived only in the JSON walker, so a plain
        text log -- and any non-JSON continuation line inside a JSON stream, such
        as a stack-trace frame -- leaked `user_id=` and `tenant_id=` verbatim."""
        r = R.Redactor(redact_user_id=True)
        if fmt == "json":
            out = r.line(json.dumps({key: "sensitive-value", "trace_id": "t1"}),
                         json_mode=True)
        elif fmt == "text":
            out = r.line(f"req {key}=sensitive-value trace_id=t1", json_mode=False)
        else:
            out = r.line(f"\tat Foo.java:42 {key}=sensitive-value trace_id=t1",
                         json_mode=True)  # unparseable -> text fallback
        assert "sensitive-value" not in out, \
            f"{key} survived an external-report redaction in {fmt} form: {out}"
        assert "t1" in out, "correlation ID must still survive"

    @pytest.mark.parametrize("key", ["user_id", "tenant_id", "org_id"])
    @pytest.mark.parametrize("fmt", ["json", "text"])
    def test_internal_mode_keeps_them_in_every_format(self, key, fmt):
        """These are deliberately KEPT internally -- user_id walks traces and
        tenant_id confirms blast radius. Over-redacting breaks the investigation."""
        r = R.Redactor()
        line = (json.dumps({key: "keep-me"}) if fmt == "json"
                else f"req {key}=keep-me")
        assert "keep-me" in r.line(line, json_mode=(fmt == "json"))

    @pytest.mark.parametrize("key", [
        "userId", "userID", "UserId", "user-id", "user.id", "X-User-Id", "tenantId", "TenantID",
        "orgId", "organizationId", "accountId", "customerId", "userEmail", "userName", "user_name",
    ])
    def test_every_spelling_of_an_external_key(self, key):
        """Until 2026-12-29 only the snake_case names were known: `userId=` and
        `"tenantId":` stayed in an external report and `verify` called it clean."""
        for line, json_mode in [(f"req {key}=sensitive-1 trace_id=t1", False),
                                (f"req {key}: sensitive-1 trace_id=t1", False),
                                (f"GET /orders?{key}=sensitive-1&trace_id=t1", False),
                                (json.dumps({key: "sensitive-1", "trace_id": "t1"}), False),
                                (json.dumps({key: "sensitive-1", "trace_id": "t1"}), True)]:
            out = R.Redactor(redact_user_id=True).line(line, json_mode)
            assert "sensitive-1" not in out and key in out and "t1" in out, out
            assert R.verify([line], json_mode, redact_user_id=True), f"verify calls {line} clean"
            assert R.verify([out], json_mode, redact_user_id=True) == {}
            assert R.Redactor().line(line, json_mode).replace(" ", "") == line.replace(" ", "")

    @pytest.mark.parametrize("line", [
        "superuser_idle=3", "superuserIdle=3", "user_idle=3", "useridle=3", "userIdle=3",
        "User-Agent: curl", "users=3", "tenantIdle=3", "orgIds_total=3", "emailed=3",
    ])
    def test_names_that_only_contain_an_external_key_survive(self, line):
        assert R.Redactor(redact_user_id=True).line(line, json_mode=False) == line
        key, value = re.split(r"=|: ", line)
        obj = {key: value}
        assert red_json(json.dumps(obj), redact_user_id=True) == obj

    @pytest.mark.parametrize("line", ["tenant_id: user_id: bob", "tenantId: X-User-Id: bob"])
    def test_an_empty_value_does_not_hide_the_next_key(self, line):
        assert "bob" not in R.Redactor(redact_user_id=True).line(line, json_mode=False)

    def test_text_external_rule_is_counter_idempotent(self):
        r = R.Redactor(redact_user_id=True)
        once = r.line("req user_id=u-1 tenant_id=acme", json_mode=False)
        assert R.verify([once], redact_user_id=True) == {}

    def test_round_trip_external(self, tmp_path):
        """scan with external flags, then verify with the same flags, is clean."""
        red = self._run(["scan", "--json", "--mask-ip", "--redact-user-id"],
                        self.EXTERNAL + "\n")
        assert red.returncode == 0, red.stderr
        chk = self._run(["verify", "--json", "--mask-ip", "--redact-user-id"], red.stdout)
        assert chk.returncode == 0, f"external output failed its own verifier: {chk.stderr}"




# ──────────────────────────────────────────────────────────────────────
class TestQuotedValues:
    """The value pattern originally EXCLUDED quote characters, so it stopped at
    the opening `"` and every quoted secret survived `verify` as clean. Quoting is
    the normal way to write a value containing a space, so this was not an edge
    case -- it was a bypass for the whole key=value rule family."""

    SECRETS = [
        ("password", "hunter 2"), ("token", "abc def"), ("api_key", "k 1"),
        ("client_secret", "s 2"), ("sessionid", "9f8e 7d6c"),
    ]
    EXTERNAL = [("user_id", "u-17"), ("tenant_id", "acme corp"),
                ("org_id", "org-9"), ("customer_id", "cust 42")]

    @pytest.mark.parametrize("quote", ['"', "'", ""])
    @pytest.mark.parametrize("key,val", SECRETS)
    def test_quoted_secret_is_redacted(self, key, val, quote):
        v = val if quote else val.replace(" ", "")
        line = f'op {key}={quote}{v}{quote} status=fail'
        out = red(line)
        assert v not in out, f"quoted secret survived: {out}"
        assert "status=fail" in out, "rule consumed past the value"

    @pytest.mark.parametrize("quote", ['"', "'", ""])
    @pytest.mark.parametrize("key,val", EXTERNAL)
    def test_quoted_external_id_is_redacted(self, key, val, quote):
        v = val if quote else val.replace(" ", "")
        line = f'req {key}={quote}{v}{quote} trace_id=t1'
        out = red(line, redact_user_id=True)
        assert v not in out, f"quoted external id survived: {out}"
        assert "trace_id=t1" in out, "correlation id must survive"

    @pytest.mark.parametrize("key,val", SECRETS + EXTERNAL)
    def test_quoted_value_fails_verify(self, key, val):
        line = f'op {key}="{val}"'
        assert R.verify([line], redact_user_id=True), \
            f'verify reported clean on {line!r}'

    def test_json_colon_form_in_text_fallback(self):
        """A JSON line that fails to parse falls back to text handling, where the
        key carries quotes: `"password":"x"`."""
        r = R.Redactor(redact_user_id=True)
        out = r.line('\tat Foo.java:9 {"password":"hunter2","user_id":"u-1"}',
                     json_mode=True)
        assert "hunter2" not in out and "u-1" not in out, out

    @pytest.mark.parametrize("line", [
        '{"password":"hunter2"}',
        "{'token':'abc'}",
        '{"user_id":"u-1"}',
    ])
    def test_no_dangling_quote_left_behind(self, line):
        """Only the value is replaced. A rule that also rewrites the key once printed
        `"password=***REDACTED***` -- unbalanced quotes that read as corruption in
        a report. The secret is gone either way; this is about legibility."""
        out = red(line, redact_user_id=True)
        assert out.count('"') % 2 == 0 and out.count("'") % 2 == 0, \
            f"unbalanced quotes in redacted output: {out!r}"

    def test_quoted_authorization_header(self):
        out = red('hdrs Authorization="Bearer abc.def" ua=curl')
        assert "abc.def" not in out
        assert "ua=curl" in out

    @pytest.mark.parametrize("key,val", SECRETS + EXTERNAL)
    def test_quoted_form_is_counter_idempotent(self, key, val):
        once = red(f'op {key}="{val}"', redact_user_id=True)
        assert R.verify([once], redact_user_id=True) == {}, \
            f"re-fired on its own output: {once!r}"

    def test_unrelated_quoted_values_survive(self):
        line = 'msg="request completed" path="/v1/checkout" level="INFO"'
        assert red(line, redact_user_id=True) == line, "over-redacted ordinary fields"

    def test_key_suffix_is_not_matched(self):
        """`mypassword=` and `not_user_id=` must not trip the word-boundary."""
        for line in ["mypassword=x", "xtoken=y"]:
            assert line in red(f"a {line} b"), f"matched a key suffix in {line}"


# ──────────────────────────────────────────────────────────────────────
class TestIban:
    """SKILL.md Gate 2 lists 'Credit card / IBAN'. A documented category with no
    implementation is a promise the tool does not keep."""

    VALID = [
        "GB82WEST12345698765432",              # UK, the ISO 13616 example
        "DE89370400440532013000",              # Germany
        "FR1420041010050500013M02606",         # France, contains a letter mid-body
        "GB82 WEST 1234 5698 7654 32",         # space-grouped
    ]

    @pytest.mark.parametrize("iban", VALID)
    def test_valid_iban_is_redacted(self, iban):
        out = red(f"payout iban={iban} amount=90")
        assert iban not in out, f"IBAN survived: {out}"
        assert "REDACTED-IBAN" in out

    @pytest.mark.parametrize("iban", VALID)
    def test_valid_iban_fails_verify(self, iban):
        assert "iban" in R.verify([f"payout iban={iban}"])

    @pytest.mark.parametrize("text", [
        "GB82WEST12345698765433",   # last digit changed -> checksum fails
        "DE89370400440532013001",
    ])
    def test_bad_checksum_is_left_alone(self, text):
        """Shape alone matches build IDs and resource names; MOD-97 is what makes
        the rule usable."""
        assert text in red(f"ref={text}")

    @pytest.mark.parametrize("text", [
        "BUILD2024ABCD1234", "AB12CDEF3456GH78", "US20240101ABCDEF01",
    ])
    def test_identifier_shapes_survive(self, text):
        assert text in red(f"artifact {text} pushed")

    def test_mod97_helper(self):
        assert R._iban_ok("GB82WEST12345698765432")
        assert R._iban_ok("gb82 west 1234 5698 7654 32"), "case/space insensitive"
        assert not R._iban_ok("GB82WEST12345698765433")
        assert not R._iban_ok("GB82"), "too short"

    @pytest.mark.parametrize("iban", [
        "gb82west12345698765432",          # fully lower case
        "Gb82WeSt12345698765432",          # mixed
        "de89370400440532013000",
    ])
    def test_case_insensitive(self, iban):
        """The helper upcases before checking, so an uppercase-only pattern made
        it accept a form it was never offered: a log normalised to lower case
        leaked. The checksum does the filtering, so widening the shape is free."""
        assert R._iban_ok(iban), "fixture must be a valid IBAN"
        out = red(f"payout iban={iban}")
        assert iban not in out, f"lower/mixed-case IBAN survived: {out}"
        assert "iban" in R.verify([f"payout iban={iban}"])

    @pytest.mark.parametrize("text", [
        "build2024abcd1234", "ab12cdef3456gh78", "a1b2c3d4e5f6a7b8",
    ])
    def test_lowercase_identifiers_still_survive(self, text):
        """Guard the widening: IGNORECASE must not start eating commit hashes and
        build tags."""
        assert text in red(f"artifact {text} pushed")

    @pytest.mark.parametrize("line,expected", [
        ("payout iban=BE68539007547034 amount=90", "payout iban=***REDACTED-IBAN*** amount=90"),
        ("ES91 2100 0418 4502 0005 1332 failed", "***REDACTED-IBAN*** failed"),
        ("BE68539007547034 BE68539007547034", "***REDACTED-IBAN*** ***REDACTED-IBAN***"),
    ])
    def test_iban_in_front_of_other_words(self, line, expected):
        """The pattern allows for groups of four and ran on into the next word, so an
        IBAN whose length is a multiple of four failed its checksum and was kept."""
        assert red(line) == expected

    BE, ES = "BE68 5390 0754 7034", "ES91 2100 0418 4502 0005 1332"

    @pytest.mark.parametrize("line,expected", [
        (f"{ES} {BE} done", "***REDACTED-IBAN*** ***REDACTED-IBAN*** done"),
        (f"{BE} {ES} {ES}", "***REDACTED-IBAN*** ***REDACTED-IBAN*** ***REDACTED-IBAN***"),
        (f"node AB12 with {BE} failed", "node AB12 with ***REDACTED-IBAN*** failed"),
        ("AB12 with some more text, AB12 ABCD ABCD ABCD", None),
    ])
    def test_ibans_with_spaces_side_by_side(self, line, expected):
        """The pattern stopped after nine words, in the middle of the second IBAN, and gave
        up when the first word of a match was no IBAN, whatever came behind it."""
        assert red(line) == (expected or line)
        assert R.verify([red(line)]) == {}

    @pytest.mark.parametrize("line", [
        "from BE26 9922 5238 6190 NO03 1772 6417 761 done",
        "from PL34 7317 6867 4072 0531 6624 9567 MT78 JC40 96DW CEJO Z02O KAGA GY2N ELZ done",
        "from ZZ57 7105 6803 2495 5718 QX79 2775 3473 7394 7653 27 done",  # no such countries
        "from ZZ47 DE72 7973 6876 5491 5926 77 done",  # ZZ47 is an ordinary word
    ])
    def test_a_chance_checksum_does_not_uncover_the_next_iban(self, line):
        """An IBAN and the first groups of the next one pass MOD-97 together one time in 97.
        Taken as one IBAN, they left the other groups of the second in clear."""
        assert red(line) == "from ***REDACTED-IBAN*** done"
        assert R.verify([red(line)]) == {}

    def test_ibans_of_unknown_countries_side_by_side(self):
        assert red("from ZZ12 4885 4452 2297 4967 QX62 1614 9131 0889 6152 70 done") == (
            "from ***REDACTED-IBAN*** ***REDACTED-IBAN*** done")

    @pytest.mark.parametrize("tid", ["ef07a7924f7246eec6dbf90af2cd5464", "af6430a18e03c711"])
    def test_hex_id_that_passes_the_checksum_survives(self, tid):
        assert R._iban_ok(tid), "fixture must pass MOD-97 to be meaningful"
        assert red(f"trace_id={tid} end") == f"trace_id={tid} end"
        assert red_json(json.dumps({"trace_id": tid}))["trace_id"] == tid

    def test_iban_is_idempotent(self):
        once = red("iban=GB82WEST12345698765432")
        assert R.verify([once]) == {}

    @pytest.mark.parametrize("key", ["trace_id", "request_id", "span_id",
                                     "correlation_id"])
    def test_iban_in_a_preserved_field_is_still_redacted(self, key):
        """Preserving a correlation FIELD must not preserve a bank account that
        was misfiled into it. IBAN carries MOD-97, so unlike Luhn it is safe to
        run over identifier values."""
        out = red_json(json.dumps({key: "GB82WEST12345698765432", "msg": "x"}))
        assert "GB82WEST" not in out[key], f"IBAN survived in {key}: {out[key]}"

    def test_numeric_id_in_preserved_field_still_survives(self):
        """Guard the over-correction: adding iban to the secrets-only set must not
        drag pan/phone in with it."""
        out = red_json('{"trace_id":"1234567890123452","msg":"x"}')
        assert out["trace_id"] == "1234567890123452"


# ──────────────────────────────────────────────────────────────────────
class TestPhoneMasking:
    """SKILL.md Gate 2 and log-pii-redaction.md both promise the middle digits are
    masked and the last four kept. The script masked everything, so the docs and
    the tool disagreed and nothing failed."""

    @pytest.mark.parametrize("raw,keep", [
        ("+1-555-123-4567", "4567"),
        ("+44 20 7946 0958", "0958"),
        ("555-123-9876", "9876"),
    ])
    def test_last_four_survive(self, raw, keep):
        out = red(f"sms to {raw} failed")
        assert raw not in out, "phone not masked"
        assert keep in out, f"documented last-four not preserved: {out}"

    def test_masking_is_idempotent(self):
        once = red("sms +1-555-123-4567")
        assert R.verify([once]) == {}, f"re-fired on {once!r}"


# ──────────────────────────────────────────────────────────────────────
class TestDocTableMatchesImplementation:
    """Gate 2's table is a promise about output. It said IBAN produced
    ***REDACTED-PAN***, and that phones kept the last four while the script masked
    them entirely. Pin the table to observed behaviour so prose cannot drift."""

    GATE2 = (SCRIPTS.parent / "SKILL.md").read_text(encoding="utf-8")

    # (sample input, replacement string the table promises)
    CASES = [
        ("hdr Bearer eyJhbGciOiJIUzI1NiJ9.x", "Bearer ***REDACTED***"),
        ("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.x", "Authorization: ***REDACTED***"),
        ("key=sk-abcdefghijklmnopqrstuvwxyz012345", "***REDACTED-API-KEY***"),
        ("dsn postgres://user:hunter2@host/db", "postgres://user:***@host/db"),
        ("mail alice@example.com", "a***@example.com"),
        ("sms +1-555-123-4567", "+***-***-4567"),
        ("card=4111111111111111", "***REDACTED-PAN***"),
        ("iban=GB82WEST12345698765432", "***REDACTED-IBAN***"),
        ("kyc 123-45-6789", "***REDACTED-ID***"),
        ("req Cookie: session=abc123", "Cookie: ***REDACTED***"),
        ("cb eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2ln", "***REDACTED-JWT***"),
        ("sms 13812345678", "***-***-5678"),
        ("kyc 11010519491231002X", "***REDACTED-ID***"),
    ]

    @pytest.mark.parametrize("sample,promised", CASES)
    def test_script_emits_the_promised_replacement(self, sample, promised):
        assert promised in red(sample), \
            f"table promises {promised!r} but script produced {red(sample)!r}"

    @pytest.mark.parametrize("sample,promised", CASES)
    def test_gate2_table_lists_the_replacement(self, sample, promised):
        assert promised in self.GATE2, \
            f"script emits {promised!r} but SKILL.md Gate 2 does not list it"

    def test_before_and_after_example_is_real_output(self):
        doc = (SCRIPTS.parent / "references" / "log-pii-redaction.md").read_text(encoding="utf-8")
        before, after = re.findall(r"^(?:Before|After):\n```\n(.+)\n```$", doc, re.MULTILINE)
        assert red(before, mask_ip=True) == after

    def test_bare_number_limit_is_documented_as_it_is(self):
        """`verify` cannot find what the rules leave out, so the reference has to say it."""
        doc = (SCRIPTS.parent / "references" / "log-pii-redaction.md").read_text(encoding="utf-8")
        row, = [l for l in doc.splitlines() if l.startswith("| Phone and card numbers without quotes in JSON |")]
        example = re.search(r"`(\{.+?\})`", row).group(1)
        names = re.findall(r"`(\w+)`", row)
        assert len(names) >= 4, f"names read from the row: {names}"
        for json_mode in (False, True):
            assert R.Redactor().line(example, json_mode) == example
            for name in names:
                line = example.replace('"to"', f'"{name}"')
                assert "13812345678" not in R.Redactor().line(line, json_mode), f"{line} is not masked"
                assert R.verify([line], json_mode), f"verify calls {line} clean"

    def test_correlation_table_names_no_key_that_redaction_removes(self):
        """`session_id` was recommended like the others, although every session looks the
        same in the redacted copy that the report quotes from."""
        doc = (SCRIPTS.parent / "references" / "log-correlation.md").read_text(encoding="utf-8")
        rows = [l for l in doc.splitlines() if l.startswith("| `")]
        masked = set()
        for row in rows:
            for key in re.findall(r"`([\w-]+)`", row.split("|")[1]):
                if red_json(json.dumps({key: "abc123def"}))[key] == R.REDACTED:
                    masked.add(key)
                    assert "before redaction" in row, f"{key} is masked, and the row does not say so"
        assert len(rows) >= 7 and masked == {"session_id"}

    def test_external_name_limit_is_documented_as_it_is(self):
        doc = (SCRIPTS.parent / "references" / "log-pii-redaction.md").read_text(encoding="utf-8")
        row, = [l for l in doc.splitlines() if l.startswith("| User and tenant IDs under a longer name")]
        fit, rest = row.split("compares the whole name:")[1].split("|")[0].split(" fit, ")
        for names, masked in ((fit, True), (rest, False)):
            names = re.findall(r"`([\w-]+)`", names)
            assert len(names) == 3
            for name in names:
                out = red_json(json.dumps({name: "abc123def"}), redact_user_id=True)
                assert (out[name] == R.REDACTED) is masked, name

    def test_iban_is_not_described_as_a_card(self):
        assert not re.search(r"Credit card / IBAN", self.GATE2), \
            "IBAN and PAN have different detectors and different replacements"


# ──────────────────────────────────────────────────────────────────────
class TestDecliningCallbacksDoNotReportResidue:
    """`re.subn` counts MATCHES; the pan and iban callbacks decline when the
    checksum fails. Counting matches made verify fail on any log containing a
    13-19 digit order number -- a false alarm that makes the gate unusable."""

    @pytest.mark.parametrize("line", [
        "order=1234567890123456 status=ok",     # 16 digits, Luhn-invalid
        "ts=1714298071049 level=error",         # epoch ms, Luhn-VALID, key-guarded
        "artifact BUILD2024ABCD1234 pushed",    # IBAN-shaped, checksum-invalid
        "ref=GB82WEST12345698765433",           # IBAN-shaped, checksum-invalid
    ])
    def test_declined_match_is_not_counted(self, line):
        r = R.Redactor()
        assert r.text(line) == line, "nothing should change"
        assert not r.counts, f"declined match was counted: {dict(r.counts)}"
        assert R.verify([line]) == {}, "verify reported residue on a clean line"


# ──────────────────────────────────────────────────────────────────────
class TestSecretKeyNames:
    """A secret is identified by its key name far more often than by its shape.

    Measured 2026-12-05: the JSON walker matched a list of exact names, so
    `x-api-key`, `X-Auth-Token`, `accessToken`, `clientSecret`, `db_password`, `pass`
    and `aws_secret_access_key` all survived `scan --json` with the summary
    "none detected", and `verify --json` called the file clean. Text mode missed the
    `_`-prefixed forms because `\\b` does not fire between `_` and a letter.
    Both modes must use ONE definition of a secret key name."""

    # (key, value) -- the value must disappear, the key must survive.
    SECRET = [
        ("DB_PASSWORD", "hunter2xyz"),
        ("user_password", "hunter2xyz"),
        ("dbPassword", "hunter2xyz"),
        ("pass", "hunter2xyz"),
        ("aws_secret_access_key", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"),
        ("accessToken", "9f8e7d6c5b4a39281706f5e4d3c2b1a0"),
        ("X-Auth-Token", "tok123secretvalue"),
        ("x-api-key", "9f8e7d6c5b4a39281706f5e4d3c2b1a0"),
        ("clientSecret", "cs9f8e7d6c5b4a3928"),
        ("X-Amz-Signature", "abcdef0123456789abcdef0123456789"),
        ("private_key", "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC"),
        # Known to the JSON walker only, until 2026-12-29:
        ("auth", "abc123def"), ("credit_card", "abc123def"), ("ssn", "abc123def"),
        # ... and to the text rules only:
        ("sid", "abc123def"), ("jsessionid", "abc123def"), ("PHPSESSID", "abc123def"),
        ("connect.sid", "abc123def"),
    ]
    # Keys that merely contain a secret-ish word, and must be left alone.
    NOT_SECRET = [
        ("mypassword", "x"), ("max_tokens", "512"), ("tokens", "5"),
        ("token_type", "bearer"), ("bypass", "1"), ("passenger", "bob"),
        ("token_count", "12"), ("author", "bob"), ("basic_auth", "x"),
        ("ORACLE_SID", "ORCL1"), ("MessageSid", "SM1"),
    ]

    @pytest.mark.parametrize("key,value", SECRET)
    @pytest.mark.parametrize("sep", ["=", ": "])
    def test_text_mode(self, key, value, sep):
        out = red(f"req failed {key}{sep}{value} trace_id=4bf92f35")
        assert value not in out, f"{key}{sep}{value} survived: {out!r}"
        assert key in out, f"key name lost: {out!r}"
        assert "trace_id=4bf92f35" in out

    @pytest.mark.parametrize("key,value", SECRET)
    def test_json_mode(self, key, value):
        line = json.dumps({"msg": "req failed", "headers": {key: value}, "trace_id": "t1"})
        out = R.Redactor().line(line, json_mode=True)
        assert value not in out, f"{key} survived --json: {out}"
        obj = json.loads(out)
        assert obj["headers"][key] == R.REDACTED
        assert obj["trace_id"] == "t1"

    @pytest.mark.parametrize("key,value", SECRET)
    def test_quoted_json_key_in_text_fallback(self, key, value):
        """A JSON line that fell back to text handling (mixed stream)."""
        out = red(f'{{"{key}":"{value}","level":"ERROR"}}')
        assert value not in out
        assert f'"{key}=' not in out, f"dangling quote left behind: {out!r}"

    @pytest.mark.parametrize("key,value", SECRET)
    def test_verify_flags_raw_and_passes_redacted(self, key, value):
        raw_text = f"{key}={value}"
        raw_json = json.dumps({key: value})
        assert R.verify([raw_text]), f"verify called {raw_text!r} clean"
        assert R.verify([raw_json], json_mode=True), f"verify --json called {raw_json} clean"
        assert R.verify([red(raw_text)]) == {}
        once = R.Redactor().line(raw_json, json_mode=True)
        assert R.verify([once], json_mode=True) == {}

    @pytest.mark.parametrize("key,value", NOT_SECRET)
    def test_lookalike_keys_survive(self, key, value):
        line = f"{key}={value}"
        assert red(line) == line, f"over-redacted {line!r} -> {red(line)!r}"
        obj = red_json(json.dumps({key: value}))
        assert obj[key] == value, f"over-redacted JSON key {key!r}"

    def test_boolean_and_null_under_secret_key_survive(self):
        """A flag or a null cannot carry a secret; erasing it only hides state."""
        obj = red_json('{"has_secret": true, "password": null, "token": "abc"}')
        assert obj["has_secret"] is True and obj["password"] is None
        assert obj["token"] == R.REDACTED

    def test_secret_key_inside_free_text_value(self):
        out = red('msg="login failed db_password=hunter2xyz for svc"')
        assert "hunter2xyz" not in out

    def test_one_definition_for_both_modes(self):
        """A name that only one mode knows is a leak that the other mode's `verify`
        calls clean. The names are taken from the script itself, so a word added to one
        rule only fails here; the lists above cover what the script spells as a pattern."""
        source = re.sub(r"\[[_.-]+\]\??", "_", SCRIPT_PATH.read_text(encoding="utf-8"))
        names = set(re.findall(r"[A-Za-z]\w+", source))
        assert {"password", "auth", "ssn", "sid", "credit_card", "user_id"} <= names
        names |= {key for key, _ in self.SECRET + self.NOT_SECRET}
        for policy in ({}, {"redact_user_id": True}):
            text = {n for n in names if R.REDACTED in
                    R.Redactor(**policy).line(f"{n}=abc123def", json_mode=False)}
            walked = {n for n in names if R.REDACTED in
                      R.Redactor(**policy).line(json.dumps({n: "abc123def"}), json_mode=True)}
            assert text == walked, (f"{policy}: only text mode redacts {sorted(text - walked)}, "
                                    f"only --json redacts {sorted(walked - text)}")
            assert {key for key, _ in self.SECRET} <= text

    @pytest.mark.parametrize("key", ["auth", "password", "session", "token"])
    @pytest.mark.parametrize("value", ["ok", "true", "null", "failed", "Expired", "***"])
    def test_a_state_is_shown_in_both_modes(self, key, value):
        """`auth=ok` says how the login went, not with which secret."""
        for line, json_mode in [(f"{key}={value} status=200", False),
                                (f'{key}="{value}" status=200', False),
                                (json.dumps({key: value}, separators=(",", ":")), True)]:
            assert R.Redactor().line(line, json_mode) == line
            assert R.verify([line], json_mode) == {}

    @pytest.mark.parametrize("value", ["okta-9f8e7d", "true1234", "failed:hunter2"])
    def test_a_secret_that_starts_like_a_state_is_not_shown(self, value):
        for line, json_mode in [(f"token={value} status=200", False),
                                (json.dumps({"token": value}), True)]:
            assert value not in R.Redactor().line(line, json_mode)
            assert R.verify([line], json_mode)

    @pytest.mark.parametrize("line,secret", [
        ("auth: token expired for svc", None), ("auth: user=bob ok", None),
        ("auth: Basic realm missing", None), ("auth: Basic dXNlcjpwdw==", "dXNlcjpwdw=="),
        ("auth: 9f8e7d6c", "9f8e7d6c"), ('auth: "hunter two"', "hunter two"),
    ])
    def test_auth_in_front_of_prose_is_a_component(self, line, secret):
        out = red(line)
        assert out == line if secret is None else secret not in out


# ──────────────────────────────────────────────────────────────────────
class TestPairsInText:
    """What the text rules do around the value: nothing. Every line here leaked, or
    lost its correlation ID, while `verify` called the result clean."""

    @pytest.mark.parametrize("line", [
        "HTTP_AUTHORIZATION=Basic hunter2== status=401",
        'Authorization: Token token="hunter 2"',
        '{"password"=>"hunter 2", "status"=>401}',
        r'msg="retry with password=\"hunter 2\" now" status=401',
        'password="hunter 2',
        "db__password=hunter2 Auth__ClientSecret=hunter2",
        "credentials={user:bob pw:hunter2} status=401",
        'token= password: "hunter 2"',
        'cookie=|sid="hunter 2"|status=401',
        '{"msg":"Cookie: sid=abc; theme=dark","password":"hunter 2 hunter","status":401,"x":"cut o',
    ])
    def test_every_way_to_write_a_value(self, line):
        out = red(line)
        assert "hunter" not in out, out
        assert ("401" in out) == ("401" in line), f"rule consumed past the value: {out}"
        assert R.verify([line]) and R.verify([out]) == {}

    @pytest.mark.parametrize("line,expected", [
        ("login password= trace_id=4bf92f35 status=401", None),
        ("authorization=abc123 trace_id=4bf92f35", "authorization=***REDACTED*** trace_id=4bf92f35"),
        ("password=abc123|trace_id=4bf92f35", "password=***REDACTED***|trace_id=4bf92f35"),
        ("Cookie: sid=abc; trace_id=4bf92f35", "Cookie: ***REDACTED***; trace_id=4bf92f35"),
        ('session="abc 123 traceId: 4bf92f35', 'session="***REDACTED*** traceId: 4bf92f35'),
    ])
    def test_correlation_id_behind_a_secret_survives(self, line, expected):
        assert red(line) == (expected or line)

    def test_long_token_does_not_hang_the_redactor(self):
        """The key-name pattern once needed 20 seconds for 24 camelCase humps, and
        twice as long for each further one. A base62 token has hundreds."""
        p = subprocess.run([sys.executable, str(SCRIPT_PATH), "scan"], text=True,
                           input="blob " + "aB3" * 2000 + " end\n", capture_output=True, timeout=60)
        assert p.returncode == 0 and p.stdout.endswith(" end\n")


    @pytest.mark.parametrize("unit", ["_-", "a.", "eyJhbGciOi-", "auth:", "aB3", "AB12 ",
                                      "-----BEGIN PRIVATE KEY-----"])
    def test_time_grows_no_faster_than_the_line(self, unit):
        """20 KB of `_-` took more than a second and 40 KB four, because every `_-` was a
        new place for the e-mail rule to start, and each start read to the end. The ratio
        is the same on a slow machine: 8 for a line eight times as long, 64 for that rule."""
        def seconds(size: int) -> float:
            line, best = (unit * size)[:size], float("inf")
            for _ in range(3):
                start = time.process_time()
                red(line, mask_ip=True, redact_user_id=True)
                best = min(best, time.process_time() - start)
            return best
        assert seconds(24000) < 24 * seconds(3000)

    @pytest.mark.parametrize("line,expected", [
        ("a@x.com-bob@y.com", "a***@x.com-b***@y.com"),
        ("bob@y.com,eve@z.com", "b***@y.com,e***@z.com"),
        ("--alice@x.com %bob@y.com", "--a***@x.com %b***@y.com"),
        ("a@b.com_c@d.com", "a@b***@d.com"),
        ("eyJhbGciOi-eyJhbGciOi.eyJzdWIi.c2ln", "***REDACTED-JWT***"),
        ("eyJhbGciOi.x eyJhbGciOi.eyJzdWIi.", "eyJhbGciOi.x ***REDACTED-JWT***"),
        ("1.1.1@1.1.1 a@b @x.com", None),
    ])
    def test_what_the_faster_patterns_still_find(self, line, expected):
        assert red(line) == (expected or line)

    def test_a_long_word_behind_auth_is_a_credential(self):
        word = "abcdefghij" * 12
        assert word not in red(f"auth: {word}")
        assert red("auth: abcdefghij failed") == "auth: abcdefghij failed"


# ──────────────────────────────────────────────────────────────────────
class TestChineseTextAroundValues:
    """Chinese has no spaces between words, and for Python a Chinese character is a word
    character, so the value rules saw no boundary there. Until 2026-12-29 each of these
    values stayed, and `verify` called the line clean."""

    LINES = [
        ("用户alice@example.com登录失败", "用户a***@example.com登录失败"),
        ("手机号13812345678发送失败", "手机号***-***-5678发送失败"),
        ("电话+1-555-123-4567无效", "电话+***-***-4567无效"),
        ("电话555-123-4567无效", "电话***-***-4567无效"),
        ("身份证11010519491231002X不匹配", "身份证***REDACTED-ID***不匹配"),
        ("社保123-45-6789不匹配", "社保***REDACTED-ID***不匹配"),
        ("卡号4111111111111111被拒", "卡号***REDACTED-PAN***被拒"),
        ("卡号4111 1111 1111 1111被拒", "卡号***REDACTED-PAN***被拒"),
        ("账号GB82WEST12345698765432失败", "账号***REDACTED-IBAN***失败"),
        ("令牌Bearer abcdef123456过期", "令牌Bearer ***REDACTED***过期"),
        ("密钥AKIAIOSFODNN7EXAMPLE失效", "密钥***REDACTED-API-KEY***失效"),
        ("回调eyJhbGciOi.eyJzdWIi.c2ln失败", "回调***REDACTED-JWT***失败"),
        ("来自203.0.113.42的请求", "来自<masked-ip>的请求"),
    ]

    @pytest.mark.parametrize("line,expected", LINES)
    def test_value_next_to_chinese_text(self, line, expected):
        assert red(line, mask_ip=True) == expected
        assert R.verify([line], mask_ip=True) and R.verify([expected], mask_ip=True) == {}
        assert red_json(json.dumps({"msg": line}), mask_ip=True) == {"msg": expected}
        assert list(red_json(json.dumps({line: 1}), mask_ip=True)) == [expected]

    @pytest.mark.parametrize("line", [
        "编号213812345678完成", "版本v1.3812345678上线", "提交a1b2c3d4e5f6a7b8完成",
        "订单1234567890123456完成", "时间2026-04-28T08:14:31.047Z开始", "构建BUILD2024ABCD1234完成",
    ])
    def test_lookalikes_next_to_chinese_text_survive(self, line):
        assert red(line, mask_ip=True) == line

    def test_numbers_masked_by_mistake_are_documented(self):
        """A byte count and a four-part version have the shape of a phone number and of an
        address. Beside a space they were masked before, too."""
        doc = (SCRIPTS.parent / "references" / "log-pii-redaction.md").read_text(encoding="utf-8")
        examples = dict(re.findall(r"`([^`]+)`\s+becomes\s+`([^`]+)`", doc))
        assert set(examples) == {"大小17179869184字节", "版本1.2.3.4发布"}
        for line, expected in examples.items():
            assert red(line, mask_ip=True) == expected

    def test_text_behind_a_masked_value_is_masked_with_it(self):
        """As one value under `user=`, the name behind the number was masked before, too."""
        assert red("user=11010519491231002X张三 ok", redact_user_id=True) == "user=***REDACTED*** ok"

    def test_a_name_behind_chinese_text_does_not_vouch_for_the_number(self):
        assert "13812345678" not in red("手机id=13812345678")


# ──────────────────────────────────────────────────────────────────────
class TestPrivateKeyCutOff:
    """A log line that was cut inside a key has a BEGIN and no END. The marker was
    replaced, and the key behind it on the same line stayed."""

    BEGIN, END = "-----BEGIN PRIVATE KEY-----", "-----END PRIVATE KEY-----"

    @pytest.mark.parametrize("line", [
        "load failed {b} MIIEowsecret",
        '{{"msg":"load failed","key":"{b}\\nMIIEowsecret',
        "load failed {b} MIIE {e} {b} MIIEowsecret",
        "load failed password=MIIEowsecret {b}",
    ])
    def test_nothing_behind_the_marker_stays(self, line):
        line = line.format(b=self.BEGIN, e=self.END)
        out = R.Redactor().line(line, json_mode=False)
        assert "MIIE" not in out and "load failed" in out, out
        assert R.verify([line]) and R.verify([out]) == {}

    def test_two_keys_without_a_newline_between_them(self):
        lines = [self.BEGIN, "MIIEfirst", self.END + self.BEGIN, "MIIEsecond", self.END, "next"]
        r = R.Redactor()
        out = [r.line(l, json_mode=False) for l in lines]
        assert out == ["***REDACTED-PRIVATE-KEY***", "", "", "", "", "next"]


# ──────────────────────────────────────────────────────────────────────
class TestJsonWithoutTheFlag:
    """`--json` is easily forgotten, and does not help when `kubectl logs --timestamps`
    puts a prefix before the object. The text rules turned `"authorization":"Bearer …"`
    into `"Authorization: ***REDACTED***`, which `jq` refuses to read."""

    LINES = [
        '{"authorization":"Bearer abcdef123456","trace_id":"t1"}',
        '{"headers":{"Authorization":"Basic aHVudGVyMg==","cookie":"sid=abc; theme=dark"},"n":401}',
        '{"password":"a \\"quoted\\" one","token":12345678,"api_key":["k1","k2"],"auth":"ok"}',
        '{"session":{"id":"abc"},"msg":"login password=hunter2, Cookie: a=b"}',
        '{"attempts":{"alice@example.com":3,"amy@example.com":4},"mobile":13812345678}',
    ]

    @pytest.mark.parametrize("prefix", ["", "2026-04-28T08:14:31.047Z "])
    @pytest.mark.parametrize("line", LINES)
    def test_same_result_as_with_the_flag(self, line, prefix):
        with_flag = json.loads(R.Redactor().line(line, json_mode=True))
        assert with_flag != json.loads(line), "fixture must hold something to redact"
        for json_mode in (False, True):
            out = R.Redactor().line(prefix + line, json_mode)
            assert out.startswith(prefix + "{")
            assert json.loads(out[len(prefix):]) == with_flag
            assert R.verify([prefix + line], json_mode) and R.verify([out], json_mode) == {}

    def test_the_rest_of_the_line_stays_as_it_was(self):
        """A filter such as `grep '"level": "ERROR"'` must match before and after."""
        clean = '{"level": "ERROR", "ratio": 1.50}'
        assert R.Redactor().line(clean, json_mode=False) == clean
        assert (R.Redactor().line('{"level": "ERROR", "token": "abc"}', json_mode=False)
                == '{"level": "ERROR", "token": "***REDACTED***"}')

    def test_no_two_keys_become_one(self):
        out = red_json('{"alice@example.com":3,"amy@example.com":4}')
        assert sorted(out.values()) == [3, 4], f"a masked key overwrote another: {out}"

    @pytest.mark.parametrize("line", ['{"bytes":17179869184}', '{"by_time":{"1714298071049":5}}'])
    def test_sizes_and_timestamps_are_not_phone_or_card_numbers(self, line):
        for json_mode in (False, True):
            assert R.Redactor().line(line, json_mode) == line

    @pytest.mark.parametrize("line", [
        '{"a":' * 3000 + '{"token":"hunter2"}' + "}" * 3000,   # deeper than Python recurses
        '{"msg":"\\ud83d","token":"hunter2"}',                 # half an emoji: not writable
    ], ids=["deep", "surrogate"])
    def test_an_odd_object_does_not_stop_the_run(self, line):
        p = subprocess.run([sys.executable, str(SCRIPT_PATH), "scan", "--json"], text=True,
                           input=line + "\nlast line\n", capture_output=True, timeout=60)
        assert p.returncode == 0, p.stderr[-300:]
        assert "hunter2" not in p.stdout and p.stdout.endswith("last line\n")


# ──────────────────────────────────────────────────────────────────────
class TestTokenAndIdShapes:
    """Value-shaped secrets and identifiers that survived the 2026-12-05 probe."""

    # Assembled at run time. A contiguous Stripe-shaped literal in the source is fake,
    # but GitHub push protection rejects the push anyway (GH013, "Stripe API Key").
    STRIPE_SK = "sk_" + "live_" + "51H8abcdefghijklmnopqrstuvwx"
    STRIPE_RK = "rk_" + "live_" + "51H8abcdefghijklmnopqrstuvwx"

    @pytest.mark.parametrize("secret", [
        STRIPE_SK,                                # Stripe secret key
        STRIPE_RK,                                # Stripe restricted key
        "ghs_16C7e42F292c6912E7710c838347Ae178B4a",  # GitHub App installation token
        "ghu_16C7e42F292c6912E7710c838347Ae178B4a",  # GitHub user-to-server token
        "ghr_16C7e42F292c6912E7710c838347Ae178B4a",  # GitHub refresh token
    ])
    def test_more_api_key_prefixes(self, secret):
        out = red(f"stripe call failed with {secret} status=401")
        assert secret not in out
        assert "***REDACTED-API-KEY***" in out

    JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.dBjftJeZ4CVPmB92K27uhbUJU1p1r_wW1gFWFOEjXk"

    def test_bare_jwt(self):
        out = red(f"callback jwt={self.JWT} ok")
        assert "eyJzdWIiOiIxMjM0In0" not in out
        assert "***REDACTED-JWT***" in out

    def test_unsigned_jwt(self):
        out = red("token eyJhbGciOiJub25lIn0.eyJzdWIiOiIxMjM0In0. accepted")
        assert "eyJzdWIiOiIxMjM0In0" not in out

    def test_jwt_parked_in_a_correlation_field_is_still_redacted(self):
        obj = red_json(json.dumps({"trace_id": self.JWT}))
        assert obj["trace_id"] != self.JWT

    def test_bearer_jwt_still_uses_the_bearer_form(self):
        assert "Bearer ***REDACTED***" in red(f"Bearer {self.JWT}")

    @pytest.mark.parametrize("line,number", [
        ("sms sent to 13812345678 ok", "13812345678"),
        ("phone=15900001234", "15900001234"),
        ('{"mobile":"18612345678"}', "18612345678"),
    ])
    def test_cn_mobile_masked_last_four_kept(self, line, number):
        out = red(line)
        assert "***-***-" + number[-4:] in out, out
        assert number[:7] not in out, f"leading digits survived: {out!r}"

    @pytest.mark.parametrize("line", [
        "order_id=13812345678 shipped",      # numeric key: an identifier, not a phone
        "seq=13812345678",
        "build 213812345678 done",           # 12 digits
        "v1.3812345678",                     # not delimited
    ])
    def test_cn_mobile_lookalikes_survive(self, line):
        assert red(line) == line

    @pytest.mark.parametrize("cid", ["11010519491231002X", "310115200002294567",
                                     "44030419900307123x"])  # lower-case x is legal input
    def test_cn_resident_id_with_valid_checksum(self, cid):
        out = red(f"kyc id_card={cid} verified")
        assert cid not in out
        assert "***REDACTED-ID***" in out

    @pytest.mark.parametrize("cid", [
        "310115200002294568",   # checksum wrong
        "123456789012345677",   # checksum right, birth date 5678-90-12 impossible
        "310115200013294561",   # month 13
    ])
    def test_cn_id_lookalikes_survive(self, cid):
        line = f"ref={cid}"
        assert red(line) == line

    @pytest.mark.parametrize("line", [
        "sms sent to 13812345678 ok", "kyc 11010519491231002X",
        "callback jwt=" + JWT, "key " + STRIPE_SK,
    ])
    def test_new_shapes_are_counter_idempotent(self, line):
        once = red(line)
        assert once != line
        assert R.verify([once]) == {}, f"{once!r} still flagged"

    @pytest.mark.parametrize("url,want", [
        ("redis://:s3cretpass@cache.internal:6379/0", "redis://:***@cache.internal:6379/0"),
        ("amqp://:guestpw@mq:5672", "amqp://:***@mq:5672"),
    ])
    def test_url_password_with_empty_user(self, url, want):
        """Redis and AMQP URLs commonly carry a password with no user name. The
        old rule required a user, so only the e-mail rule touched it -- by accident,
        leaking the first character."""
        out = red(f"connect {url} failed")
        assert want in out, out
        assert R.verify([out]) == {}

    @pytest.mark.parametrize("key,value", [
        ("order_id", "13812345678"),        # CN-mobile shape
        ("seq", "4111111111111111"),        # Luhn-valid card shape
    ])
    def test_numeric_key_guard_holds_in_json_mode(self, key, value):
        """Text mode lets the key veto the card / phone rules through the captured
        `key=` prefix. The JSON walker hands the rules only the value, so without
        passing the key along, the same ID was masked in JSON and kept in text."""
        assert red(f"{key}={value}") == f"{key}={value}"
        assert red_json(json.dumps({key: value}))[key] == value

    def test_numeric_key_does_not_shield_a_phone_field(self):
        assert red_json('{"mobile":"13812345678"}')["mobile"] == "***-***-5678"
