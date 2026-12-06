"""The code blocks of `references/lang-python.md`, as tested source.

Each region between `bind-begin: NAME` and `bind-end: NAME` is quoted verbatim in the
reference (`<!-- bind: examples/python/security_examples.py#NAME -->`), and
`test_examples_executable.py::BoundSnippetTests` fails when the two drift apart.

This module is NOT imported. Several regions import third-party packages (jinja2,
itsdangerous, passlib) and use names the reference leaves to the reader (`app`, `db`,
`SECRET_KEY`, `password`). `security_examples_test.py` compiles every region and executes
each one statement by statement in a namespace that supplies those names, so a BAD half and
a GOOD half that rebind the same name are both reachable.
"""

# bind-begin: sql-injection
# BAD: string interpolation in SQL
@app.get("/users")
async def get_users(name: str):
    query = f"SELECT * FROM users WHERE name = '{name}'"  # injection
    return await db.fetch_all(query)

# GOOD: parameterized query
@app.get("/users")
async def get_users(name: str):
    query = "SELECT * FROM users WHERE name = :name"
    return await db.fetch_all(query, values={"name": name})
# bind-end: sql-injection


# bind-begin: deserialization
# BAD: pickle on untrusted input
import pickle
def load_session(data: bytes):
    return pickle.loads(data)  # arbitrary code execution

# GOOD: signed JSON. URLSafeTimedSerializer serializes with the json module (data only, no
# code runs on load); loads() raises BadSignature for a token not signed with SECRET_KEY and
# SignatureExpired past max_age. Signed, not encrypted: the client can read the payload.
from itsdangerous import URLSafeTimedSerializer
serializer = URLSafeTimedSerializer(SECRET_KEY)

def load_session(token: str):
    return serializer.loads(token, max_age=3600)
# bind-end: deserialization


# bind-begin: ssti-template-source
# BAD: user string compiled as a template body
from jinja2 import Template
def render(user_input: str):
    return Template(user_input).render()  # SSTI: {{ config }}, {{ ''.__class__ }}

# GOOD: template body comes from the repo; only the DATA is user-controlled.
from jinja2 import Environment, FileSystemLoader, select_autoescape
env = Environment(
    loader=FileSystemLoader("templates"),          # required for get_template()
    autoescape=select_autoescape(["html", "xml"]),  # XSS control, NOT an SSTI control
)

def render(template_name: str, **kwargs):
    if template_name not in {"invoice.html", "welcome.html"}:  # no path from user input
        raise ValueError("unknown template")
    return env.get_template(template_name).render(**kwargs)
# bind-end: ssti-template-source


# bind-begin: ssti-sandbox
# GOOD (only if untrusted template bodies are a real requirement)
from jinja2.sandbox import SandboxedEnvironment

env = SandboxedEnvironment(autoescape=True)
# bind-end: ssti-sandbox


# bind-begin: tls-context
# BAD: disabled certificate verification
import ssl
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

# GOOD: default secure context
import ssl
ctx = ssl.create_default_context()
# optionally set minimum version
ctx.minimum_version = ssl.TLSVersion.TLSv1_2
# bind-end: tls-context


# bind-begin: password-hashing
# BAD: raw hash without salt/stretch
import hashlib
password_hash = hashlib.sha256(password.encode()).hexdigest()

# GOOD: salted, deliberately slow hashing. passlib's argon2 needs a backend installed
# (argon2-cffi recommended); without one, hash() and verify() raise MissingBackendError.
from passlib.hash import argon2
password_hash = argon2.hash(password)  # at registration: store this
authenticated = argon2.verify(provided_password, stored_hash)  # at login: True or False
# bind-end: password-hashing


# bind-begin: expat-fixes-check
# pyexpat.EXPAT_VERSION is the check the Python docs name; version_info is the comparable tuple.
# One row per Expat fix release this file relies on. A build below a row is missing that fix;
# whether the CVE is reachable is decided per CVE (Trap 4), not by the version alone. For
# releases newer than the last row, read libexpat's expat/Changes.
import pyexpat
from xml.parsers import expat

EXPAT_FIXES = [
    ((2, 4, 0), "entity amplification limit: billion laughs, quadratic blowup (CVE-2013-0340)"),
    ((2, 6, 0), "CVE-2023-52426: entity amplification on builds without XML_DTD"),
    ((2, 6, 2), "CVE-2024-28757: entity amplification via isolated external parsers"),
    ((2, 7, 2), "CVE-2025-59375: allocation amplification (large tokens)"),
    ((2, 8, 0), "CVE-2026-41080: hash-salt entropy"),
    ((2, 8, 1), "CVE-2026-45186: quadratic runtime from attribute-name collisions"),
    ((2, 8, 2), "CVE-2026-50219, -56131, -56132, -56403 to -56412: 13 CVEs, reachability varies"),
]
missing = [f"below {'.'.join(map(str, v))}: {fix}" for v, fix in EXPAT_FIXES
           if expat.version_info < v]
print(pyexpat.EXPAT_VERSION)
print("\n".join(missing) or "no fix listed here is missing; check expat/Changes for newer ones")
# bind-end: expat-fixes-check
