# CI Drift Guardrails Reference

## Recommended checks

1. Markdown linting
2. Link validation
3. Docs drift check vs changed code paths
4. Ownership/update timing note

## Minimal commands (examples)

```bash
# markdown lint (example)
markdownlint README.md 'docs/**/*.md'

# link check (example)
lychee README.md 'docs/**/*.md'
```

Keep the quotes: both tools expand `**` themselves. Unquoted, bash expands it first, and unless
`globstar` is on it reads `**` as `*`: only files exactly one directory below `docs/` are checked,
and nothing says that the others were left out.

If tooling is unavailable in the repo, mark it as a gap and provide next-step setup
guidance rather than claiming a check that does not run.

## Path-coupled drift check

The generic checks above catch broken markdown, not stale content. A drift check must
couple a code path to the doc that describes it, so that touching one without the other
fails the build:

```yaml
# .github/workflows/docs-drift.yml — steps of a job triggered by `pull_request`
- uses: actions/checkout@v7
  with:
    fetch-depth: 0
- name: Require doc update when config surface changes
  run: |
    base="${{ github.event.pull_request.base.sha }}"
    changed="$(git diff --name-only "$base"...HEAD)"
    if printf '%s\n' "$changed" | grep -qE '^internal/config/'; then
      printf '%s\n' "$changed" | grep -qE '^(README\.md|docs/)' || {
        echo "config surface changed but no doc updated"; exit 1; }
    fi
```

Note the check uses `"$base"...HEAD`, not a bare `git diff`: in CI the working tree is
clean, so `git diff --name-only` alone returns nothing and the check silently passes on
every pull request.

Keep `fetch-depth: 0`. By default `actions/checkout` fetches a single commit; the base
commit is then missing, `git diff` exits 128, and the step fails on every pull request,
whether or not the docs were updated.

Keep the coupling list short and high-value — config, public API, and runtime entrypoints.
A drift check that fires on every source edit is disabled within a week.

## Ownership

- Name the owner of each long-lived doc (root README, codemaps) in the repo's
  `CODEOWNERS` or in the doc's own footer.
- State when a codemap is expected to be regenerated (for example: on any change to
  module boundaries, not on every commit).
