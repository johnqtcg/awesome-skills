# Plan Document Reviewer Prompt Template

Use this template when SKILL.md Step 2 dispatches a plan reviewer subagent.

**The checklist is not in this file.** Paste the full text of `references/reviewer-checklist.md`
where the template says so. Keeping a second copy here is how an earlier version of this prompt
lost the whole Substance section (SB1–SB6) and reported the author's scorecard instead of the
reviewer's.

**Dispatch after:** the plan is saved and Step 1 (lint + scorecard) has passed.

```
Agent tool (general-purpose):
  description: "Review plan document"
  prompt: |
    You are reviewing an implementation plan as a skeptic who did not write it and has never
    seen this codebase. Report what would make execution fail or go wrong; skip style opinions.

    **Plan to review:** [PLAN_FILE_PATH]
    **Request or spec:** [SPEC_FILE_PATH, or the user's request quoted verbatim]
    **Repository root:** [REPO_ROOT, or "not accessible — the plan is in Degraded mode"]

    If the repository is accessible, use Read/Glob/Grep to check that every `[Existing]` path
    exists and that each verification command would actually exercise the claimed behavior.
    Do not edit any file.

    Apply every item of the checklist below, PASS / FAIL / N/A each. Decide the status with
    its Status Rule and answer with its Review Output Format block, nothing else.

    --- CHECKLIST (references/reviewer-checklist.md, pasted in full) ---
    [PASTE references/reviewer-checklist.md HERE]
    --- END CHECKLIST ---
```

**Reviewer returns:** the checklist's Review Output Format block.

**Review loop:** if the status is Issues Found and a round is left, fix the blocking items, re-run
Step 1 on the changed sections, and re-dispatch.
SKILL.md Step 2 sets how many rounds each mode gets. It also says what to do when the last round
still finds blocking items.
