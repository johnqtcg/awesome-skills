# Example Output

A complete `Strict`-mode report from a real-shaped investigation. Use this as a formatting reference. Identifiers and timestamps are fabricated.

---

# Log Analysis — Checkout 502 Spike

### Analysis Mode
- `Strict`
- Customers receive 502s, which makes this a customer-visible outage; two services and one hour alone would be `Standard`.

### Window & Source
- `Window: 2026-04-28T08:00:00Z → 2026-04-28T09:00:00Z`
- `Source:` `kubectl logs -n prod -l app=checkout-svc --since-time=2026-04-28T07:00:00Z --tail=-1` (15 pods) + `kubectl logs -n prod -l app=inventory-svc --since-time=2026-04-28T07:00:00Z --tail=-1` (8 pods). The hour before the window is the baseline.
- `Coverage: partial — the request path continues into the api-gateway and the change origin into the deploy event log, neither of which was scanned. Coverage is judged against the incident, not against the sources chosen.`
- `Format: slog JSON (both services)`

### Executive Summary
From 08:14:31 to the end of the window, 412 of 9,870 checkout requests (4.2%) failed because `inventory-svc` did not answer `Reserve` within the 3-second deadline — Confirmed, both services were scanned. Deploy `inventory-svc:v823` is the leading suspect, but only as `Hypothesis — needs corroboration`: its time comes from a deployer-bot message, which is **not** a scanned source. The failing lines also carry customers' bearer tokens, which have to be revoked (LOG-002). Origin breakdown: 3 confirmed / 1 hypothesis / 2 needs corroboration.

### Findings

#### [High] Cause: inventory-svc gRPC deadlines on `Reserve` from 08:14:31
- **ID:** `LOG-001`
- **Confidence:** `Confirmed`
- **Category:** `availability`
- **Location:** `inventory-svc` pods, slog field `caller="reserveStock.go:142"`, first occurrence `2026-04-28T08:14:31.047Z`
- **Evidence:** the first cause line, and the symptom line it produces 5 ms later (both as `redact_log.py write --json` emits them; it keeps the correlation IDs, so the reader can re-walk the trace):
  ```
  {"time":"2026-04-28T08:14:31.047Z","level":"ERROR","msg":"reserveStock deadline","caller":"reserveStock.go:142","grpc_method":"/Inventory/Reserve","duration_ms":2998,"trace_id":"4bf92f3577b34da6a3ce929d0e0e4736","request_id":"req-7c41e0a9","tenant_id":"t-118","peer":"checkout-svc"}
  {"time":"2026-04-28T08:14:31.052Z","level":"ERROR","msg":"upstream timeout","upstream":"inventory-svc","status":503,"duration_ms":3010,"trace_id":"4bf92f3577b34da6a3ce929d0e0e4736","request_id":"req-7c41e0a9","user_id":"u-20417","tenant_id":"t-118","authorization":"***REDACTED***","user_email":"a***@example.com"}
  ```
- **Inference:** the same 412 distinct `request_id`s hit the deadline in `inventory-svc` and fail in `checkout-svc`. The handler starts 2 ms after the call and runs until the deadline, so the time is lost inside inventory-svc, not on the way to it. The 30 lines before the first deadline show only successful calls. A deployer-bot message reports `inventory-svc:v823` at `08:14:18`, 13 seconds before the first deadline, but the deploy event log was **not** among the scanned sources, so that link is corroboration-pending, not observed here.
- **Causation chain** (caused-by graph, symptom first):
  ```
  502 at the api-gateway                                     out of scope — user-reported
  └─ caused by: checkout-svc "upstream timeout" → 503        observed
     └─ caused by: inventory-svc "reserveStock deadline"     observed, cause cluster
        └─ caused by: concurrency limit lowered in v823      hypothesis — needs corroboration: deploy diff
  ```
- **Cascade summary** (one cause finding, symptoms folded in per `log-cascade-analysis.md`):

  | Cluster | Service | Lines | Distinct request_id | Role |
  |---|---|---|---|---|
  | Cause | inventory-svc | 412 | 412 | `Reserve` deadline — specific error class, step-shaped onset |
  | Symptom | checkout-svc | 412 | 412 | `upstream timeout` → 503; rate proportional to RPS |

  The checkout-svc 503 storm is **not** reported as a separate finding: it is the
  symptom cluster of this cause. Counting it separately would double-count the
  same incident and inflate severity. It reappears in Suppressed Items.
