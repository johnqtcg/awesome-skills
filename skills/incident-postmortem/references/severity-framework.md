# Severity Framework

## Table of Contents
1. Severity Levels
2. Impact Quantification
3. SLO Budget Mapping
4. Escalation Matrix
5. Post-mortem Requirements by Severity

---

## 1 Severity Levels

> **Precedence: the user's organization policy first.** Every threshold in this file
> is a **default** for teams that have no written incident policy. The minute counts,
> dollar figures, SLO percentages, and notification deadlines below are calibrated to
> a mid-size SaaS with a 99.9% availability target. They are wrong — sometimes
> dangerously wrong — for regulated healthcare, payments, safety-critical systems, or
> a two-person startup. If the organization defines its own severity ladder,
> escalation matrix, or post-mortem deadlines, use those and state which policy was
> applied. Ask for the local standard whenever severity drives a deadline, a
> notification, or an executive escalation; do not silently apply these numbers to a
> regulated environment.

### Decision Tree

```
Is there data loss or a security breach?
├─ YES → SEV-1
└─ NO
   Is there a complete customer-facing outage?
   ├─ YES, > 30 min → SEV-1
   ├─ YES, ≤ 30 min → SEV-2
   └─ NO (degraded, not down)
      Is there significant customer-facing degradation?
      ├─ YES, > 15 min → SEV-2
      ├─ YES, ≤ 15 min → SEV-3
      └─ NO (internal only)
         Was there actual impact?
         ├─ YES → SEV-3
         └─ NO (near-miss) → SEV-4
```

Then raise the result to the highest level any other criterion reaches: SLO burn (§3)
or revenue (> $10K, or a regulatory notification, is SEV-1). The bounds are `>` and `≤`
so that every duration lands on exactly one level — `< 30` and `> 30` together left an
incident of exactly 30 minutes unclassified, and SKILL.md once put the SEV-3 bound at
5 minutes while this tree said 15.

### Severity Definitions

| Level | Name | Customer Impact | Duration | SLO Budget | Examples |
|-------|------|-----------------|----------|------------|---------|
| SEV-1 | Critical | Total outage or data loss | outage > 30 min | > 100% monthly | Payment API down, data breach, DB corruption |
| SEV-2 | Major | Outage or significant degradation | outage ≤ 30 min, or degraded > 15 min | 10–100% monthly | Elevated errors, partial outage, feature broken |
| SEV-3 | Minor | Limited or internal-only impact | degraded ≤ 15 min | < 10% monthly | Brief spike, single endpoint, quick self-heal |
| SEV-4 | Info | None (near-miss) | N/A | None | Caught by monitoring, prevented by automation |

---

## 2 Impact Quantification

### Metrics to Capture

| Metric | How to Measure | Example |
|--------|---------------|---------|
| Duration | TRIGGER to RECOVERY timestamps | 47 minutes |
| Affected users | Unique user IDs in error logs | ~12,000 users |
| Failed requests | 5xx count during incident window | 34,521 requests |
| Error rate | Failed / total during window | 15.2% |
| Revenue impact | Failed transactions × avg value | ~$48,000 |
| SLO budget consumed | Failed requests ÷ failures the SLO allows per month (request-based SLI) | 16.5% of monthly |

### Impact Statement Template

```markdown
## Impact Assessment

| Metric | Value |
|--------|-------|
| Duration | 47 minutes (14:23 - 15:10 UTC) |
| Affected users | ~12,000 (out of ~80,000 active) |
| Failed requests | 34,521 (15.2% error rate) |
| Revenue impact | ~$48,000 estimated |
| SLO budget consumed | 16.5% of March budget (request-based SLI, 99.9% target) |
| Data loss | None confirmed |
| Regions affected | US-East, EU-West |
| Regions unaffected | AP-Southeast |
```

### When Data Is Unavailable

Mark gaps explicitly:
```
| Revenue impact | UNKNOWN — no transaction value tracking |
| Affected users | ESTIMATED ~12,000 — based on error log sampling |
```

Never fabricate impact numbers. "Unknown" is better than a guess.

---

## 3 SLO Budget Mapping

### Monthly Error Budget Calculation

```
Monthly minutes = 30 days × 24 hours × 60 min = 43,200 minutes

SLO 99.9%  → Error budget: 43.2 min/month
SLO 99.95% → Error budget: 21.6 min/month
SLO 99.99% → Error budget: 4.32 min/month
```

