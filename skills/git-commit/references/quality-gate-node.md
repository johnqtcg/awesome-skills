# Quality Gate: Node.js / TypeScript / Bun / Deno

Marker: `package.json` in the repo root (Bun uses it too); `deno.json` / `deno.jsonc` marks a Deno project (see the Deno section — the `<pm>` workflow below does not apply).

## Package Manager Detection

Pick the first match: `bun.lock` or `bun.lockb` → bun, `pnpm-lock.yaml` → pnpm, `yarn.lock` → yarn, `package-lock.json` or none → npm. Abbreviate as `<pm>` below. For bun, `<pm> exec --` is `bunx` and `<pm> test` is `bun run test`: plain `bun test` starts Bun's own test runner and ignores the `"test"` script.

## Lint

If `package.json` has a `"lint"` script: `<pm> run lint`.

## Type Check

If `tsconfig.json` exists: `<pm> exec -- tsc --noEmit`, or `<pm> run typecheck` if a `"typecheck"` script is defined. **Keep the `--`**: without it npm and Yarn 1 take `--noEmit` for themselves, and `tsc` writes `.js` files into the repository. (Use `exec` not `run` for direct binary invocation — `run` executes named scripts.)

## Tests

Determine scope by counting source files:

```bash
FILE_COUNT=$(git diff --cached --name-only -- '*.js' '*.ts' '*.jsx' '*.tsx' | wc -l | tr -d ' ')
```

- **<= 50 changed files AND no workspace monorepo**: `<pm> test`.
- **> 50 changed files OR workspace monorepo detected** (`workspaces` field in `package.json`, or `nx.json`, `turbo.json`, `lerna.json` exists):
  - **Workspace-aware tools (preferred)**:
    - nx: `npx nx affected --target=test --base=HEAD` (compares staged changes against current HEAD)
    - turborepo: `npx turbo run test --filter='...[HEAD]'` (unquoted, zsh reads the brackets as a file pattern and stops)
    - lerna: `npx lerna run test --since=HEAD`
  - **Manual path filtering** (if no workspace tool):
    ```bash
    CHANGED_DIRS=()   # -z reads names unescaped; the quoted array keeps each path in one piece
    while IFS= read -r d; do   # Jest and Vitest fail when no filter matches; an emptied directory never does
      [ -n "$(git ls-files -- ":(literal)$d")" ] && CHANGED_DIRS+=("$d")
    done < <(
      git diff --cached --name-only --no-renames -z -- '*.js' '*.ts' '*.jsx' '*.tsx' \
        | while IFS= read -r -d '' f; do dirname "$f"; done \
        | LC_ALL=C sort -u)
    # Jest
    <pm> test -- "${CHANGED_DIRS[@]}"
    # Vitest
    <pm> exec -- vitest run "${CHANGED_DIRS[@]}"
    ```
- If no `"test"` script exists in `package.json`, skip and note it (bun: run `bun test` if the repo has test files for it).

## Deno

Deno projects (`deno.json` / `deno.jsonc`, often no `package.json`) use the built-in toolchain instead of a package manager:

- Lint: `deno lint`
- Type check: `deno check .` (Deno ≥ 1.44; older versions need explicit entrypoints)
- Tests: `deno task test` if a `test` task is defined in `deno.json`, else `deno test`