- **Refuter:** if pod CPU / memory / GC pause metrics also stepped at 08:14:31, the limit hypothesis is weakened — could be a different resource exhaustion. If checkout-svc logs `upstream timeout` after the `Reserve` deadlines have stopped, the symptom cluster has a cause of its own and must be re-opened as its own finding.
- **Recommendation:** roll back `inventory-svc:v823`; capture pod metrics for the window; look for a changed concurrency limit in the deploy diff.

#### [High] Security: checkout-svc writes customers' bearer tokens to its log
- **ID:** `LOG-002`
- **Confidence:** `Confirmed`
- **Category:** `security`
- **Location:** `kubectl logs -n prod -l app=checkout-svc --since-time=2026-04-28T07:00:00Z --tail=-1` @ `2026-04-28T07:00:00Z → 09:00:00Z`, field `authorization` of every `upstream timeout` line (412 in the window, 1 in the baseline hour)
- **Evidence:** the line of the second failed request. The redactor masked the token; the report states where it is and never what it is:
  ```
  {"time":"2026-04-28T08:14:31.216Z","level":"ERROR","msg":"upstream timeout","upstream":"inventory-svc","status":503,"duration_ms":3009,"trace_id":"a91c83d04e5b4f7f9c2b6d1e8a3f5072","request_id":"req-7c41e0d3","user_id":"u-88120","tenant_id":"t-042","authorization":"***REDACTED***","user_email":"c***@example.org"}
  ```
- **Inference:** every failed checkout leaves a usable credential in the log store, open to anyone who can read the logs. This is a finding at N=1: security is exempt from base-rate suppression.
- **Refuter:** the field holds a fixed placeholder and no token. The redactor masks it by name, so the redacted line cannot tell; count the distinct values in the raw log without printing them.
- **Recommendation:** revoke the tokens of the affected users; search the log store, its retention copies and message archives for the field; audit what the tokens were used for; stop logging `authorization` in checkout-svc and add a redaction rule for it.

#### [Medium] Observability: 14% of inventory-svc lines lack `trace_id`
- **ID:** `LOG-003`
- **Confidence:** `Confirmed` (the gap is counted directly in the scanned logs).
  The *explanation* — the reconciler starts its work without a span — is
  `Hypothesis — needs corroboration: reconciler source code`.
  Confidence attaches to each claim, not to the finding as a whole: a measured
  observation does not inherit the uncertainty of its proposed cause, and
  labelling the whole finding a hypothesis invites a reader to discount the
  measurement too.
- **Category:** `observability`
- **Location:** `kubectl logs -n prod -l app=inventory-svc --since-time=2026-04-28T07:00:00Z --tail=-1` @ `2026-04-28T08:00:00Z → 09:00:00Z`, field `trace_id`. *(The code that starts the reconciler is a lead for the fix, not a log source. Location must be where the evidence was read.)*
- **Evidence:** 1,011 of 7,234 inventory-svc lines (14%) carry an empty `trace_id`. Representative line:
  ```
  {"time":"2026-04-28T08:22:10.318Z","level":"INFO","msg":"stock reconciliation tick","trace_id":"","worker":"reconciler","batch":250}
  ```
- **Inference:** all 1,011 lines have a `worker` field and none has a `grpc_method`, so they come from background work, not from the `Reserve` handler. Not load-bearing today, but the next failure inside the reconciler cannot be traced.
- **Refuter:** a line with an empty `trace_id` and a `grpc_method`: then request paths are affected too, and this is a higher-severity finding.
- **Recommendation:** start a span for every reconciler run, so that its lines carry a `trace_id`.

### Timeline

Every row is marked `observed` (present in a scanned source) or `out of scope`
(known from elsewhere). Un-marked rows would read as evidence they are not.

| Time (UTC) | Service | Event | trace_id / request_id | Basis |
|---|---|---|---|---|
| 08:14:18.030 | deployer | `rollout inventory-svc v823 start` | n/a | **out of scope — deployer-bot message pasted by the user; deploy log not scanned** |
| 08:14:31.047 | inventory-svc | first `Reserve` deadline | 4bf92f35… / req-7c41e0a9 | observed |
| 08:14:31.052 | checkout-svc | first `upstream timeout` → 503 | 4bf92f35… / req-7c41e0a9 | observed |
| after 08:14:31.052 | api-gateway | `502` to client | 4bf92f35… / req-7c41e0a9 | **out of scope — gateway logs not scanned; inferred from checkout-svc 503 + user-reported 502** |
| 08:14:31.211 | inventory-svc | second `Reserve` deadline | a91c83d0… / req-7c41e0d3 | observed |
| 08:14:31.216 | checkout-svc | second `upstream timeout` → 503 | a91c83d0… / req-7c41e0d3 | observed |
| 08:59:58.604 | inventory-svc | last `Reserve` deadline in the window; about 9 per minute since the first, no recovery | various | observed |