**Which SLI?** Burn is only defined once the SLI is.
- **Request-based** (failed ÷ total requests): a degraded minute costs its error rate.
  47 minutes at 15.2% errors costs 0.152 × 47 ≈ 7.14 budget-minutes, assuming steady
  traffic — the same figure as failed requests ÷ the failures the month allows.
- **Bad minutes** (a minute is bad when the error rate crosses a threshold): every
  degraded minute costs a full budget-minute, so the same incident costs 47.

The two can put one incident in different severities. Say which one the number uses.

### Budget Impact Table

| SLO Target | Monthly Budget | 47 min of complete outage | 47 min at 15.2% errors, request-based |
|------------|---------------|---------------------------|---------------------------------------|
| 99.9% | 43.2 min | 109% (budget exceeded) | 16.5% |
| 99.95% | 21.6 min | 218% (budget blown) | 33.1% |
| 99.99% | 4.32 min | 1088% (catastrophic) | 165% (budget exceeded) |

A complete outage fails every request, so for that column the two SLIs agree; for the
degraded incident counted as bad minutes, use the outage column.

### Severity Escalation by Budget

- Budget consumed < 10% → SEV-3
- Budget consumed 10–100% → SEV-2
- Budget consumed > 100% → SEV-1

### Worked Classification

The incident in §2, criterion by criterion — the highest level decides:

| Criterion | Value | Level |
|-----------|-------|-------|
| Impact | degraded, not down, for 47 min (> 15) | SEV-2 |
| SLO burn, request-based | 16.5% | SEV-2 |
| SLO burn, bad minutes | 109% | SEV-1 |
| Revenue | ~$48,000 (> $10K) | SEV-1 |

With the revenue known it is SEV-1 under either SLI. The template's worked example
(`postmortem-template.md`) has no transaction-value tracking, so its revenue is UNKNOWN;
on a request-based SLI it is SEV-2, and the unknown revenue goes under Uncovered Risks
because it could raise the level.

---

## 4 Escalation Matrix

### Who Needs to Know

| Severity | Engineering | Management | Executive | Customer | Legal |
|----------|------------|------------|-----------|----------|-------|
| SEV-1 | Immediate | Immediate | Within 1h | Within 2h | If data | 
| SEV-2 | Immediate | Within 1h | Daily | If asked | No |
| SEV-3 | Within 1h | Weekly | No | No | No |
| SEV-4 | Async | No | No | No | No |

### Communication Cadence During Incident

| Severity | Internal Updates | Customer Updates |
|----------|-----------------|-----------------|
| SEV-1 | Every 15 min | Every 30 min on status page |
| SEV-2 | Every 30 min | Hourly if customer-facing |
| SEV-3 | At resolution | Not required |

---

## 5 Post-mortem Requirements by Severity

### SEV-1 Requirements

| Requirement | Deadline | Mandatory |
|-------------|----------|-----------|
| Incident channel created | During incident | Yes |
| Initial post-mortem draft | Within 24 hours | Yes |
| Full post-mortem with RCA | Within 72 hours | Yes |
| Action items filed in tracker | Within 48 hours | Yes |
| Review meeting held | Within 1 week | Yes |
| Executive summary distributed | Within 48 hours | Yes |
| Action items completed | Track weekly | Yes |
| Post-mortem depth | Deep | Yes |

### SEV-2 Requirements

| Requirement | Deadline | Mandatory |
|-------------|----------|-----------|
| Post-mortem draft | Within 48 hours | Yes |
| Full post-mortem with RCA | Within 1 week | Yes |
| Action items filed | Within 1 week | Yes |
| Review meeting | Within 2 weeks | Yes |
| Post-mortem depth | Standard | Yes |

### SEV-3 Requirements

| Requirement | Deadline | Mandatory |
|-------------|----------|-----------|
| Brief post-mortem | Within 1 week | Yes |
| Action items filed | Within 1 week | Recommended |
| Team retrospective | Next sprint | Recommended |
| Post-mortem depth | Quick | Minimum |

### SEV-4 Requirements

| Requirement | Deadline | Mandatory |
|-------------|----------|-----------|
| Brief write-up | Within 1 week | Recommended |
| No formal post-mortem | N/A | N/A |