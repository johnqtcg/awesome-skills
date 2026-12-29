---
name: git-commit
description: Safely create a git commit by validating repository state, staging intended changes, scanning for secrets/conflicts, generating a Conventional Commits message (repository convention first, else an English Angular default) from the staged diff, and committing without amend.
disable-model-invocation: true
allowed-tools: Read, Grep, Bash(git add*), Bash(git commit*), Bash(git status*), Bash(git diff *), Bash(git log*), Bash(git -c core.quotePath=false status *), Bash(git -c core.quotePath=false diff *), Bash(git -c core.quotePath=false show *), Bash(git stash list*), Bash(git stash show*), Bash(git rev-parse*), Bash(git show*), Bash(go list*), Bash(go build ./*), Bash(go vet ./*), Bash(go test*), Bash(golangci-lint run), Bash(pytest*), Bash(ruff check .), Bash(flake8*), Bash(mypy*), Bash(pyright*), Bash(cargo check*), Bash(cargo clippy -- -D warnings), Bash(cargo test*), Bash(mvn test -q), Bash(mvn test -pl * -am -q), Bash(./gradlew test), Bash(./gradlew :*:test), Bash(npm test*), Bash(npm run lint), Bash(npm run typecheck), Bash(npm exec -- tsc --noEmit), Bash(npm exec -- vitest run *), Bash(yarn test *), Bash(yarn run lint), Bash(yarn run typecheck), Bash(yarn exec -- tsc --noEmit), Bash(yarn exec -- vitest run *), Bash(pnpm test *), Bash(pnpm run lint), Bash(pnpm run typecheck), Bash(pnpm exec -- tsc --noEmit), Bash(pnpm exec -- vitest run *), Bash(bun test *), Bash(bun run lint), Bash(bun run typecheck), Bash(bunx tsc --noEmit), Bash(bunx vitest run *), Bash(deno lint), Bash(deno check*), Bash(deno test*), Bash(deno task test), Bash(npx nx affected --target=test --base=HEAD), Bash(npx turbo run test --filter='...[HEAD]'), Bash(npx lerna run test --since=HEAD), Bash(make test), Bash(make check), Bash(git config --get*), Bash(gitleaks*), Bash(bash "${CLAUDE_SKILL_DIR}/scripts/secret-scan.sh"*), Bash(bash "${CLAUDE_SKILL_DIR}/scripts/stash-guard.sh"*), Bash(bash "${CLAUDE_SKILL_DIR}/scripts/run-gate.sh"*), Bash(bash "${CLAUDE_SKILL_DIR}/scripts/detect-ecosystems.sh"*), Bash(bash "${CLAUDE_SKILL_DIR}/scripts/resolve-scope.sh"*)
metadata:
  short-description: Safely commit staged changes in the repo's message convention
---

# Git Commit (Safety Enhanced)

Create a commit from the current working tree: safety gates first, then a concise message in the repository's own convention (Angular style in English if it has none).

Maintainers only: the measured evidence behind each contract below, and how to re-derive it, is in `references/design-evidence.md`.

## Hard Rules

- Never commit with unresolved conflicts.
- Never commit secrets, credentials, keys, or `.env` sensitive values.
- **Subject line must fit the repo's limit — default `<= 50 chars` total** (including `type(scope): `). A commitlint/`CONTRIBUTING` limit discovered in §5 replaces that default; the §6 guard enforces whichever applies. There is no separate absolute 50.
- Do not use `--amend` or `--no-verify` unless explicitly requested; if already pushed, warn about force push.
- **A quality gate only checks**: never pass an option that fixes, deploys or publishes, and wrap only §4 gate commands in `run-gate.sh`/`stash-guard.sh`. `allowed-tools` only pre-approves; it cannot enforce these two rules, because a pattern cannot see the arguments after it.
- If any safety gate fails, stop and report clearly.
- One commit = one logical change. Do not mix unrelated fixes, features, or formatting.

## Workflow

Invoke bundled scripts exactly as `bash "${CLAUDE_SKILL_DIR}/scripts/<name>.sh"`: Claude Code fills in this skill's directory here and in `allowed-tools`, so a repository's own `scripts/run-gate.sh` is not pre-approved. Keep the working directory at the **target repo root**; the scripts read the repo through git.

### 1. Preflight
```bash
git rev-parse --is-inside-work-tree                 # must print "true"
git -c core.quotePath=false status --short           # quotePath=false: see the raw path
BRANCH=$(git rev-parse --abbrev-ref HEAD)            # "HEAD" means detached (allowed)

# In-progress operation? Worktree-safe: resolve real paths, never read .git/ directly.
for state in rebase-merge rebase-apply MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD; do
  [ -e "$(git rev-parse --git-path "$state")" ] && echo "IN_PROGRESS $state"
done

# Unresolved conflicts: this diff exits 0 regardless, so act on OUTPUT, not exit code.
git -c core.quotePath=false diff --name-only --diff-filter=U
```
STOP (hard block — report which one and what to resolve) if any of these hold:
- `--is-inside-work-tree` did not print `true`;
- any `IN_PROGRESS <state>` line printed (rebase / merge / cherry-pick / revert in progress);
- the conflict diff printed any path (unresolved merge conflicts).

A detached `HEAD` is not a stop condition — proceed and note it in the report.

### 2. Staging

- **Snapshot what is already staged first**: `git -c core.quotePath=false diff --cached --name-only`. If files are already staged that the user did not ask to commit, STOP and ask — commit them together, keep them staged for later, or split. Never silently fold pre-staged files into this commit.
- If the user names exact files, stage those only with `git add -- <paths>` (the `--` keeps a path that starts with `-` from being parsed as an option).
- If the user says "commit my changes", start from `git -c core.quotePath=false status --short`. **Use `-c core.quotePath=false` on any git command whose paths you show the user or pass back to git**: the default escapes non-ASCII paths to `"\346\272\220…"`, which `git add --` rejects.
- Count changed paths. **If > 8 files, list the full file set and confirm before staging** — unless the user already authorized that exact set (named the files, said "commit all of these", or confirmed it earlier in this session).
- If `<= 8` files, read the diffs and split by logical intent. If one file mixes intents, use `git add -p`.
- Stage task-related untracked files only when they clearly belong to the same change.
- If unstaged or untracked changes remain after staging, the quality gate MUST run through the isolation wrapper (§4) so it sees exactly the staged snapshot.
- Verify staging with `git -c core.quotePath=false diff --cached --stat`. If nothing is staged, stop.
- Run `git -c core.quotePath=false diff --cached --submodule=short`. If a submodule pointer changed, confirm it is intentional.

### 3. Secret/sensitive-content gate

```bash
bash "${CLAUDE_SKILL_DIR}/scripts/secret-scan.sh"
```
Uses the repo's `gitleaks` when installed, and always runs a built-in regex fallback over **added** staged lines only — removing a secret is never blocked. Exit code: **0 = the scan completed** (clean, or findings printed for triage — "no secret" is never a gate failure); **2 = it could not complete**, and every stage that failed names itself. Treat 2 as a gate failure, never as clean. Output lines:

- `SECRET_CANDIDATE: <file>:<line>: <redacted>` — real source line numbers, cut at the match so only its first 4 chars survive.
- `CONTEXT: <file>:<line>: <text>` — 2 lines around each candidate, cut by the same rule.

A line is **reported** when it holds a known credential shape, or a sensitive key name followed by `:` or `=` (case-insensitive). It is **cut** at the earliest of those *or* any 20+ char token-ish run. **Residual risk: a short literal not attached to a sensitive key still prints** — context is a triage aid, not a sanitiser; do not paste it into a public channel.
- `ALLOWLISTED: …` — matched a glob in the **committed** `.commit-secret-allowlist` (`HEAD` version; a staged-but-uncommitted allowlist is ignored).
- `SENSITIVE_FILE: <path>` — staged filename that is key material by name (`.env`, `id_rsa`, `*.pem`, …).
- `SCANNER_ERROR: …` — gitleaks misconfiguration or crash (script exits 2); the regex fallback still ran but is NOT equivalent coverage — fix the scanner or get explicit user sign-off.

Triage every match. **Path/type never auto-dismisses a match — real keys do get committed into tests and docs. Only a committed allowlist hard-dismisses; everything else lowers confidence and is still surfaced.**

| # | Filter | Effect |
|---|---|---|
| 1 | `ALLOWLISTED:` line (committed `.commit-secret-allowlist` glob) | Hard-dismiss — but confirm the entry's scope/provenance; treat an unfamiliar allowlist as untrusted |
| 2 | Test/fixture path (`/test(s)/`, `/__tests__/`, `/spec/`, `/mock(s)/`, `/fixture(s)/`, `/example(s)/`, `/testdata/`, `/snapshot(s)/`, or a common test suffix) | Downgrade to low confidence — still report |
| 3 | Documentation file (`.md`, `.rst`, `.adoc`, `.mdx`) | Downgrade — still report |
| 4 | Comment line (after stripping `+`/whitespace: `//`, `#` not `#!/`, `--`, `/*`, `*`, `%`, `;;`, `REM `) | Downgrade — still report |

High-confidence matches are blockers; downgraded matches need a human decision (never silently dropped). Binary files and high-entropy strings are out of scope for the regex fallback — rely on `gitleaks`/`detect-secrets` for those.

### 4. Quality gate

Detect ecosystems — extensions **and** dependency-manifest markers, so staging only `go.mod` or `package.json` still selects the right gate:
```bash
bash "${CLAUDE_SKILL_DIR}/scripts/detect-ecosystems.sh"   # one per line, most staged files first
```
Deletions count. **Empty output = none; exit 2 = unknown** — never treat exit 2 as "nothing to gate".

- `go` → load `references/quality-gate-go.md`; `node` → `references/quality-gate-node.md`; `python` → `references/quality-gate-python.md`; `java` → `references/quality-gate-java.md`; `rust` → `references/quality-gate-rust.md`
- **Run the gate for EVERY detected ecosystem**, largest first — a 5-Go-file + 1-TS-file stage runs both the Go and the Node gates (scope each gate to its own files where the reference allows). Never skip a minority ecosystem.
- The marker list is not exhaustive. Detector prints nothing but the stage clearly belongs to an ecosystem (an unlisted marker such as an uncommon lockfile) → pick that gate by judgment and say so in the report; otherwise try `make test` / `make check`, else report `quality gate: not detected`.
- Makefile wrappers take precedence over raw ecosystem commands.
- If a check fails, stop and report it. The user may explicitly skip; report `quality gate: skipped by user`.
- **Timeout (enforced, not advisory)**: default **120 seconds** per gate command. If the repo wrapper or environment sets `COMMIT_TEST_TIMEOUT`, `QUALITY_GATE_TIMEOUT_SECONDS`, or `SKILL_QUALITY_GATE_TIMEOUT_SECONDS`, use it and report the chosen timeout before running long tests. **Exit `124` = timed out** (one code on every host); **exit 2 = the timeout could not be enforced**, so no gate ran. Both block the commit.
  ```bash
  bash "${CLAUDE_SKILL_DIR}/scripts/run-gate.sh" [-t <repo-wrapper-seconds>] <gate command>
  ```
- **Isolation (guaranteed restore)**: when unstaged or untracked changes are present, wrap the enforcer in the stash guard so they are stashed and restored exactly once on **every** exit path — pass, failure, timeout, or interrupt (SIGINT/SIGTERM exit 130/143 after the restore):
  ```bash
  bash "${CLAUDE_SKILL_DIR}/scripts/stash-guard.sh" bash "${CLAUDE_SKILL_DIR}/scripts/run-gate.sh" make test
  ```
  Its exit code is the gate's. **Only a failed restore keeps the stash** (a conflict, tracked files changed while the gate ran, another stash on top): it prints `git stash apply --index <OID>`, exits 1 if the gate had passed, and may leave a **partial** worktree, so follow the instructions. **The gate does not run** when `git stash` fails (exit 1) or cannot isolate everything, e.g. dirty submodule content or files marked assume-unchanged (exit 2). **No commit yet** also exits 2: stage, move or ignore the leftovers, or run the empty first commit it prints (ask first); then rerun.

### 5. Compose commit message

**First discover the repo's own convention — it overrides the defaults below:**
- commitlint config (`.commitlintrc*`, `commitlint.config.*`, or a `commitlint` key in `package.json`) → follow its `type-enum`, case, and length rules.
- `.gitmessage` template (`git config --get commit.template`), or commit rules in `CONTRIBUTING`/`AGENTS.md` → follow them.
- A convention found here replaces the Angular / English / 50-char defaults: type set, language, subject length.
- Carry the subject length you found into the §6 guard as `SUBJECT_MAX` (default 50).

Scope discovery — these rules are mechanical, so run them rather than re-deriving them:
```bash
bash "${CLAUDE_SKILL_DIR}/scripts/resolve-scope.sh"   # SCOPE: <name>|(none) + SCOPE_SOURCE:
```
- `canonical` — a scope used **>= 3 times in the last 50 commits** that matches a staged path and is **not contradicted by a second canonical scope**. A stage spanning two known scopes is a mixed commit: scope is omitted, never resolved to whichever is more frequent. A staged path matching no canonical scope (`CHANGELOG.md`) does not block.
- `bootstrap` — **fewer than 10 conventional commits in the last 50**, so the convention is not established; the scope comes from the staged directories with generic containers (`src`, `pkg`, `internal`, `services`, `tests`, …) stripped, and only when one stable directory remains.
- `omitted` — use `<type>: <subject>`. Exit 2 = the repo could not be read: omit the scope and say so.
- Never invent a scope from filenames or issue text. If the answer looks wrong for this change, omit — do not substitute your own.
- Format is `<type>(<scope>): <subject>` or `<type>: <subject>`; for a breaking change use `<type>!:` and/or a `BREAKING CHANGE: <what>` footer.
- Subject must be imperative, no trailing period, and <= 50 chars (or the repo's discovered limit); body explains **why** and wraps at 72 chars.
- Add required trailers when repo policy or the user asks: `Signed-off-by:` (`git commit -s`), `Co-authored-by:`, and issue refs (`Closes #123`).

### 6. Commit

Single-line commit:
```bash
SUBJECT='<type>(<scope>): <subject>'
SUBJECT_MAX=${SUBJECT_MAX:-50}   # 50 default; set from the repo convention (§5)
SUBJECT_LEN=$(( $(printf '%s' "$SUBJECT" | LC_ALL=C tr -d '\200-\277' | wc -c) ))
[ "$SUBJECT_LEN" -le "$SUBJECT_MAX" ] || { echo "subject too long ($SUBJECT_LEN/$SUBJECT_MAX)"; exit 1; }
case "$SUBJECT" in *.) echo "subject must not end with ."; exit 1 ;; esac
git commit -m "$SUBJECT"
```

Multi-line commit — the heredoc is the **single source**; the guard checks the exact first line that will be committed (no separate SUBJECT variable to drift):
```bash
SUBJECT_MAX=${SUBJECT_MAX:-50}   # see §5
MSG=$(cat <<'EOF'
<type>(<scope>): <subject>

<body — explain why, wrap at 72 chars>

<footer>
EOF
)
SUBJECT=${MSG%%$'\n'*}; SUBJECT_LEN=$(( $(printf '%s' "$SUBJECT" | LC_ALL=C tr -d '\200-\277' | wc -c) ))
[ "$SUBJECT_LEN" -le "$SUBJECT_MAX" ] || { echo "subject too long ($SUBJECT_LEN/$SUBJECT_MAX)"; exit 1; }
case "$SUBJECT" in *.) echo "subject must not end with ."; exit 1 ;; esac
printf '%s\n' "$MSG" | git commit -F -
```
Prefer `git commit -F -` for a multi-paragraph body. Multiple `-m` flags work — each becomes its own paragraph — but cannot control wrapping inside one and are quoting-fragile for footers.

Hook awareness:

- If commitlint, pre-commit, husky, or lefthook rejects the commit, read the error and adapt the message.
- Never use `--no-verify` unless explicitly requested.
- Report the hook name and the adjustment made.

### 7. Post-commit report
```bash
git rev-parse --short HEAD
git show -s --format='%h %s' HEAD          # hash + subject
git -c core.quotePath=false show --name-status --format= HEAD   # changed files (NOT --no-patch: it disables --name-status)
```
Report the hash, final subject, changed files summary, and quality gate status.

## Message Examples

- `fix(account): guard nil balance map before merge`
- `test: add case for tail-mapping loss`

```text
fix(auth): prevent token refresh race condition

Two concurrent requests could both trigger a refresh, causing one to
use an invalidated token. Add mutex to serialize refresh calls.

Closes #245
```

## Edge Cases

- `--allow-empty`: only if the user requests or agrees to it. Note it in the post-commit report.
- If the file at `git rev-parse --git-path SQUASH_MSG` exists (worktree-safe — never read `.git/` directly), warn that this may be a squash-merge residual state.

## Failure Handling

- Safety gate failure → stop and report the exact blocker.
- Commit failure → report the git error and leave staging untouched.