### Correlation Map

Walked trace `4bf92f35…` across the two scanned services. Each row shows when an
operation **started**: the services log it when it ends, so the start is `time` minus
`duration_ms`. Gateway hops are reconstructed, not walked — the gateway was not in scope.

| Start (UTC) | Service | Operation | Status | Latency | Basis |
|---|---|---|---|---|---|
| before 08:14:28.042 | api-gateway | `POST /v1/checkout` | forwarded | unknown | **out of scope — inferred from the first checkout-svc line of the trace** |
| 08:14:28.042 | checkout-svc | `POST /v1/checkout` handler | 503 upstream timeout | 3010ms | observed |
| 08:14:28.042 | checkout-svc | `validate(order)` | OK | 4ms | observed |
| 08:14:28.047 | checkout-svc | `gRPC inventory.Reserve` | DeadlineExceeded | 3000ms | observed |
| 08:14:28.049 | inventory-svc | `Reserve` handler | deadline | 2998ms | observed |
| after 08:14:31.052 | api-gateway | response to client | 502 | unknown | **out of scope — user-reported; gateway logs not scanned** |

The other identifiers give the same picture:

- `request_id`: the 412 IDs with a `Reserve` deadline are the 412 IDs with an `upstream timeout`; none appears on one side only.
- `user_id` / `tenant_id`: the failures hit 398 users in 61 tenants. The largest tenant has 22 of the 412 failures (5.3%) and a similar share of all requests, so the cause is not tied to one customer.

### Root Cause Hypotheses

1. **Deploy v823 lowered a concurrency limit on inventory-svc** — Confidence: `Hypothesis — needs corroboration: deploy event log + deploy diff`.
   - Chain: 502 at the gateway → 503 in checkout-svc → `Reserve` handler waits until its deadline → fewer requests admitted per pod since v823.
   - Evidence: error onset 13s after a deployer-bot message, cluster restricted to inventory's `Reserve`, flat traffic (13,020 requests, 12,940 in the baseline hour), step-shaped onset (a step is more common with a deploy or config change than with exhaustion, which usually ramps — this supports the hypothesis, it does not establish it). The deploy timestamp itself is out of scope, so the 13-second gap cannot be verified from the scanned logs.
   - Refuter: pod CPU/mem also stepped at 08:14:31.
   - Next data: deploy event log; deploy diff for concurrency limits.
2. **inventory-svc runs out of database connections** — Confidence: `Hypothesis`.
   - Chain: as above up to the `Reserve` handler → handler waits for a free connection → slow query or connection leak.
   - Evidence: a handler that waits for a connection until its deadline writes the same line as LOG-001. Weaker than #1: a pool usually runs out gradually, and traffic did not grow.
   - Refuter: connections in use stay below the pool maximum after 08:14:31.
   - Next data: pool metrics and database wait events for the window.

### Recommendations

1. **Roll back inventory-svc to v822.** Owner: inventory team. Effort: S. Expected effect: **this is the test of hypothesis 1, not a guaranteed fix.** If the deploy is the trigger, `Reserve` deadlines should stop within a deploy cycle (~2–5 min); if they continue, hypothesis 1 is refuted and the cause is elsewhere — which is useful either way. Watch `Reserve` deadline rate, not just the checkout 502 rate, so the outcome is attributable.
2. **Revoke the logged tokens and stop logging them** (LOG-002). Owner: checkout team + security. Effort: M. Expected effect: a copy of the log no longer opens a customer session.
3. **Run smoke load against v823 in staging at production concurrency.** Owner: inventory team. Effort: M. Expected effect: confirm or refute concurrency-limit hypothesis before re-rolling.
4. **`→ monitoring-alerting`**: add SLO burn-rate alert on the `Reserve` deadline ratio in `inventory-svc`. Owner: inventory team. Effort: S. Expected effect: a page within minutes of the next step like this one.

### Suppressed Items
- **checkout-svc 503 storm (412 requests)** → symptom cluster of LOG-001, not an independent finding. Suppressed by cascade analysis, not by base rate. Re-open as its own finding if it continues after the `Reserve` deadlines have stopped.
- 87 lines of `level=WARN msg="retrying after transient error"` in checkout-svc → healthy retry path (each of these requests returned 200; the baseline hour has 84 such lines).
- 12 lines `level=INFO msg="leader elected"` in inventory-svc → not failure-related.
- *(Nothing suppressed here falls in the base-rate-exempt categories. The one security case in the window is LOG-002; no data-integrity, financial, or invariant-violation lines were present.)*

