# Stopping and Handing Off

Use this reference when deciding whether to keep searching, when to stop, and where to send the
user when this skill cannot finish the job.

## When This Skill Is the Wrong Tool

You are already a model with a search tool, so "switch to an AI search product" is not a hand-off
— it sends the user to a tool with the same weaknesses and less context. Hand off by what the
task needs instead:

| Signal | Hand off to | Why |
| --- | --- | --- |
| Every claim must be traceable to a quoted excerpt, file line or test — a fact-check, an audit, a decision someone will challenge | the `deep-research` skill | it keeps a citation per claim and checks the quoted text; this skill stops at "a page I opened says so" |
| The synthesis needs 10+ sources compared side by side | the `deep-research` skill | a larger budget and a source table per claim |
| The content lives in a walled garden (WeChat, Xiaohongshu, Douyin, app-only content) | the platform's own search, run by the user | neither `WebSearch` nor Google indexes it |
| The answer is behind a paywall or a login | the publisher, a library, or the user's own subscription | do not substitute a summary for the document |
| The user needs to verify an AI-generated claim | the original source | another model's summary is not evidence for the first one |

## Search Budget

How many queries each mode and round may run is set in SKILL.md Gate 7. What each round is for:

- Round 1 — Primary, Precision, Expansion
- Round 2 — reformulate based on the first gaps
- Round 3 — last-resort language, platform, or angle switch

Maximum: 8 queries before stopping, in any mode. If 8 queries do not produce a satisfactory answer, the problem is usually framing, not insufficient clicking.

## When to Stop and Report

Stop searching and report what you have when:

- The Gate 3 evidence chain for the question is satisfied (for a single factual claim, one
  official or primary source that directly answers it is the whole chain) and, in Deep mode, three
  or more sources have been compared
- The budget is exhausted without direct evidence
- The information does not appear to exist publicly

When stopping, state:

- What you found
- What remains uncertain
- What next strategy would likely resolve the gap

## Degradation Protocol

The Full / Partial / Blocked levels are defined in exactly one place:
SKILL.md § Honest Degradation, including the decision tree that says which question to ask first. They are not
restated here: a second definition drifts, and one strong source is not a Full verdict when the
evidence chain has two or three links.

What this file adds is the hand-off when you stop at **Blocked**:

- The queries you attempted, so the user can reuse or modify them
- Which platform to search directly (e.g., "search directly on WeChat for 公众号 articles")
- Whether the `deep-research` skill would close the gap (see the table above)

**Never fabricate content to fill gaps. Transparency about limitations is more valuable than false completeness.**
