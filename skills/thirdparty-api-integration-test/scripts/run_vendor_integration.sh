#!/usr/bin/env bash
# Controlled runner for third-party integration tests.
#
#   bash <skill-dir>/scripts/run_vendor_integration.sh [--env-prefix PREFIX_]... \
#        <env-file> <go-package> [extra go test args...]
#
# WHERE TO RUN IT: from the TARGET REPOSITORY ROOT (so a relative package like
# `./internal/pkg/thirdparty/vendor` resolves against that repo), invoking this script by the
# ABSOLUTE path of the installed skill. SKILL.md's `allowed-tools` auto-approves exactly
# `bash ${CLAUDE_SKILL_DIR}/scripts/run_vendor_integration.sh *`, which Claude Code expands to
# that absolute path.
#
# WHY A WRAPPER: separate shell invocations do NOT carry env vars forward, so an
# "export …; then go test" recipe is unreliable under a strict tool runtime. This runs in a
# SINGLE invocation. It PARSES <env-file> as KEY=VALUE data (it never `source`s it — sourcing
# would execute arbitrary shell hidden in the file) and accepts only ALLOWLISTED keys, validates
# the safety-critical vars, refuses a production target by default, fixes the safety flags
# (`-tags=integration -count=1 -timeout=<bounded> -v`), restricts extra args to a strict
# ALLOWLIST (so neither `-count`/`-timeout`/`-tags` nor their `-test.count`/`-test.timeout`
# binary-flag forms, nor `-args`, can slip through), replaces credential values from the env file
# with [REDACTED] in the streamed output, and — as a final anti-false-green check — refuses to
# report success unless a marker-named integration test actually PASSED (a parent test whose
# subtests all skipped did not).
#
# Exit codes: 2 usage / refused input, 3 missing gate var or production target, 4 green but no
# integration test passed, 5 green but a credential value appeared in the output; otherwise
# `go test`'s own status.
set -euo pipefail

# --env-prefix declares the vendor key prefixes the env file may use (STRIPE_ for
# STRIPE_BASE_URL, STRIPE_TOKEN, ...). It is a command-line option on purpose: the declaration
# must come from whoever runs the job — visible in the permission prompt and the CI config —
# never from the file whose contents it governs.
env_prefixes=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --env-prefix=*) p="${1#--env-prefix=}"; shift ;;
    --env-prefix)
      if [[ $# -lt 2 ]]; then
        echo "--env-prefix requires a value, e.g. --env-prefix STRIPE_" >&2
        exit 2
      fi
      p="$2"; shift 2 ;;
    *) break ;;
  esac
  if [[ ! "$p" =~ ^[A-Z][A-Z0-9]*_$ ]]; then
    echo "invalid --env-prefix '$p': use UPPERCASE letters/digits ending in '_', e.g. STRIPE_" >&2
    exit 2
  fi
  # Backstop for a prefix copied from the env file itself: these name families configure git,
  # ssh, TLS, the dynamic linker, cgo, the shell or HTTP proxies — never vendor settings.
  case "$p" in
    GIT_ | SSH_ | SSL_ | LD_ | DYLD_ | CGO_ | XDG_ | BASH_ | PKG_CONFIG_ | HTTP_ | HTTPS_ \
      | NO_ | ALL_ | FTP_ | GCC_ | GO_)
      echo "refuse --env-prefix '$p': variables under it configure tooling, not a vendor" >&2
      exit 2 ;;
  esac
  env_prefixes="$env_prefixes $p"
done

envfile="${1:-}"
pkg="${2:-}"
if [[ -z "$envfile" || -z "$pkg" ]]; then
  echo "usage: run_vendor_integration.sh [--env-prefix PREFIX_]... <env-file> <go-package> [go test args...]" >&2
  exit 2
fi
shift 2

if [[ ! -f "$envfile" ]]; then
  echo "env file not found: $envfile" >&2
  exit 2
fi

# The package argument must not smuggle a flag (e.g. `-count=0` as the "package" would land
# after our -count=1 and win). Require a plain package spec, never one starting with '-'.
if [[ "$pkg" == -* || ! "$pkg" =~ ^[A-Za-z0-9._/@~-]+(\.\.\.)?$ ]]; then
  echo "invalid go-package argument (must be a package path like ./... or ./internal/x, not a flag)" >&2
  exit 2
fi

