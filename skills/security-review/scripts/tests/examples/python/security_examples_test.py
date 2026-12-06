"""Executes every code block in `references/lang-python.md` that is bound to
`security_examples.py`.

Why this file exists: an evaluation of `lang-python.md` found that every factual error in it sat
in a block or a sentence that nothing executed — a password-hashing "GOOD" example that was an
IndentationError (`if argon2.verify(...):` followed only by a comment), and an Expat check that
printed `patched` for builds the same file says carry live CVEs. The blocks are now bound
(`<!-- bind: examples/python/security_examples.py#NAME -->`), so the reference quotes this
source verbatim, and this file proves what each block claims:

  * every region compiles — the IndentationError class can no longer ship;
  * a BAD half is really exploitable (SQL injection returns other rows and the schema, pickle
    runs attacker-chosen code, an unsalted SHA-256 falls to a lookup table, a CERT_NONE
    context completes a handshake with an impostor certificate);
  * a GOOD half blocks the attack AND still serves legitimate input.

Third-party halves (jinja2, itsdangerous, passlib) execute where the package is importable.
Elsewhere the region is still compiled, its stdlib statements before the import still run, and
the test reports a skip naming the package — never a silent pass. `test_examples_executable.py`
runs this file and surfaces those skips.

Two library objects are always stand-ins, by design: the SQL block's `app.get` decorator and
`db.fetch_all`. The block's claim is about how the handler builds its query; `db` is a sqlite3
adapter that binds `values` as `:name` parameters, which is what `databases` does with a string
query (it wraps it in `sqlalchemy.text(...).bindparams(**values)`). The handler bodies run
unmodified.

Run directly:  python3 security_examples_test.py
"""

import ast
import asyncio
import contextlib
import hashlib
import importlib.util
import io
import os
import pickle
import re
import shutil
import sqlite3
import ssl
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pyexpat
from xml.parsers import expat

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "security_examples.py"
# examples/python -> examples -> tests -> scripts -> skill root
REFERENCE = HERE.parents[3] / "references" / "lang-python.md"

# Same region syntax as test_examples_executable.py's _REGION.
_REGION = re.compile(
    r"^[ \t]*#\s*bind-begin:\s*(?P<name>[\w-]+)\s*\n(?P<body>.*?)"
    r"^[ \t]*#\s*bind-end:\s*(?P=name)\s*$",
    re.M | re.S,
)
REGIONS = {m.group("name"): m.group("body") for m in _REGION.finditer(SOURCE.read_text("utf-8"))}


def _bound_names(stmt):
    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [stmt.name]
    if isinstance(stmt, ast.Assign):
        return [t.id for t in stmt.targets if isinstance(t, ast.Name)]
    return []


def _missing_module(stmt):
    """The top-level package an import statement needs, if it is not installed."""
    if isinstance(stmt, ast.Import):
        names = [alias.name for alias in stmt.names]
    elif isinstance(stmt, ast.ImportFrom) and stmt.level == 0:
        names = [stmt.module]
    else:
        return None
    for name in names:
        top = name.split(".")[0]
        if importlib.util.find_spec(top) is None:
            return top
    return None


def run_region(name, namespace):
    """Execute region NAME one top-level statement at a time in NAMESPACE.

    Returns (bound, missing): `bound` maps each name the region binds to every value it was
    bound to, in order — so a BAD and a GOOD definition of the same function are both
    reachable. Execution stops BEFORE an import of a package that is not installed, and
    `missing` names it; it is None when the whole region ran."""
    filename = f"security_examples.py#{name}"
    tree = ast.parse(REGIONS[name], filename=filename)
    bound = {}
    for stmt in tree.body:
        missing = _missing_module(stmt)
        if missing:
            return bound, missing
        exec(compile(ast.Module(body=[stmt], type_ignores=[]), filename, "exec"), namespace)
        for target in _bound_names(stmt):
            bound.setdefault(target, []).append(namespace[target])
    return bound, None


class EveryRegion(unittest.TestCase):
    def test_every_region_compiles(self):
        self.assertTrue(REGIONS, "anti-vacuity: no bind regions found in security_examples.py")
        for name, body in REGIONS.items():
            with self.subTest(region=name):
                compile(body, f"security_examples.py#{name}", "exec")

    def test_the_compile_check_catches_the_retired_password_snippet(self):
        """Anti-vacuity: the GOOD block this replaced, verbatim, fails the check above."""
        retired = (
            "from passlib.hash import argon2\n"
            "password_hash = argon2.hash(password)\n"
            "if argon2.verify(provided_password, stored_hash):\n"
            "    # authenticated\n"
        )
        with self.assertRaises(IndentationError):
            compile(retired, "retired", "exec")

    def test_every_region_is_executed_by_a_test_class(self):
        """Coverage declared as data: each class below names the region it executes."""
        exercised = {cls.REGION for cls in globals().values()
                     if isinstance(cls, type) and issubclass(cls, unittest.TestCase)
                     and hasattr(cls, "REGION")}
        self.assertEqual(set(REGIONS), exercised)


