# Docs-as-Code Engineering Practices

Load this reference when the user asks about doc CI, PR templates, auto-generation, or when setting up documentation infrastructure for a new project.

---

## Document CI Checks

Treat documentation with the same rigor as code. Add these checks to the CI pipeline:

| Check | Tool | Purpose |
|-------|------|---------|
| Scorecard floor + staleness | `scripts/lint_doc.py` | Metadata, table completeness, fences, Pangu spacing, and document age vs. review cadence |
| Markdown format | markdownlint | Heading levels, list indentation, blank lines |
| Spelling | cspell / aspell | Catch typos in mixed Chinese/English text |
| Link validity | lychee | Detect dead links and 404s |
| Code block compilation | `go vet` / `go build` | Ensure Go code examples actually compile |
| Terminology consistency | Vale (custom rules) | Detect synonym mixing (e.g. "集群" vs "cluster") |

### Implementation Priority

1. **`lint_doc.py`** — one file to copy and nothing to install, and it is the only check here
   that notices a document has gone stale. Run it over changed docs on every PR, and over the
   whole tree on a schedule (staleness is a function of the clock, so it surfaces with no commit
   to trigger it). The workflow below does both.
2. **markdownlint** — catches 80% of formatting issues with near-zero setup.
3. **lychee** — dead links are the fastest path to reader distrust. It is the checker the
   workflow below uses; any maintained link checker serves.
4. **cspell** — add a `.cspell.json` with custom dictionary for domain terms.
5. **Vale** — higher setup cost but catches terminology drift.
6. **Code block compilation** — extract blocks into `_example_test.go` files.

### Adapting the Linter to Your Conventions (`.techdocrc.json`)

The linter's defaults encode *this skill's* conventions. Your repository's conventions outrank
them (SKILL.md Gate 1), so declare them once instead of arguing with the tool on every file.
Drop a `.techdocrc.json` beside your docs — the nearest one to the linted file wins, so a
`docs/` subtree may differ from the repository root.

```json
{
  "metadata": {
    "location": "footer",
    "required": ["title", "maintainer", "state", "updated"],
    "aliases": { "owner": ["maintainer"], "last_updated": ["updated"] },
    "status_field": "state",
    "status_values": ["wip", "published", "archived"],
    "date_field": "updated"
  },
  "staleness": { "max_age_days": 180, "grace_days": 14 },
  "title": { "require_h1_match": false },
  "tables": { "reference_required_columns": ["type", "description"] }
}
```

| Key | Use when |
|---|---|
| `metadata.location` | `footer` for page metadata at the end; `none` when in-document blocks are forbidden (the metadata, staleness and applicable-versions checks then report as skipped rather than failing, and the scorecard items about metadata become N/A) |
| `metadata.aliases` | The repo already uses `maintainer:`/`author:`/`updated:` and renaming every doc is not worth it |
| `metadata.status_values` | A different lifecycle vocabulary |
| `staleness.*` | A different review rhythm, or `"enabled": false` for an archive. Add your own cadence names to `cadence_days`, e.g. `{"weekly": 7}`; a `review_cadence` with any other name is reported |
| `title.require_h1_match` | A deliberate convention of long sidebar titles and short headings |
| `pangu.*` | English-only repos (`"enabled": false`), or a house style that tolerates loose spacing |
| `tables.reference_required_columns` | Your parameter tables genuinely need a different column set |

A typo in a section or field name (`"max_age_day"`) is rejected with exit code 3 rather than
silently ignored, and so is a value of the wrong kind (`"enabled": "false"`, an unknown document
type); only the keys of the user-keyed maps (`aliases`, `cadence_days`) are free.
Print the effective merge to confirm what the linter will enforce:

```bash
python3 scripts/lint_doc.py docs/some-page.md --print-config
```

### Example GitHub Actions Workflow

> **Action versions in this example are illustrative, not current.** A skill that preaches
> anti-staleness must not ship pins that rot silently — this file previously carried
> `checkout@v4`, `markdownlint-cli2-action@v18`, and
> `gaurav-nelson/github-action-markdown-link-check@v1`, the last of which has since been
> **archived by its author**. Before adopting, resolve each `uses:` against its current
> release page and replace the `vN` below, then let Dependabot keep it current (config after
> the workflow). Treat any unverified pin as a finding in your own doc review.

The workflow runs in your repository, where this skill is not installed. Copy
`scripts/lint_doc.py` there first, for example to `tools/lint_doc.py`; it needs only Python 3.9
or newer.