# Extra args are restricted to a STRICT ALLOWLIST. A denylist is not enough: Go accepts both the
# `-count`/`-timeout` test flags AND their `-test.count`/`-test.timeout` binary-flag forms, plus
# `-args`, `-list`, `-c`, `-exec`, `-o`, etc. Only these run-selection flags may pass through;
# anything else (including any `-test.*`) is refused. Concurrency (`-p`/`-parallel`) is NOT on the
# list — it is fixed below, because an unbounded value could fan out concurrent calls to a paid
# API (see the VENDOR_TEST_PARALLELISM bound). Flags taking a separate value consume the next token, which
# must not itself look like a flag.
i=1
while [[ $i -le $# ]]; do
  a="${!i}"
  case "$a" in
    -v | --v | -race | --race | -short | --short | -failfast | --failfast)
      ;;
    -run=* | --run=* | -skip=* | --skip=* | -shuffle=* | --shuffle=*)
      ;;
    -run | --run | -skip | --skip | -shuffle | --shuffle)
      i=$((i + 1))
      if [[ $i -gt $# || "${!i}" == -* ]]; then
        echo "flag $a requires a value" >&2
        exit 2
      fi
      ;;
    *)
      echo "refuse disallowed go test arg: $a" >&2
      echo "allowed extra args: -run/-skip/-shuffle <value>, -v/-race/-short/-failfast" >&2
      echo "(-tags/-count/-timeout/-p/-parallel and their -test.* forms, -args, -list are fixed or forbidden)" >&2
      exit 2
      ;;
  esac
  i=$((i + 1))
done

# The integrity marker is read from the AMBIENT environment, BEFORE the env file is parsed,
# and the file is forbidden from setting it (see env_key_is_allowed below). The anti-false-green
# check at the bottom is the runner's own integrity parameter; taking it from a file the
# runner deliberately treats as untrusted would let that file switch the check off.
# Measured: with `VENDOR_TEST_NAME_MATCH=Test` in the env file, a run in which only a plain
# unit test passed went from exit 4 ("none matching 'Integration'") to exit 0.
name_match="${VENDOR_TEST_NAME_MATCH:-Integration}"
if [[ -z "$name_match" ]]; then
  echo "VENDOR_TEST_NAME_MATCH must be non-empty (the integration test-name marker)" >&2
  exit 2
fi
# Report it immediately: any log, including one that ends in an early refusal, then
# shows which integrity parameter the final PASS check was going to use.
echo "runner: integration test-name marker = '${name_match}'" >&2

# Keys the env file MAY set — an allowlist. Parsing instead of `source`ing stops shell
# execution inside the file, but exporting an arbitrary key walks straight back into it:
# measured, a single line `GOFLAGS=-exec=/path/to/script` made `go test` run that script while
# the suite still printed `--- PASS` and this runner exited 0. The fix that followed refused
# ~30 named keys, and a later probe showed the stub `go` still received `GOCACHEPROG=<program>`
# (a command go runs as its build cache) and `GOENV=<file>` (a config file that can carry
# GOFLAGS) from the env file. The set of variables that change what `go test`, cgo, git or the
# test binary does is open-ended, so the file may set only:
#   - this runner's own keys and the gate keys the helpers read (listed below);
#   - `ENV` (the environment label — this script never spawns the interactive sh that reads
#     it as a startup file) and `CONFIG_DIR` (the repository's config loader);
#   - keys under a prefix declared with --env-prefix.
# `VENDOR_TEST_NAME_MATCH` is refused even under a declared VENDOR_ prefix: it is the
# integrity parameter of the final PASS check, read only from the ambient environment.
env_key_is_allowed() {
  case "$1" in
    VENDOR_TEST_NAME_MATCH) return 1 ;;
    THIRDPARTY_INTEGRATION | ENV | CONFIG_DIR | INTEGRATION_ALLOW_PROD | INTEGRATION_ALLOW_DESTRUCTIVE \
      | VENDOR_SANDBOX_HOSTS | VENDOR_TEST_ACCOUNTS | VENDOR_MAX_CALLS | VENDOR_TEST_TIMEOUT \
      | VENDOR_TEST_PARALLELISM) return 0 ;;
  esac
  local p
  for p in $env_prefixes; do
    [[ "$1" == "$p"* ]] && return 0
  done
  return 1
}

# Credential-looking values from the env file, kept out of the streamed output (see
# redact_stream). Matched by KEY NAME, so a secret under an unrevealing name is not caught —
# this is a backstop for a test that logs a token, not a substitute for maskID/redactURL.
secrets=()
nsec=0