class SqlInjection(unittest.TestCase):
    REGION = "sql-injection"

    def setUp(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.execute("CREATE TABLE users (name TEXT, email TEXT)")
        conn.executemany("INSERT INTO users VALUES (?, ?)",
                         [("alice", "alice@example.com"), ("bob", "bob@example.com"),
                          ("o'brien", "ob@example.com")])

        class SqliteDatabase:
            """Stand-in for `databases.Database`: a string query, `values` bound by name."""

            async def fetch_all(self, query, values=None):
                return conn.execute(query, values or {}).fetchall()

        class App:
            def get(self, path):
                return lambda handler: handler  # only the handler bodies are under test

        bound, missing = run_region(self.REGION, {"app": App(), "db": SqliteDatabase()})
        self.assertIsNone(missing)
        self.bad, self.good = bound["get_users"]

    def test_bad_handler_returns_rows_the_caller_did_not_ask_for(self):
        self.assertEqual([("alice", "alice@example.com")], asyncio.run(self.bad("alice")))
        everyone = asyncio.run(self.bad("x' OR '1'='1"))
        self.assertEqual(3, len(everyone), everyone)
        schema = asyncio.run(self.bad("x' UNION SELECT name, sql FROM sqlite_master --"))
        self.assertIn("CREATE TABLE users", " ".join(str(c) for row in schema for c in row))

    def test_bad_handler_also_breaks_on_legitimate_input(self):
        with self.assertRaises(sqlite3.OperationalError):
            asyncio.run(self.bad("o'brien"))

    def test_good_handler_binds_the_value_and_still_works(self):
        self.assertEqual([], asyncio.run(self.good("x' OR '1'='1")))
        self.assertEqual([], asyncio.run(
            self.good("x' UNION SELECT name, sql FROM sqlite_master --")))
        self.assertEqual([("alice", "alice@example.com")], asyncio.run(self.good("alice")))
        self.assertEqual([("o'brien", "ob@example.com")], asyncio.run(self.good("o'brien")))


class _RunsAttackerCode:
    """A pickle whose loading calls eval(): what an attacker sends instead of a session."""

    def __reduce__(self):
        return (eval, ("__import__('os').getpid()",))


class Deserialization(unittest.TestCase):
    REGION = "deserialization"

    def test_bad_pickle_loads_runs_attacker_chosen_code(self):
        bound, _ = run_region(self.REGION, {"SECRET_KEY": "test-only-key"})
        bad = bound["load_session"][0]
        self.assertEqual(os.getpid(), bad(pickle.dumps(_RunsAttackerCode())),
                         "the payload's expression was evaluated during pickle.loads")

    def test_good_signed_serializer_rejects_forgeries_and_round_trips(self):
        ns = {"SECRET_KEY": "test-only-key"}
        bound, missing = run_region(self.REGION, ns)
        if missing:
            self.skipTest(f"deserialization GOOD half: {missing} not installed "
                          "(compiled only; the pickle BAD half did run)")
        from itsdangerous import BadSignature, URLSafeTimedSerializer

        good = bound["load_session"][1]
        self.assertEqual({"uid": 7}, good(ns["serializer"].dumps({"uid": 7})))
        forged = URLSafeTimedSerializer("attacker-key").dumps({"uid": 0, "admin": True})
        with self.assertRaises(BadSignature):
            good(forged)
        with self.assertRaises(BadSignature):
            good(pickle.dumps(_RunsAttackerCode()))


SSTI_PROBE = "{{ ''.__class__.__mro__[1].__subclasses__()|length }}"


class SstiTemplateSource(unittest.TestCase):
    REGION = "ssti-template-source"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        os.mkdir(os.path.join(tmp.name, "templates"))
        with open(os.path.join(tmp.name, "templates", "invoice.html"), "w") as fh:
            fh.write("Invoice for {{ name }}")
        old = os.getcwd()
        # FileSystemLoader("templates") resolves against the working directory at load time.
        os.chdir(tmp.name)
        self.addCleanup(os.chdir, old)
        self.bound, self.missing = run_region(self.REGION, {})
        if self.missing:
            self.skipTest(f"SSTI template-source block: {self.missing} not installed "
                          "(compiled only)")

    def test_bad_compiles_user_input_and_walks_to_every_class(self):
        bad = self.bound["render"][0]
        self.assertEqual("49", bad("{{ 7*7 }}"))
        self.assertGreater(int(bad(SSTI_PROBE)), 0,
                           "the template reached object.__subclasses__()")

    def test_good_treats_user_input_as_data_and_still_renders(self):
        good = self.bound["render"][1]
        out = good("invoice.html", name=SSTI_PROBE)
        self.assertIn("__subclasses__", out, "the probe must come back as text")
        self.assertNotRegex(out, r"Invoice for \d+$", "the probe must not have been evaluated")
        self.assertEqual("Invoice for &lt;b&gt;", good("invoice.html", name="<b>"))
        with self.assertRaises(ValueError):
            good("../invoice.html")


class SstiSandbox(unittest.TestCase):
    REGION = "ssti-sandbox"

    def test_sandbox_blocks_the_probe_and_renders_ordinary_templates(self):
        bound, missing = run_region(self.REGION, {})
        if missing:
            self.skipTest(f"SSTI sandbox block: {missing} not installed (compiled only)")
        from jinja2.exceptions import SecurityError

        env = bound["env"][0]
        with self.assertRaises(SecurityError):
            env.from_string(SSTI_PROBE).render()
        self.assertEqual("hi &lt;b&gt;", env.from_string("hi {{ n }}").render(n="<b>"))


def _handshake(client_ctx, server_hostname, certfile, keyfile):
    """Complete a TLS handshake entirely in memory (no socket, so no listening port)."""
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(certfile, keyfile)
    c_in, c_out, s_in, s_out = (ssl.MemoryBIO() for _ in range(4))
    client = client_ctx.wrap_bio(c_in, c_out, server_hostname=server_hostname)
    server = server_ctx.wrap_bio(s_in, s_out, server_side=True)
    done = set()
    for _ in range(50):
        for side in (client, server):
            try:
                side.do_handshake()
                done.add(id(side))
            except ssl.SSLWantReadError:
                pass
        if c_out.pending:
            s_in.write(c_out.read())
        if s_out.pending:
            c_in.write(s_out.read())
        if len(done) == 2:
            return client.version()
    raise AssertionError("TLS handshake made no progress")


class TlsContext(unittest.TestCase):
    REGION = "tls-context"

    def setUp(self):
        bound, missing = run_region(self.REGION, {})
        self.assertIsNone(missing)
        self.bad, self.good = bound["ctx"]

    def test_settings_are_what_the_comments_say(self):
        self.assertEqual(ssl.CERT_NONE, self.bad.verify_mode)
        self.assertFalse(self.bad.check_hostname)
        self.assertEqual(ssl.CERT_REQUIRED, self.good.verify_mode)
        self.assertTrue(self.good.check_hostname)
        self.assertEqual(ssl.TLSVersion.TLSv1_2, self.good.minimum_version)

    def test_bad_accepts_an_impostor_and_good_refuses_it(self):
        openssl = shutil.which("openssl")
        if openssl is None:
            self.skipTest("TLS handshake: no openssl CLI to mint a test certificate "
                          "(context settings were still asserted)")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # .txt, not .pem/.key: some sandboxes deny reads of key-shaped filenames.
        cert, key = os.path.join(tmp.name, "cert.txt"), os.path.join(tmp.name, "key.txt")
        proc = subprocess.run(
            [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key,
             "-out", cert, "-subj", "/CN=localhost", "-days", "1",
             "-addext", "subjectAltName=DNS:localhost"],
            capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            self.skipTest(f"TLS handshake: openssl could not mint a test certificate: "
                          f"{proc.stderr.strip()[:120]}")
        # A self-signed certificate for "localhost" presented to a client that wants
        # "bank.example": the man-in-the-middle shape.
        self.assertIn(_handshake(self.bad, "bank.example", cert, key), {"TLSv1.2", "TLSv1.3"})
        with self.assertRaises(ssl.SSLCertVerificationError):
            _handshake(self.good, "bank.example", cert, key)
        # Still works: trust the certificate, connect to the name it was issued for.
        self.good.load_verify_locations(cafile=cert)
        self.assertIn(_handshake(self.good, "localhost", cert, key), {"TLSv1.2", "TLSv1.3"})
        with self.assertRaises(ssl.SSLCertVerificationError):
            _handshake(self.good, "bank.example", cert, key)  # trusted, wrong name


class PasswordHashing(unittest.TestCase):
    REGION = "password-hashing"

    def test_bad_unsalted_sha256_falls_to_a_lookup_table(self):
        first, _ = run_region(self.REGION, {"password": "letmein"})
        second, _ = run_region(self.REGION, {"password": "letmein"})
        bad_hash = first["password_hash"][0]
        self.assertEqual(bad_hash, second["password_hash"][0],
                         "no salt: equal passwords give equal hashes across accounts")
        table = {hashlib.sha256(p.encode()).hexdigest(): p
                 for p in ("123456", "password", "letmein", "qwerty")}
        self.assertEqual("letmein", table.get(bad_hash))

    def test_good_argon2_is_salted_and_verifies(self):
        if importlib.util.find_spec("passlib") is None:
            self.skipTest("password-hashing GOOD half: passlib not installed "
                          "(compiled only; the SHA-256 BAD half did run)")
        from passlib.exc import MissingBackendError
        from passlib.hash import argon2

        try:
            stored = argon2.hash("correct horse")
        except MissingBackendError as exc:
            self.skipTest(f"password-hashing GOOD half: passlib has no argon2 backend: {exc}")
        ns = {"password": "correct horse", "provided_password": "correct horse",
              "stored_hash": stored}
        bound, missing = run_region(self.REGION, ns)
        self.assertIsNone(missing)
        self.assertTrue(bound["authenticated"][0])
        good_hash = bound["password_hash"][1]
        self.assertTrue(good_hash.startswith("$argon2"), good_hash)
        self.assertNotEqual(stored, good_hash, "salted: equal passwords, different hashes")
        ns["provided_password"] = "wrong"
        bound, _ = run_region(self.REGION, ns)
        self.assertFalse(bound["authenticated"][0])


# The fix releases lang-python.md names as gates. Hand-written, not read from the check.
DOCUMENTED_GATES = {(2, 4, 0), (2, 6, 0), (2, 6, 2), (2, 7, 2), (2, 8, 0), (2, 8, 1), (2, 8, 2)}


class ExpatFixesCheck(unittest.TestCase):
    REGION = "expat-fixes-check"

    def _run(self, version=None):
        out = io.StringIO()
        ns = {}
        patches = contextlib.ExitStack()
        if version is not None:
            patches.enter_context(mock.patch.object(expat, "version_info", version))
            patches.enter_context(mock.patch.object(
                pyexpat, "EXPAT_VERSION", "expat_" + ".".join(map(str, version))))
        with patches, contextlib.redirect_stdout(out):
            _, missing = run_region(self.REGION, ns)
        self.assertIsNone(missing)
        return out.getvalue(), ns["EXPAT_FIXES"]

    def test_output_on_this_interpreter(self):
        out, fixes = self._run()
        self.assertEqual(pyexpat.EXPAT_VERSION, out.splitlines()[0])
        for fixed_in, fix in fixes:
            self.assertEqual(expat.version_info < fixed_in, fix in out, (fixed_in, out))

    def test_a_build_at_2_7_2_is_not_reported_clean(self):
        """The retired one-liner printed `patched` for any Expat >= 2.7.2, while Trap 4 says
        2.8.1 and 2.8.2 fix live CVEs. Asserted at every boundary."""
        for version in [(2, 3, 0), (2, 7, 1), (2, 7, 2), (2, 8, 1), (2, 8, 2), (2, 9, 0)]:
            with self.subTest(version=version):
                out, fixes = self._run(version)
                listed = [v for v, fix in fixes if fix in out]
                self.assertEqual([v for v, _ in fixes if version < v], listed)
                self.assertEqual(not listed, "no fix listed here is missing" in out)
                self.assertNotIn("patched", out)

    def test_the_check_and_the_prose_name_the_same_gates(self):
        """One source of thresholds: every Expat version the § Python XML stdlib section
        names is a row of the check, and every row is named there."""
        _, fixes = self._run()
        self.assertEqual(DOCUMENTED_GATES, {v for v, _ in fixes})
        text = REFERENCE.read_text("utf-8")
        start = text.index("**stdlib (`xml.etree.ElementTree`")
        section = text[start:text.index("**lxml is version-gated", start)]
        named = {tuple(int(p) for p in m.groups())
                 for m in re.finditer(r"(?<![\d.])2\.(\d+)\.(\d+)(?![\d.])", section)}
        named = {(2,) + v for v in named}
        named.discard((2, 7, 1))  # the build the table was measured on, not a gate
        self.assertEqual(DOCUMENTED_GATES, named)


if __name__ == "__main__":
    unittest.main(verbosity=2)