```yaml
name: docs-ci
on:
  pull_request:
    paths: ['docs/**', '**/*.md']
  schedule:
    - cron: '0 6 * * 1'   # weekly: a document goes stale without any commit

# Least privilege: this job only needs to read the tree. Without an explicit block the job
# inherits the repository default, which is often write.
permissions:
  contents: read

jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      # Pin to the current major of each action — verify before use, see note above.
      - uses: actions/checkout@vN
        with:
          fetch-depth: 0   # the diff below needs the base branch; the default is one commit

      - name: List the documents to check
        env:
          BASE_REF: ${{ github.base_ref }}
        run: |
          if [ "$GITHUB_EVENT_NAME" = pull_request ]; then
            git diff --name-only -z --diff-filter=d "origin/$BASE_REF...HEAD" -- 'docs/*.md'
          else
            git ls-files -z --error-unmatch -- 'docs/*.md'   # no document at all: wrong path
          fi > "$RUNNER_TEMP/docs"

      - name: Check them with lint_doc.py
        run: |
          status=0
          while IFS= read -r -d '' file; do
            report=$(python3 tools/lint_doc.py "$file" 2>&1) || status=1
            printf '== %s\n%s\n' "$file" "$report"
            # Age is a warning, so it leaves the linter's exit code at 0.
            case $report in
              *'] staleness '*'already warns the reader'*) ;;   # needs-update or deprecated
              *'] staleness '*) status=1 ;;
            esac
          done < "$RUNNER_TEMP/docs"
          exit "$status"

      - uses: DavidAnson/markdownlint-cli2-action@vN
        with:
          globs: '**/*.md'

      # Link checking: prefer a maintained checker. lychee is the common choice now that the
      # gaurav-nelson action is archived; confirm the current major on its releases page.
      - name: Check links
        uses: lycheeverse/lychee-action@vN
        with:
          args: --no-progress --verbose 'docs/**/*.md'
          fail: true
```

An overdue document fails the job until somebody revises it or sets `status: needs-update`. After
that the job passes, because the document no longer claims to be correct, and the warning stays in
the log. A `deprecated` document passes for the same reason; a `last_updated` in the future always
fails.

`lint_doc.py` gets only `docs/`, because a README or a changelog has no metadata block and would
fail. Without `--type` it does not run the checks that depend on the document type
(`table-columns`, `maintenance`); where a folder holds one type of document, pass that type.

**Keep the pins fresh automatically** — `.github/dependabot.yml`:

```yaml
version: 2
updates:
  - package-ecosystem: github-actions
    directory: /
    schedule:
      interval: weekly
```

Without this, action pins are exactly the kind of silent staleness the §Anti-Staleness rules
exist to prevent — and the docs-CI workflow is the last place you want it, because a dead
action reports success by not running.

---

## PR Template — Doc Impact Section

Add to the team's PR template to prevent documentation drift:

```markdown
### Doc Impact
- [ ] This change does NOT affect any existing documentation
- [ ] Updated related docs (link: ___)
- [ ] Code examples in docs verified runnable
- [ ] New API/config items added to reference docs
```

**Why this matters**: Code and docs are merged in the same PR, so documentation stays in sync by default. Retrofitting docs after a release almost never happens.

---

## Auto-Generate Where Possible

| Source | Tool | Output |
|--------|------|--------|
| Go package comments | `godoc` / `pkgsite` | API documentation |
| OpenAPI annotations | swag / oapi-codegen | REST API documentation |
| Proto files | protoc-gen-doc | gRPC interface docs |
| Database DDL | tbls / schemaspy | Data dictionary |

**Principle**: what can be generated from code should never be hand-written. Hand-written docs inevitably drift from code; auto-generated docs stay in sync with each build.

### When to Auto-Generate vs. Hand-Write

| Content | Auto-Generate | Hand-Write |
|---------|--------------|------------|
| API parameter tables | ✓ | |
| Error code reference | ✓ | |
| Data dictionary / schema | ✓ | |
| Architecture rationale | | ✓ |
| Runbook procedures | | ✓ |
| Concept explanations | | ✓ |
| Getting-started guides | | ✓ |

Auto-generation handles "what exists"; hand-writing handles "why" and "how to use it well."

---

## Document Review vs. Code Review

| Dimension | Code Review | Document Review |
|-----------|-------------|-----------------|
| Primary focus | Correctness, performance, security | Understandability, executability, completeness |
| Reviewer perspective | "Is the implementation correct?" | "Can the reader complete the task independently?" |
| Common blind spots | Edge cases | Missing prerequisites, undefined terms |
| Validation method | Run tests | Have someone unfamiliar follow the doc |

**Practical tip**: the best document reviewer is someone who does NOT know the system. If they can follow the doc successfully, the doc is good. If they get stuck, the doc needs work.

---

## Version Compatibility Matrix

For critical documents, include a compatibility table to prevent version misuse:

| Component | Version | Status | Notes |
|-----------|---------|--------|-------|
| Go | 1.24.x | Supported | Current verified version |
| MySQL | 8.0.x | Supported | Parameter semantics verified |
| Redis | 7.x | Supported | Command examples based on this |
| MySQL | 5.7.x | Limited | See legacy doc |

Place at the top of the document (after metadata) or in an Appendix. Update when any component version changes.
