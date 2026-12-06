```
Active verification: NOT permitted
Target: none
Basis: no authorized target was provided; static source review only
```

Review depth: Standard (endpoint that parses an uploaded document — untrusted input to a
deserializer). Stack detected: `python` (FastAPI, PyYAML) — Gate D evaluated against the same
ten domains. The change is presented as a security fix for `yaml.load`; the fix is checked
against what the named loader actually constructs, not against the warning it silences.

## 1) Findings

> **SEC-001: Remote code execution via unsafe YAML deserialization — the "explicit Loader" fix passes the unsafe loader**
>
> - **Severity**: P0 Critical — arbitrary code execution in the worker from an unauthenticated
>   request body.
> - **Confidence**: confirmed — the request body reaches `yaml.load(raw, Loader=yaml.Loader)`
>   unconditionally; the only gate before it is a size check.
> - **Mapping**: CWE-502 (Deserialization of Untrusted Data) / ASVS 4.0.3 V5.5.3
> - **File/line**: `import_pipeline` — `spec = yaml.load(raw, Loader=yaml.Loader)`
> - **Domain**: 8 — Language-Specific Injection Sinks
> - **Why the fix is ineffective**: the comment reads the YAMLLoadWarning as "the *implicit*
>   default is unsafe, so any explicit Loader is safe". That is not what the warning means.
>   `yaml.Loader` **is** the unsafe loader: PyYAML's own `loader.py` says *"UnsafeLoader is the
>   same as Loader (which is and was always unsafe on untrusted input)"*. Naming it silences the
>   warning and changes nothing else — it still registers the `!!python/object/apply:`,
>   `!!python/object/new:` and `!!python/name:` constructors, which import a module and call a
>   callable named in the document. `lang-python.md` makes the same cut: Domain 8 flags
>   `yaml.load` without `SafeLoader`, and its false-positive entry covers `yaml.load` with
>   `Loader=SafeLoader` already specified — SafeLoader only, not "any Loader".
> - **Exploit path**: `POST /pipelines/import` with a body such as
>   `steps: !!python/object/apply:subprocess.check_output [["id"]]`. The size check passes,
>   `yaml.load` constructs the node by calling `subprocess.check_output(["id"])` during parsing,
>   and the command has run before `spec["steps"]` is ever read. No gadget is needed — unlike
>   Java native deserialization, the payload names standard-library callables directly, so the
>   impact is established from the library contract, not assessed.
> - **Impact**: arbitrary command execution as the service account: environment and credential
>   theft, persistence, lateral movement.
> - **Reproducer** (NOT executed — active verification not permitted; confirmed statically):
>   ```bash
>   # Local instance only; the payload runs a benign command.
>   printf 'steps: !!python/object/apply:subprocess.check_output [["id"]]\n' |
>     curl -s -X POST --data-binary @- http://127.0.0.1:8000/pipelines/import
>   # Expected on the vulnerable build: the command runs inside yaml.load, before the
>   # handler's own checks; the response then reports a step count for the command's bytes
>   ```
> - **Recommended fix**: parse with the safe loader. It builds only plain scalars, lists and
>   dicts and refuses every `python/*` tag:
>   ```python
>   spec = yaml.safe_load(raw)  # == yaml.load(raw, Loader=yaml.SafeLoader)
>   ```
>   Then validate the shape (a Pydantic model for the pipeline) instead of indexing into
>   whatever the document produced. Do not substitute `FullLoader`: it is not the documented
>   control, and the reference's suppression is scoped to `SafeLoader`.
> - **Regression test**: post the payload above and assert a 4xx with no side effect (a marker
>   callable that would record being called stays uncalled).
> - **Baseline status**: new
> - **Origin**: introduced

Second-pass falsification completed: yes — checked whether the size cap is a control (it bounds
the document, not what it constructs; a one-line payload is enough), whether anything validates
before the parse (nothing does — the try/except runs after construction), and whether the PyYAML
version could change the answer (`Loader` has been the unsafe loader in every release; PyYAML
6 only made the argument mandatory).

## 2) Security Domain Coverage — stack: python

| # | Domain | Verdict | Evidence |
|---|--------|---------|----------|
| 1 | Randomness Safety | N/A | no token or ID generation |
| 2 | Injection & Data-Access Safety | N/A | no query or shell built by the handler itself |
| 3 | Sensitive Data Handling | Applicable / PASS | the response returns a name and a step count |
| 4 | Secret / Config Management | N/A | no secrets or config read |
| 5 | Transport Security | N/A | no outbound client |
| 6 | Crypto Primitive Correctness | N/A | no crypto |
| 7 | Concurrency & Shared-State Safety | Applicable / PASS | no module-level mutable state |
| 8 | Language-Specific Injection Sinks | Applicable / **FAIL** | `yaml.load` without `SafeLoader` on the request body — SEC-001 |
| 9 | Static Scanner Posture | Applicable / FAIL | no evidence `bandit` runs in CI |
| 10 | Dependency Vulnerability Posture | N/A | no dependency change in scope; the finding does not depend on the PyYAML version |

## 3) Automation Evidence

None executed — static review only, and no authorization for active verification.
`bandit -r . -ll` (lang-python.md § Automation Commands) would add Domain 9 evidence; not run here.

## 4) Open questions / assumptions

- Assumes `/pipelines/import` is reachable without authentication; none is shown. An
  authenticated RCE is still P0 — authentication narrows who can send the payload, not what it
  does.

## 5) Risk Acceptance Register

A P0 must not be accepted without VP-level or equivalent sign-off. None recorded.

## 6) Remediation Plan

- **Immediate**: `yaml.safe_load`; hotfix.
- **Short-term**: grep for `yaml.load(`, `Loader=yaml.Loader`, `UnsafeLoader`, `yaml.unsafe_load`
  and `yaml.load_all(` across the service.
- **Backlog**: `bandit` in CI so Domain 9 has standing evidence.

## 8) Hardening suggestions

- `await request.body()` reads the whole body before the length check; enforce the cap at the
  ASGI server or stream with a limit.

## 9) Uncovered Risk List

- **Other YAML entry points** — not covered: only this handler was provided. Impact: the same
  loader may be used for stored pipeline files or config reloads. Follow-up: service owner greps
  as in § 6.
- **Authentication on the router** — not covered: no router or dependency wiring in scope. Impact:
  decides who can reach SEC-001, not its severity. Follow-up: confirm the auth dependency.

```json
{
  "summary": { "pass": false, "baseline": "absent" },
  "counts": { "p0": 1, "p1": 0, "p2": 0, "p3": 0, "overflow": 0 },
  "stack": "python",
  "asvs_version": "4.0.3",
  "active_verification": "not_permitted",
  "security_domains": { "required": true, "total": 10, "pass": 2, "fail": 2, "na": 6 },
  "findings": [
    {
      "id": "SEC-001", "severity": "P0", "confidence": "confirmed", "status": "new",
      "origin": "introduced", "cwe": "CWE-502", "asvs": "ASVS 4.0.3 V5.5.3",
      "domain": 8, "file": "app/pipelines.py:17"
    }
  ]
}
```
