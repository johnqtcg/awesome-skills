# Interaction Shapes: Bulk, Long-Running Operations, Webhooks

A plain CRUD checklist says nothing about endpoints that act on many resources at once, finish
later, or call the consumer back. Those shapes fail in their own ways, and most of the failures
are silent: a 200 that hides three failed elements, a poll loop with no end, a webhook the
consumer cannot tell is genuine.

Nature tags follow §2.1 of the SKILL.md: **[P]** invariant, **[D]** convention, **[C]** policy.
This file backs item 17, which is report-only: it surfaces undocumented shapes in §9.9 and
feeds no scorecard item. Where a shape touches a scored rule, the rule's own item decides.

---

## 1. Bulk operations [D]

The contract answers five questions. Any consistent answer is a PASS; silence is what to report.

| Question | What to state |
|----------|---------------|
| Atomicity | All-or-nothing, or per-element? An all-or-nothing request has one status for the whole call; a per-element one reports every outcome |
| Result shape | One result per element, **in request order**, each with its own status and — on failure — the standard error object, so a client switches on the same discriminator as for a single-element call |
| Whole-request status | `200` with a per-element array is the common choice. `207 Multi-Status` (a WebDAV status, RFC 4918) is the HTTP-native one. Either is fine if stated |
| Size cap | Maximum element count and body size, enforced server-side and documented — the same reasoning as the `limit` cap in item 11 |
| Retry | A retried bulk request must not re-apply the elements that already succeeded: a per-element natural key, or one `Idempotency-Key` on the request (item 8) |

Two rules are not optional:

- **Authorize every element** (item 6). `DELETE /users?ids=1,2,3` that checks only the first ID is a
  full bypass, and it passes every test that sends one ID.
- **Never report overall success when an element failed.** `200 {"success": true}` over a result
  where 3 of 50 elements failed breaks error transport integrity (item 3) as surely as a 200 on a
  single failure.

```
WRONG: POST /orders/bulk-cancel → 200 {"success": true}          (3 of 50 failed)
RIGHT: POST /orders/bulk-cancel → 200 {"results": [
         {"id": "o1", "status": 200},
         {"id": "o2", "status": 404, "error": {"code": "not_found"}}, ... ]}
```

---

## 2. Long-running operations [D]

An operation that outlives a request becomes a resource of its own.

- **Accept, then point at a monitor.** `202 Accepted` with a `Location` for the status resource.
  RFC 9110 §15.3.3 says the response "ought to" point to a status monitor — a missing monitor is a
  usability defect, not a protocol violation, which is how the status table in the SKILL.md
  treats it.
- **Define the status resource.** States (for example `pending`, `running`, `succeeded`, `failed`,
  `cancelled`), with terminal states final. On success it links to the result or carries it; on
  failure it carries the standard error object — never a bare `"failed"`.
- **Say how to poll.** A minimum interval, and `Retry-After` on the status response as a hint. A
  client with no guidance polls as fast as it can.
- **Define cancel.** `DELETE` on the monitor or `POST …/cancel`; state whether cancel is
  best-effort, and that cancelling a finished operation answers `409`.
- **Define retention.** How long status and result stay readable, and what follows: `404` or
  `410` (a [D] choice).
- **The monitor is a resource reached by ID**, so item 6 applies to it. An unguessable URL is not
  authorization — monitor URLs leak through logs and referrers like any other.
- **The request that starts the operation is a mutation**, so item 8 applies. It often carries
  T3 (an irreversible external side effect) and then retry safety is binding.

```
WRONG: POST /reports/export → 200 (after 90 s)  — the client or a proxy times out and retries,
                                                    starting a second export
RIGHT: POST /reports/export → 202 Location: /report-exports/42
       GET  /report-exports/42 → 200 {"state": "running"} → … → {"state": "succeeded", "result": "/files/9"}
```

---

## 3. Webhooks — the API calls the consumer [D]

The roles reverse: the consumer is the server, and **you** are the untrusted caller.

- **Delivery is at-least-once.** A consumer that cannot dedupe is wrong by design, so every event
  carries a stable `id`, a type, and an occurred-at timestamp. State plainly that ordering is not
  guaranteed unless it is.
- **Sign the raw bytes.** Use a per-consumer secret (an HMAC is the common choice), include a
  timestamp in the signed material, and have the consumer reject deliveries older than a stated
  tolerance — without it a captured delivery replays forever. On retry, resend the **stored bytes**:
  re-serializing each attempt can change the byte sequence and break verification (see the
  field-order discussion in `compatibility-rules.md`; a signature is exactly its "byte-exact
  artifact" case).
- **State the retry contract.** What counts as success (any `2xx`), the retry schedule, how long
  retries continue, and what happens at give-up — endpoint disabled, owner notified, event kept
  for manual redelivery.
- **Tell the consumer to acknowledge fast.** Return `2xx` first, process afterwards. A consumer
  that works before answering turns its own slowness into your retry storm.
- **Support secret rotation.** Accept two secrets for an overlap window, or rotation becomes an
  outage.
- **Treat the target URL as untrusted input.** If consumers register their own URLs, your
  delivery worker is a request-forgery primitive: block loopback, private and link-local
  destinations, and re-check after redirects.
- **A payload crosses a trust boundary.** Put in an event only what every subscriber of that
  event type may see; a thin event plus an authorized fetch is the safer default (items 5, 6).

```
WRONG: POST https://consumer.example/hooks  {"order": {...}}   — no id, no signature, no schedule
RIGHT: POST https://consumer.example/hooks
       X-Signature: t=1760000000,v1=<hmac over "t.raw-body">
       {"id": "evt_8f3", "type": "order.paid", "occurred_at": "2026-12-10T09:41:00Z", "data": {...}}
```

---

## 4. Review questions

| Shape | Ask |
|-------|-----|
| Bulk | Is atomicity stated? Is there one result per element, in order? Is every element authorized? Is there a size cap? Can a retry re-apply a success? |
| Long-running | Does the start request return a monitor? Are states and terminal states defined? Is polling guided, cancel defined, retention stated? Is the monitor authorized like any resource? |
| Webhook | Can a consumer dedupe (event ID)? Can it verify authenticity and freshness? Are the retry and give-up rules written? Is the target URL validated? |

An undocumented shape goes to §9.9 as a [D] finding — a missing answer, not a wrong one.
