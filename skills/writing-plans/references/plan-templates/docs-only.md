# Docs-Only Plan Template

**Trigger signals:** README update, API reference, inline docs, CHANGELOG, configuration guide

**Default mode:** SKIP (no formal plan), or Lite when several files must stay consistent. Same rule as
SKILL.md Gate 2, and its size rows count for docs too: a large docs change is Standard or Deep.

## Decision

Most docs changes should SKIP the planning phase entirely. The first three rows are for changes too
small for the Standard and Deep rows of Gate 2:

| Situation | Action |
|---|---|
| Single file, straightforward content update | SKIP — proceed directly |
| Multiple files, cross-references need updating | Lite checklist |
| New documentation section with examples to verify | SKIP — write it and run the examples |
| Any docs change large enough for a Standard row of Gate 2 | Standard (rare) |
| Any docs change large enough for a Deep row of Gate 2 | Deep (rare) |

## Required Sections (Lite only)

1. **Files to update** — list with `[Existing]`/`[New]` labels
2. **Verification** — link check, build check, or visual review command

## Skippable Sections

- TDD workflow (no testable behavior)
- Risk & Rollback (docs are trivially reversible)
- Dependency graph
- Architecture overview

## Skeleton (Lite)

```markdown
**Mode:** Lite

- [ ] Update `docs/api/endpoints.md` [Existing] — add new endpoint docs
- [ ] Update `README.md` [Existing] — add the endpoint to the API overview
- [ ] Verify links: `<link check command or manual review>`
- [ ] Verify build: `<docs build command>` — no broken references
- [ ] Commit: `docs(<scope>): <description>`
```

## SKIP Example

```
Applicability Gate: docs-only change, no logic → SKIP formal plan.
Proceeding directly: update docs/api/endpoints.md, verify links, commit.
```