# Parse KEY=VALUE lines WITHOUT executing the file. `source` would run any shell code in the
# env file (e.g. `X=$(rm -rf …)`); the file may also hold tokens, so on a malformed line we
# report only the LINE NUMBER — never echo the content (it could contain a secret).
lineno=0
while IFS= read -r line || [[ -n "$line" ]]; do
  lineno=$((lineno + 1))
  line="${line%$'\r'}"                       # tolerate CRLF
  [[ -z "$line" || "$line" == '#'* ]] && continue
  if [[ "$line" != *=* ]]; then
    echo "malformed line $lineno in $envfile (expected KEY=VALUE)" >&2
    exit 2
  fi
  key="${line%%=*}"
  val="${line#*=}"
  if [[ ! "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
    echo "invalid env key on line $lineno in $envfile" >&2
    exit 2
  fi
  # A key name is safe to echo (it matched the identifier pattern above and is not a value).
  if ! env_key_is_allowed "$key"; then
    echo "refuse env key '$key' on line $lineno in $envfile: the file may set only the gate" >&2
    echo "keys (THIRDPARTY_INTEGRATION, ENV, CONFIG_DIR, INTEGRATION_ALLOW_PROD/_DESTRUCTIVE," >&2
    echo "VENDOR_SANDBOX_HOSTS, VENDOR_TEST_ACCOUNTS, VENDOR_MAX_CALLS, VENDOR_TEST_TIMEOUT," >&2
    echo "VENDOR_TEST_PARALLELISM) and keys under a prefix declared with --env-prefix (e.g." >&2
    echo "--env-prefix STRIPE_). Toolchain, shell and proxy variables belong in your shell or CI." >&2
    exit 2
  fi
  # strip one layer of matching surrounding quotes, if present
  if [[ ${#val} -ge 2 && "$val" == \"*\" ]]; then val="${val:1:${#val}-2}"; fi
  if [[ ${#val} -ge 2 && "$val" == \'*\' ]]; then val="${val:1:${#val}-2}"; fi
  # Values shorter than 8 characters are not tracked: redacting "1" or "dev" everywhere
  # would mangle the output while protecting nothing.
  case "$key" in
    *TOKEN* | *SECRET* | *PASSWORD* | *PASSWD* | *PASSPHRASE* | *CREDENTIAL* | *PRIVATE* \
      | *API_KEY* | *APIKEY* | *_KEY | *AUTH*)
      if [[ ${#val} -ge 8 ]]; then
        secrets[nsec]="$val"
        nsec=$((nsec + 1))
      fi ;;
  esac
  export "$key=$val"
done < "$envfile"

# Required safety vars (the gate + sandbox host allowlist + test account allowlist). Host and
# account values are validated inside the test (fail-closed Go path); this is a fast pre-check.
for v in THIRDPARTY_INTEGRATION VENDOR_SANDBOX_HOSTS VENDOR_TEST_ACCOUNTS; do
  if [[ -z "${!v:-}" ]]; then
    echo "missing required var: $v (set it in $envfile)" >&2
    exit 3
  fi
done
if [[ "${THIRDPARTY_INTEGRATION}" != "1" ]]; then
  echo "THIRDPARTY_INTEGRATION must be 1 to run integration tests" >&2
  exit 3
fi

# Refuse a production target by default (host/account are validated in-test; this is a
# fast fail before compiling).
env_lc="$(printf '%s' "${ENV:-}" | tr '[:upper:]' '[:lower:]')"
if [[ "$env_lc" == "prod" || "$env_lc" == "production" ]] && [[ "${INTEGRATION_ALLOW_PROD:-}" != "1" ]]; then
  echo "refuse ENV=${ENV} without INTEGRATION_ALLOW_PROD=1" >&2
  exit 3
fi

# The test timeout must always be bounded on BOTH ends. It defaults to 300s and may be set via
# VENDOR_TEST_TIMEOUT (a Go duration in s/m/h). A value outside [1s, 3600s] is refused, not
# adjusted: a 0 disables the timeout, and something like 999999h is effectively no protection.
# The pattern drops leading zeros and limits the digits: bash reads 0999999 as a broken octal
# number, and the comparison below then let it through.
timeout_val="${VENDOR_TEST_TIMEOUT:-300s}"
if [[ ! "$timeout_val" =~ ^0*([0-9]{1,9})(s|m|h)$ ]]; then
  echo "VENDOR_TEST_TIMEOUT must be a Go duration in s/m/h, e.g. 300s or 5m (got: rejected)" >&2
  exit 2
fi
to_n="${BASH_REMATCH[1]}"
case "${BASH_REMATCH[2]}" in
  s) to_secs=$to_n ;;
  m) to_secs=$((to_n * 60)) ;;
  h) to_secs=$((to_n * 3600)) ;;
esac
if [[ $to_secs -lt 1 || $to_secs -gt 3600 ]]; then
  echo "VENDOR_TEST_TIMEOUT must be between 1s and 3600s (1h policy cap); got ${to_secs}s" >&2
  exit 2
fi

# Bound suite concurrency. VENDOR_MAX_CALLS caps each package's test binary, so a large -p runs
# several budgets at once, and a large -parallel hammers the vendor's rate limit. Default fully
# serial (1); allow raising to a small cap ([1,4]) via VENDOR_TEST_PARALLELISM. -p and -parallel
# are set here, never by callers.
par="${VENDOR_TEST_PARALLELISM:-1}"
if [[ ! "$par" =~ ^[1-9][0-9]*$ ]] || [[ "$par" -gt 4 ]]; then
  echo "VENDOR_TEST_PARALLELISM must be an integer in [1, 4] (cost guard); got: ${par}" >&2
  exit 2
fi

# `name_match` was resolved and reported near the top, from the AMBIENT environment, before
# the env file was parsed — and the file is forbidden from setting it (see env_key_is_allowed).
# A repo with a different test-name convention exports VENDOR_TEST_NAME_MATCH in its shell or
# CI job, which is a deliberate act outside the untrusted config file.

# Run with -v so we can confirm from the output that a real integration test actually PASSED.
# Capture while still streaming. -tags/-count/-timeout/-p/-parallel/-v are fixed; extra args were
# allowlisted above. Give mktemp an explicit template under $TMPDIR: bare `mktemp` on macOS/BSD
# ignores $TMPDIR (it resolves the darwin per-user temp via confstr), which a caller cannot redirect.
runlog="$(mktemp "${TMPDIR:-/tmp}/run_vendor_integration.XXXXXX")"
trap 'rm -f "$runlog"' EXIT

# Replace each tracked credential value with [REDACTED], line by line so the output keeps
# streaming, and return 1 if anything was replaced. A quoted pattern inside ${//} is matched
# literally, so a value full of glob characters is still replaced as text.
redact_stream() {
  local line i hit=0
  while IFS= read -r line || [[ -n "$line" ]]; do
    i=0
    while [[ $i -lt $nsec ]]; do
      if [[ "$line" == *"${secrets[$i]}"* ]]; then
        line="${line//"${secrets[$i]}"/[REDACTED]}"
        hit=1
      fi
      i=$((i + 1))
    done
    printf '%s\n' "$line"
  done
  return "$hit"
}

# -json=false: an inherited GOFLAGS=-json (CI jobs set it for test reports) turns every result
# line into JSON, and the verdict below would see no PASS at all.
set +e
go test -json=false -tags=integration -count=1 -timeout="$timeout_val" -p="$par" -parallel="$par" -v "$pkg" "$@" 2>&1 | redact_stream | tee "$runlog"
pipe=("${PIPESTATUS[@]}")
set -e
status=${pipe[0]}
leaked=${pipe[1]}

# A credential in the output is a failed run even when every test passed: the log already
# went to the terminal, the CI log or a model's context.
if [[ $leaked -ne 0 ]]; then
  echo "runner: a credential value from $envfile appeared in the test output (shown above as" >&2
  echo "[REDACTED]) — fix the test's logging (maskID / redactURL / unwrapURLErr); failing the run" >&2
  if [[ $status -eq 0 ]]; then
    exit 5
  fi
  exit "$status"
fi

# Anti-false-green (output-contract §"never report PASS when tests were skipped"): a green exit
# is NOT success unless a real integration test PASSED. `go test` exits 0 when every test SKIPs
# (e.g. a destructive tier without INTEGRATION_ALLOW_DESTRUCTIVE) or a -run/-skip pattern matched
# nothing — neither verified the vendor. A PARENT test prints `--- PASS` even when every one of
# its subtests SKIPped, so only a LEAF counts. go prints the subtests of a test right below it and
# indented deeper, so a result is a leaf when the next one is not deeper. The names cannot tell:
# `GET /v1/charges` and `GET /v1/charges/42` may be siblings. A result also counts after text that
# a test printed without a newline. LC_ALL=C: macOS awk aborts on output that is not valid UTF-8, such as a
# logged binary response body.
# Prints: ok | other (only leaves without the marker passed) | none (no leaf passed).
leaf_verdict() {
  LC_ALL=C MARKER="$name_match" awk '
    function leaf() { if (index(name, ENVIRON["MARKER"])) { r = "ok" } else if (r == "none") { r = "other" } }
    BEGIN { r = "none" }
    /--- (PASS|FAIL|SKIP): [^ ]+ \([0-9.]+s\)$/ {
      sub(/^.*[^ ] *--- /, "--- ")
      match($0, /^ */); d = RLENGTH
      if (name != "" && d <= depth) leaf()
      depth = d; name = ($2 == "PASS:") ? $3 : ""
    }
    END { if (name != "") leaf(); print r }' "$1"
}

if [[ $status -eq 0 ]]; then
  case "$(leaf_verdict "$runlog")" in
    ok) ;;
    other)
      echo "runner: a test passed, but none matching '${name_match}' — the third-party integration tests did not run (check -run)" >&2
      exit 4
      ;;
    *)
      echo "runner: exit was 0 but no test PASSED (every test or every subtest skipped, or none ran) — refusing to report success" >&2
      exit 4
      ;;
  esac
fi
exit "$status"