### Execution Status
- `Format`: slog JSON (both services)
- `Window`: `2026-04-28T08:00:00Z → 2026-04-28T09:00:00Z`
- `Files / queries scanned`: 2 streams, 23 pods × 2 hours (baseline included), 38 MB stream-piped
- `References loaded`: log-anti-patterns.md, log-analysis-quick-checklist.md, log-format-cheatsheet.md, log-correlation.md, log-statistical-methods.md, log-pii-redaction.md, log-cascade-analysis.md, log-tooling-commands.md, example-output.md
- `PII redaction applied`: yes — `redact_log.py write --json` over both streams, then `redact_log.py verify --json` on the redacted copies: clean. Categories: `json_key:authorization=413`, `email=413` (all from checkout-svc, baseline hour included). Internal-only report, so `user_id` / `tenant_id` kept for trace walking and blast radius (an external report would add `--mask-ip --redact-user-id` to **both** commands).
- `Statistical baseline`: `2026-04-28T07:00:00Z → 2026-04-28T08:00:00Z`, a known-good hour: 1 of 12,940 checkout requests failed (0.008%). In the window it is 412 of 13,020 (3.2%), all of them after the onset. Requests are counted as distinct `request_id`s in checkout-svc.
- `Correlation IDs present`: trace_id ✓ (gap: LOG-003), request_id ✓, span_id ✗, user_id ✓, tenant_id ✓
- `Gate outcomes`:
  - Gate 6 (Causation) — DEGRADE — deploy→outage link downgraded to `needs corroboration`; deploy event log not in scanned sources.
- `External tools run`: `kubectl logs` PASS, `jq` PASS, `redact_log.py` PASS, aggregator query Not run — no Loki/ELK/Datadog access in this environment
- `Permission prompts`: 2, one `redact_log.py write` per service; frequency counting done with `jq -rs 'group_by(...)'` rather than `sort | uniq -c`

### Open Questions
- Is there a deploy diff for `inventory-svc:v823`? Specifically concurrency limits and pool sizes.
- Are pod CPU/memory metrics available for 08:14:00–08:15:00? Either they will show a step (different cause) or they will not (consistent with the concurrency hypothesis).

### Residual Risk / Investigation Gaps
- Volume-cap overflow: none (3 findings, cap 15).
- Time-window gap: requests were still failing when the window ended; nothing after 09:00:00 was read.
- Coverage gap: deploy *event log* not consulted (only its possible effect is visible in the service logs); the deploy time comes from a deployer-bot message.
- Coverage gap: gateway logs not scoped — the gateway is shared with 7 other services; including it would 10× the volume but might surface upstream throttle behaviour.
- Coverage gap: `kubectl logs` returns only pods that still exist. If the rollout replaced inventory-svc pods, the lines of the old pods are missing.

### Hand-off Protocol
```
incident_id: TBD
impact_summary: 412 of 9,870 checkout requests (4.2%) failed from 2026-04-28T08:14:31Z to the end of the window, with no recovery
window_utc: 2026-04-28T08:00:00Z → 2026-04-28T09:00:00Z
affected_services: checkout-svc, inventory-svc, api-gateway (out of scope — user-reported 502s)
data_sources: kubectl logs -n prod -l app=checkout-svc --since-time=2026-04-28T07:00:00Z --tail=-1; kubectl logs -n prod -l app=inventory-svc --since-time=2026-04-28T07:00:00Z --tail=-1
top_findings: [LOG-001, LOG-002, LOG-003]
leading_hypothesis: inventory-svc deploy v823 lowered a concurrency limit; Reserve calls hit the 3-second deadline; checkout-svc answered 503 and the gateway 502. The deploy link is unverified — the deploy event log was not scanned.
blameless_framing: The inventory service began exceeding its Reserve deadline under normal production traffic, and the checkout path had no fallback for a slow dependency. A deploy is the leading suspected trigger but is NOT established from the scanned logs — do not write the mechanism as fact in the post-mortem until the deploy diff is read.
```

### Summary
Confirmed from the scanned logs: `inventory-svc` `Reserve` gRPC deadlines starting 08:14:31 are the cause cluster, the checkout 503 storm is their symptom cluster, and checkout-svc logs bearer tokens that have to be revoked. **Not** confirmed: that deploy `v823` caused the deadlines — the deploy timestamp came from outside the scanned sources, so that link and the concurrency-limit mechanism are both hypotheses. Next data: deploy event log + deploy diff + pod resource metrics for 08:14:00–08:15:00.
