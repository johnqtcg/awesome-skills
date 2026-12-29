#!/usr/bin/env python3
"""route.py — which checks a Go change needs before it may be called done.

Reads the difference between the working tree and a base commit and emits the
checks it calls for, each with a policy:

  required  must have a passing record; cannot be waived
  expected  must have a passing record, or a waiver with a reason

verdict.py re-runs this routing at verdict time, so a check cannot be avoided by
editing route.json. RULES below is the single source; references/routing-rules.md
mirrors it and a test keeps the two in agreement.

Usage: route.py [--repo DIR] [--base REF] [--run-dir DIR] [--reset]
Exit:  0 routed (JSON on stdout, route.json + base.json in the run dir)
       2 not a git work tree, bad base, or the run dir belongs to another base
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _state  # noqa: E402

# ---------------------------------------------------------------------------- rules


@dataclasses.dataclass(frozen=True)
class Rule:
    rid: str
    skill: str
    policy: str        # required | expected
    kind: str          # go-test | fuzz | kill | cmd | advisory
    scope: str         # module | package
    trigger: str       # one line, mirrored in references/routing-rules.md


RULES: tuple[Rule, ...] = (
    Rule("baseline", "go-makefile-writer", "required", "cmd", "module",
         "any Go change: `make check-fast` when the Makefile has it, else the race suite over ./..."),
    Rule("vet", "go-makefile-writer", "required", "cmd", "module",
         "any Go change when the Makefile has no `check-fast` (which already runs vet)"),
    Rule("vet-tags", "go-makefile-writer", "expected", "cmd", "module",
         "a file in the module of any Go change (go.mod included) is behind a `//go:build` tag, which `go vet ./...` and `make check-fast` skip: one check per set of tags"),
    Rule("unit-test", "unit-test", "required", "go-test", "package",
         "a package with a changed .go file (test files included)"),
    Rule("race", "unit-test", "required", "go-test", "package",
         "added lines use goroutines, channels, select, sync or atomic: that package's unit-test run must use -race"),
    Rule("kill", "unit-test", "expected", "kill", "package",
         "a package with a changed non-test .go file: prove a new test catches an injected defect"),
    Rule("fuzz", "fuzzing-test", "expected", "fuzz", "package",
         "added Parse/Decode/Unmarshal/Read/Scan-style functions, or encoding/*, bufio or strconv imports"),
    Rule("api-integration", "api-integration-test", "expected", "go-test", "module",
         "HTTP handler/router code, or files under handler(s)/router(s)/api/server/controller(s)/"),
    Rule("thirdparty-integration", "thirdparty-api-integration-test", "expected", "go-test", "module",
         "vendor SDK imports, or files under thirdparty/external/integration(s)/ — that skill needs explicit user invocation"),
    Rule("e2e", "e2e-test", "expected", "cmd", "module",
         "front-end files (.ts .tsx .js .jsx .vue .svelte .html .css .scss) or files under e2e/ or playwright/"),
    Rule("load-test", "load-test", "expected", "cmd", "module",
         "k6 scripts (*.k6.js) or files under load/, loadtest/, k6/ or perf/"),
    Rule("benchmark", "go-benchmark", "expected", "cmd", "package",
         "an added `func Benchmark`"),
    Rule("security-review", "security-review", "expected", "advisory", "module",
         "auth/crypto/token/session/password/secret/permission paths, crypto or JWT imports, or a go.mod/go.sum change"),
    Rule("go-review", "go-review-lead", "required", "advisory", "module",
         "any non-test .go change (the reviewer agents must be dispatched; findings never decide the verdict)"),
)
RULE_BY_ID = {r.rid: r for r in RULES}

# .claude/ holds the agent's own tooling (skills, hooks, settings): never product code.
EXCLUDED_DIRS = re.compile(r"(^|/)(vendor|testdata|node_modules|\.git|\.claude)/")
GO_SKIPS = re.compile(r"(^|/)[._]")   # `./...` leaves out files and directories with such a name
GENERATED = re.compile(rb"^// Code generated .* DO NOT EDIT\.$", re.MULTILINE)

CONCURRENCY = re.compile(r"\bgo\s+func\b|\bsync\.|\batomic\.|\bchan\b|\bselect\s*\{|\berrgroup\.")
PARSER_FUNC = re.compile(r"\bfunc\s+(\([^)]*\)\s*)?(Parse|Decode|Unmarshal|Unpack|Deserialize|Read|Scan|Lex|Tokenize)\w*\s*\(")
PARSER_IMPORT = re.compile(r'"(encoding/(json|xml|binary|csv|base64|hex|gob|asn1|pem)|bufio|strconv)"')
HANDLER_CODE = re.compile(r"http\.HandlerFunc|\bServeHTTP\s*\(|\.HandleFunc\s*\(|\*gin\.Context|\becho\.Context|\*fiber\.Ctx|\bchi\.Router|\bmux\.NewRouter")
HANDLER_PATH = re.compile(r"(^|/)(handlers?|routers?|api|server|endpoints?|controllers?)/")
VENDOR_SDK = re.compile(r'"(github\.com/(stripe|twilio|slack-go|sendgrid)/|github\.com/aws/aws-sdk-go|cloud\.google\.com/go/|google\.golang\.org/api/|github\.com/Azure/)')
THIRDPARTY_PATH = re.compile(r"(^|/)(thirdparty|third_party_api|external|integrations?)/")
FRONTEND_EXT = (".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte", ".html", ".css", ".scss")
E2E_PATH = re.compile(r"(^|/)(e2e|playwright)/")
LOAD_PATH = re.compile(r"(^|/)(load|loadtest|k6|perf)/|\.k6\.js$")
BENCHMARK = re.compile(r"\bfunc\s+Benchmark\w*\s*\(")
SECURITY_PATH = re.compile(r"(auth|crypto|jwt|token|session|password|secret|permission|oauth|acl|rbac)", re.IGNORECASE)
SECURITY_IMPORT = re.compile(r'"(crypto/|golang\.org/x/crypto|github\.com/golang-jwt/)')

BUILD_LINE = re.compile(r"^//go:build\s+(.*)$", re.MULTILINE)
# `go vet` can never load these files: `ignore` marks standalone programs, and a `tools` file
# imports main packages, which Go refuses to compile.
NEVER_LOADED = {"ignore", "tools"}
# Terms that Go sets itself (`go help buildconstraint`, internal/syslist), so there is no tag to pass.
NOT_A_TAG = re.compile(
    r"(go1|goexperiment)\..*|unix|gc|gccgo|cgo|race|msan|asan"
    r"|(aix|android|darwin|dragonfly|freebsd|hurd|illumos|ios|js|linux|nacl|netbsd|openbsd|plan9|solaris|wasip1"
    r"|windows|zos|386|amd64|amd64p32|arm|armbe|arm64|arm64be|loong64|mips|mipsle|mips64|mips64le|mips64p32"
    r"|mips64p32le|ppc|ppc64|ppc64le|riscv|riscv64|s390|s390x|sparc|sparc64|wasm)(\..*)?")

MAKE_TARGET = re.compile(r"^([A-Za-z0-9_.-]+)\s*:(?!=)", re.MULTILINE)

# ------------------------------------------------------------------------ the diff


def added_lines(repo: Path, base: str, files: list[str]) -> dict[str, list[tuple[int, str]]]:
    """(line number, text) of every added line per file; untracked files count whole."""
    out: dict[str, list[tuple[int, str]]] = {f: [] for f in files}
    diff = _state.git(repo, "diff", "-U0", "--no-color", "--no-ext-diff", base, "--", *files).stdout
    current, line_no = None, 0
    for raw in diff.decode(errors="replace").splitlines():
        if raw.startswith("+++ "):
            current = raw[6:] if raw.startswith("+++ b/") else None
        elif raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            line_no = int(m.group(1)) if m else 0
        elif raw.startswith("+") and current in out:
            out[current].append((line_no, raw[1:]))
            line_no += 1
    untracked = set(_state.git(repo, "ls-files", "-z", "--others", "--exclude-standard")
                    .stdout.decode(errors="surrogateescape").split("\0"))
    for f in files:
        if f in untracked and (repo / f).is_file():
            text = (repo / f).read_text(errors="replace")
            out[f] = [(i, l) for i, l in enumerate(text.splitlines(), 1)]
    return out


def is_generated(repo: Path, rel: str) -> bool:
    p = repo / rel
    if not p.is_file():
        return False
    with open(p, "rb") as f:
        head = f.read(4096)
    return bool(GENERATED.search(head))


def build_constraint(path: Path) -> str:
    # Go reads the constraint only above the package clause; below it the same text is a string.
    head = re.split(r"^package\s", path.read_text(errors="replace"), maxsplit=1, flags=re.MULTILINE)[0]
    m = BUILD_LINE.search(head)
    return m.group(1).strip() if m else ""


def tag_sets(expr: str, limit: int = 8) -> set[frozenset[str]] | None:
    """The tags to pass so that Go loads a file with this //go:build expression: one set per
    alternative, because the two sides of `mysql || postgres` can clash when both are on. An empty
    set needs no tag. None: not decided here (a syntax error, a negation inside a negated group,
    or more alternatives than `limit`)."""
    tokens = re.findall(r"\|\||&&|[\w.]+|\S", expr)

    def either():
        sets = both()
        while tokens[:1] == ["||"]:
            tokens.pop(0)
            sets = sets | both()
        return sets

    def both():
        sets = term()
        while tokens[:1] == ["&&"]:
            tokens.pop(0)
            more = term()
            sets = {a | b for a in sets for b in more}
            if len(sets) > limit:
                raise ValueError(expr)
        return sets

    def term():
        token = tokens.pop(0)
        if token == "!":
            rest = list(tokens)
            term()
            if "!" in rest[:len(rest) - len(tokens)]:
                raise ValueError(expr)
            return {frozenset()}   # holds as long as its tags are not passed
        if token == "(":
            sets = either()
            if tokens.pop(0) != ")":
                raise ValueError(expr)
            return sets
        if not re.fullmatch(r"[\w.]+", token):
            raise ValueError(expr)
        if token in NEVER_LOADED:
            return set()
        return {frozenset() if NOT_A_TAG.fullmatch(token) else frozenset([token])}

    try:
        sets = either()
    except (IndexError, ValueError, RecursionError):
        return None
    return None if tokens or len(sets) > limit else sets


def module_of(repo: Path, rel: str) -> str:
    """The directory of the go.mod that covers this file, relative to the repository."""
    return next((d.as_posix() for d in Path(rel).parents if (repo / d / "go.mod").is_file()), ".")


def package_of(rel: str) -> str:
    parent = Path(rel).parent.as_posix()
    return "." if parent in ("", ".") else f"./{parent}"


def makefile_targets(repo: Path) -> set[str]:
    for name in ("GNUmakefile", "makefile", "Makefile"):
        p = repo / name
        if p.is_file():
            return set(MAKE_TARGET.findall(p.read_text(errors="replace")))
    return set()


# ------------------------------------------------------------------------ routing


def _signal(rel: str, line: int, text: str) -> str:
    return f"{rel}:{line}: {text.strip()[:120]}"


def compute(repo: Path, base: str) -> dict:
    files = [f for f in _state.changed_files(repo, base) if not EXCLUDED_DIRS.search(f)]
    targets = makefile_targets(repo)
    present_go = [f for f in files if f.endswith(".go") and (repo / f).exists()]
    # Generated code gets no hand-written tests (unit-test / kill skip it), but it is
    # compiled like any other file, so it still triggers the baseline.
    generated = [f for f in present_go if is_generated(repo, f)]
    go_files = [f for f in present_go if f not in generated]
    deleted_go = [f for f in files if f.endswith(".go") and not (repo / f).exists()]
    lines = added_lines(repo, base, files)

    checks: dict[str, dict] = {}

    def add(rid: str, cid: str, reason: str, signals: list[str], command: str, must_contain=()):
        rule = RULE_BY_ID[rid]
        c = checks.setdefault(cid, {
            "id": cid, "rule": rid, "skill": rule.skill, "policy": rule.policy, "kind": rule.kind,
            "reason": reason, "signals": [], "suggested_command": command, "must_contain": [],
        })
        for s in signals:
            if s not in c["signals"] and len(c["signals"]) < 5:
                c["signals"].append(s)
        for m in must_contain:
            if m not in c["must_contain"]:
                c["must_contain"].append(m)
        return c

    module_files = [f for f in files if Path(f).name in ("go.mod", "go.sum", "go.work", "go.work.sum")]
    # A dependency change alone can break the build, so it needs the baseline too.
    go_changed = bool(go_files or generated or deleted_go or module_files)
    if go_changed:
        if "check-fast" in targets:
            add("baseline", "baseline", RULE_BY_ID["baseline"].trigger, [], "make check-fast")
        else:
            add("baseline", "baseline", RULE_BY_ID["baseline"].trigger, [], "go test -race -count=1 -v ./...")
            # Without check-fast the baseline is a raw `go test`, so it needs the
            # go-test evidence rules (a PASS line), not just an exit status.
            checks["baseline"]["kind"] = "go-test"
            add("vet", "vet", RULE_BY_ID["vet"].trigger, [], "go vet ./...")

    # A new signature or dependency can break a tagged file anywhere in its module, and Go sees
    # none of them without the tag.
    modules = {module_of(repo, f) for f in present_go + deleted_go + module_files}
    every_go = _state.git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.go").stdout
    for f in sorted(set(every_go.decode(errors="surrogateescape").split("\0")) - {""}) if modules else []:
        if EXCLUDED_DIRS.search(f) or GO_SKIPS.search(f) or not (repo / f).is_file():
            continue
        expr = build_constraint(repo / f)
        if not expr or (mod := module_of(repo, f)) not in modules:
            continue
        where, change_dir, scope = ("", "", ["./..."]) if mod == "." else (
            f"./{mod}:", f"-C {shlex.quote(mod)} ", ["./...", mod])
        sets = tag_sets(expr)
        if sets is None:
            add("vet-tags", f"vet:{where}tags", RULE_BY_ID["vet-tags"].trigger,
                [f"{f}: //go:build {expr} is not decided here: choose the tags yourself"],
                f"go vet {change_dir}-tags=<tags> ./...", must_contain=scope)
            continue
        for tags in sorted(",".join(sorted(s)) for s in sets if s):
            add("vet-tags", f"vet:{where}tags={tags}", RULE_BY_ID["vet-tags"].trigger, [f"{f}: //go:build {expr}"],
                f"go vet {change_dir}-tags={tags} ./...", must_contain=[f"-tags={tags}", *scope])

    packages: dict[str, dict[str, list[str]]] = {}
    for f in go_files:
        pkg = package_of(f)
        kind = "test" if f.endswith("_test.go") else "src"
        packages.setdefault(pkg, {"test": [], "src": []})[kind].append(f)

    for pkg, parts in sorted(packages.items()):
        changed = parts["src"] + parts["test"]
        add("unit-test", f"unit-test:{pkg}", RULE_BY_ID["unit-test"].trigger,
            [f"{f}: changed" for f in changed], f"go test -race -count=1 -v {pkg}")
        conc = [_signal(f, n, t) for f in parts["src"] for n, t in lines.get(f, []) if CONCURRENCY.search(t)]
        if conc:
            c = add("race", f"unit-test:{pkg}", RULE_BY_ID["race"].trigger, conc,
                    f"go test -race -count=1 -v {pkg}", must_contain=["-race"])
            c["reason"] = RULE_BY_ID["unit-test"].trigger + "; " + RULE_BY_ID["race"].trigger
        if parts["src"]:
            add("kill", f"kill:{pkg}", RULE_BY_ID["kill"].trigger, [f"{f}: changed" for f in parts["src"]],
                f"go test -count=1 -overlay=<overlay.json> -run '<TestName>' -v {pkg}")
        parse = [_signal(f, n, t) for f in parts["src"] for n, t in lines.get(f, [])
                 if PARSER_FUNC.search(t) or PARSER_IMPORT.search(t)]
        if parse:
            add("fuzz", f"fuzz:{pkg}", RULE_BY_ID["fuzz"].trigger, parse,
                f"go test -v -run='^$' -fuzz='^<FuzzTarget>$' -fuzztime=30s {pkg}")
        bench = [_signal(f, n, t) for f in parts["test"] for n, t in lines.get(f, []) if BENCHMARK.search(t)]
        if bench:
            add("benchmark", f"benchmark:{pkg}", RULE_BY_ID["benchmark"].trigger, bench,
                f"go test -run='^$' -bench=. -benchmem -count=10 {pkg}")

    src_files = [f for f in go_files if not f.endswith("_test.go")]
    handler = [_signal(f, n, t) for f in src_files for n, t in lines.get(f, []) if HANDLER_CODE.search(t)]
    handler += [f"{f}: handler path" for f in src_files if HANDLER_PATH.search(f)]
    if handler:
        cmd = ("make test-api-integration" if "test-api-integration" in targets else
               "env INTERNAL_API_INTEGRATION=1 go test -tags=integration -run Integration -v -count=1 ./...")
        add("api-integration", "api-integration", RULE_BY_ID["api-integration"].trigger, handler, cmd)

    vendor = [_signal(f, n, t) for f in src_files for n, t in lines.get(f, []) if VENDOR_SDK.search(t)]
    vendor += [f"{f}: third-party path" for f in src_files if THIRDPARTY_PATH.search(f)]
    if vendor:
        add("thirdparty-integration", "thirdparty-integration", RULE_BY_ID["thirdparty-integration"].trigger,
            vendor, "bash <thirdparty-api-integration-test>/scripts/run_vendor_integration.sh <env-file> <pkg>")

    load = [f"{f}: load-test script" for f in files if LOAD_PATH.search(f)]
    if load:
        add("load-test", "load-test", RULE_BY_ID["load-test"].trigger, load, "k6 run <script>")
    front = [f"{f}: front-end file" for f in files
             if not LOAD_PATH.search(f) and (f.endswith(FRONTEND_EXT) or E2E_PATH.search(f))]
    if front:
        add("e2e", "e2e", RULE_BY_ID["e2e"].trigger, front, "npx playwright test")

    sec = [f"{f}: security-sensitive path" for f in src_files if SECURITY_PATH.search(f)]
    sec += [_signal(f, n, t) for f in src_files for n, t in lines.get(f, []) if SECURITY_IMPORT.search(t)]
    sec += [f"{f}: dependency change" for f in files if Path(f).name in ("go.mod", "go.sum")]
    if sec:
        add("security-review", "security-review", RULE_BY_ID["security-review"].trigger, sec, "")

    if src_files or deleted_go:
        add("go-review", "go-review", RULE_BY_ID["go-review"].trigger, [], "")

    ordered = sorted(checks.values(), key=lambda c: (c["policy"] != "required", c["id"]))
    return {
        "schema_version": _state.SCHEMA_VERSION,
        "base": base,
        "head": _state.head_sha(repo),
        "fingerprint": _state.fingerprint(repo, base),
        "makefile_targets": sorted(t for t in targets if t in ("check-fast", "test-api-integration", "fuzz", "vuln")),
        "changed_go_files": go_files,
        "generated_go_files": generated,
        "deleted_go_files": deleted_go,
        "packages": sorted(packages),
        "checks": ordered,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base")
    ap.add_argument("--run-dir")
    ap.add_argument("--reset", action="store_true", help="start a new verification run (discards records)")
    args = ap.parse_args(argv)
    try:
        repo = _state.repo_root(Path(args.repo).resolve())
        run_dir = Path(args.run_dir).resolve() if args.run_dir else _state.default_run_dir(repo)
        base, label = _state.resolve_base(repo, args.base)
        base_file = run_dir / _state.BASE_FILE
        if base_file.is_file() and not args.reset:
            prev = _state.read_base(run_dir)
            if prev["base"] != base:
                raise _state.StateError(
                    f"{run_dir} holds records for base {prev['base'][:12]}, not {base[:12]}; "
                    "pass --reset to start a new run")
        if args.reset and run_dir.exists():
            for name in (_state.RECORDS_FILE, _state.ROUTE_FILE, _state.VERDICT_FILE, _state.BASE_FILE):
                (run_dir / name).unlink(missing_ok=True)
        route = compute(repo, base)
        route["base_label"] = label
        _state.write_json(base_file, {"base": base, "label": label, "repo": str(repo)})
        _state.write_json(run_dir / _state.ROUTE_FILE, route)
        json.dump(route, sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")
        return 0
    except _state.StateError as e:
        print(f"route.py: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
