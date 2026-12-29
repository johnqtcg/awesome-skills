# Document Type Templates

Load only the template matching the classified document type. Do not load all templates.

## Table of Contents

1. [Task Document (Runbook)](#task-document-runbook)
2. [Concept Document](#concept-document)
3. [Reference Document](#reference-document)
4. [Troubleshooting Document](#troubleshooting-document)
5. [Design Document (RFC / ADR)](#design-document-rfc--adr)

---

## Task Document (Runbook)

Use when the reader's goal is **"complete an operation"**.

````markdown
---
title: <Document Title>
owner: <team or person>
status: draft            # draft | active | needs-update | deprecated
last_updated: YYYY-MM-DD # must be a real calendar date
review_cadence: monthly  # monthly: release/deploy/incident | quarterly | biannually
applicable_versions: <e.g. kubectl 1.29+>  # required when the body pins a version
---

# <Verb + Object, e.g. "Deploy XXX Service">

## 1. Goal and Scope
- Target reader:
- Problem solved:
- Applicable scope:
- Out of scope:

## 2. Prerequisites
- Permissions:
- Environment:
- Dependencies:
- Input materials:

## 3. Steps
### 3.1 <Step Name>
- Purpose:
- Command:
  ```bash
  <copy-paste command>
  ```
- Verification level: <V1 executed | V2 sourced from file:line | V3 unverified>
- Expected output:
  ```text
  <key output>
  ```
- Common failures:

### 3.2 <Step Name>
...

## 4. Verification and Rollback
- Verify command:
- Pass criteria:
- Rollback trigger:
- Rollback steps:

## 5. Troubleshooting (FAQ)

## 6. Maintenance
- Update when: <the commands, config keys or versions this runbook depends on change>
````

**Minimum viable task doc**: must contain at least Prerequisites, Steps, Expected Output, Verification, Rollback. A task doc missing any of these five is not deliverable: the scorecard counts them as Critical. Where a procedure has no prerequisites or nothing to roll back, keep the section and say so.

---

## Concept Document

Use when the reader's goal is **"understand a concept"**.

````markdown
---
title: <Document Title>
owner: <team or person>
status: draft            # draft | active | needs-update | deprecated
last_updated: YYYY-MM-DD # must be a real calendar date
review_cadence: biannually  # background knowledge; quarterly if the subject moves faster
---

# <Noun Phrase, e.g. "Connection Pool Internals">

## 1. Definition
<One sentence: what is it?>

## 2. Background and Problem
<Why does this concept/component exist? What problem does it solve?>

## 3. Core Principles
<How it works. Use diagrams for 3+ interacting components.>

## 4. When to Use / When NOT to Use

| Scenario | Use? | Reason |
|----------|------|--------|
| <scenario> | ✓ | <reason> |
| <scenario> | ✗ | <reason> |

## 5. Comparison with Alternatives

| Dimension | This Approach | Alternative A | Alternative B |
|-----------|--------------|---------------|---------------|
| Pros | <this-approach> | <alternative-a> | <alternative-b> |
| Cons | <this-approach> | <alternative-a> | <alternative-b> |
| Best for | <this-approach> | <alternative-a> | <alternative-b> |

## 6. Minimal Example
<Runnable or annotated code/config that demonstrates the concept.
Mark as "simplified example" if not production-ready.>

## 7. Common Misconceptions
<List pitfalls readers frequently fall into.>

## 8. Further Reading
<Official docs, seminal blog posts, related internal docs.>
````

---

## Reference Document

Use when the reader's goal is **"look up a parameter"**.

````markdown
---
title: <Document Title>
owner: <team or person>
status: draft            # draft | active | needs-update | deprecated
last_updated: YYYY-MM-DD # must be a real calendar date
review_cadence: quarterly  # parameters change with releases
applicable_versions: <e.g. API v2>
---

# <Noun Phrase, e.g. "Order API Parameter Reference">

## 1. Overview
<One paragraph: what this reference covers, target audience, applicable versions.>

## 2. Data Dictionary / Parameter Table

| Field | Type | Required | Default | Description | Since |
|-------|------|----------|---------|-------------|-------|
| <field> | <type> | <yes/no> | <default> | <constraint> | <version> |

## 3. Example Request and Response

**Request**
```http
POST /api/v1/orders HTTP/1.1
Content-Type: application/json

{
  "item_id": "abc-123",
  "quantity": 2
}
```

**Response (success)**
```json
{
  "order_id": "ord-456",
  "status": "created"
}
```

**Response (error)**
```json
{
  "code": "INSUFFICIENT_STOCK",
  "message": "Requested quantity exceeds available stock"
}
```

## 4. Error Codes

| Code | HTTP Status | Trigger Condition | Recommended Action |
|------|-------------|-------------------|-------------------|
| <error-code> | <http> | <trigger> | <action> |

## 5. Compatibility and Version Differences

| Version | Change | Migration Notes |
|---------|--------|-----------------|
| <version> | <change> | <migration> |

## 6. Changelog

| Date | Change | Author |
|------|--------|--------|
| <date> | <change> | <author> |
````

---

## Troubleshooting Document

Use when the reader's goal is **"diagnose and fix a failure"**.

````markdown
---
title: <Document Title>
owner: <team or person>
status: draft            # draft | active | needs-update | deprecated
last_updated: YYYY-MM-DD # must be a real calendar date
review_cadence: monthly  # incident procedures drift fastest
---

# <Failure Symptom, e.g. "Order API 504 Timeouts">

## Summary
- Symptom:
- Impact:
- Environment:
- Root cause: <with evidence — logs, metrics, traces>

## Prerequisites
- Access: <dashboards, hosts and roles the responder needs>
- Tools: <CLIs, with versions where behaviour differs>

## Resolution Steps
1. Step (command + expected output + verification level V1/V2/V3)
2. ...

## Verification
- Command:
- Pass criteria:

## Prevention
- Monitoring:
- Alert threshold: <metric, threshold and duration, e.g. p99 > 800 ms for 5 min>
- Process improvement:

## Maintenance
- Update when: <the alert, the resolution commands or the service topology change>
````

**Quality bar**: every troubleshooting doc must have evidence for the root cause (not "might be X"). Resolution steps must be executable with expected output. Prevention must include at least one monitoring item.

---

## Design Document (RFC / ADR)

Use when the reader's goal is **"record a decision"**.

````markdown
---
title: <Document Title>
owner: <team or person>
status: draft            # draft | active | needs-update | deprecated
last_updated: YYYY-MM-DD # must be a real calendar date
review_cadence: biannually  # a decision record changes when it is superseded
---

# <RFC/ADR Number>: <Title>

## Decision Record
<!-- Frontmatter `status` is the DOCUMENT lifecycle (draft|active|needs-update|deprecated).
     `decision_status` below is the DECISION lifecycle — a different axis: an Accepted
     decision can live in a needs-update document. Keep them distinct. -->
- Author:
- decision_status: Proposed / Accepted / Rejected / Superseded
- decision_date:
- Decision deadline:

## 1. Background and Problem

## 2. Goals and Non-Goals
**Goals**
-

**Non-Goals (explicitly out of scope)**
-

## 3. Alternatives Comparison

| Dimension    | Option A | Option B |
|-------------|----------|----------|
| Core approach | <option-a> | <option-b> |
| Complexity | <option-a> | <option-b> |
| Performance | <option-a> | <option-b> |
| Ops cost | <option-a> | <option-b> |
| Risk | <option-a> | <option-b> |

## 4. Decision
Chosen: Option <X>.

**Why chosen**:

**Why not Option <Y>**:

## 5. Detailed Design
### 5.1 Interface
### 5.2 Data Model
### 5.3 Key Flows

## 6. Risks and Mitigations

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|

## 7. Milestones

| Milestone | Date | Acceptance Criteria |
|-----------|------|---------------------|

## 8. Open Questions

| Question | Owner | Deadline |
|----------|-------|----------|
````

**Design doc essentials**:
- Alternatives comparison is the soul — writing "we chose X" without explaining why Y was rejected has no value.
- Non-goals are as important as goals — they prevent scope creep and tell reviewers what questions are out of scope.
- Status must be maintained — when superseded, add `Superseded by: <link>` to prevent future misuse.
- ADR is the lightweight variant: Title → Background → Decision → Consequences. Use when full RFC is overkill.
