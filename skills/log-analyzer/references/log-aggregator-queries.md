# Log Aggregator Query Templates

When logs live in an aggregator instead of files, the choice of query language matters as much as the analysis. Wrong query → wrong window → wrong conclusion.

Always state the **query string and time bounds** in the report so others can re-run.

These queries cannot be executed in this skill's test suite (each needs a running
service). They were checked against each product's documentation on 2026-12-05;
`scripts/tests/test_reference_recipes.py` pins the classes of mistake that silently
return wrong or empty results (`logcli` without `--limit`, LogQL metric queries
without an `__error__` filter, Elasticsearch `term` on an analysed field).

## Contents

- [Loki / Grafana (LogQL)](#loki--grafana-logql)
- [Elasticsearch / OpenSearch (KQL, DQL or Query DSL)](#elasticsearch--opensearch-kql-dql-or-query-dsl)
- [Datadog (Logs Search)](#datadog-logs-search)
- [CloudWatch Logs Insights](#cloudwatch-logs-insights)
- [Splunk (SPL)](#splunk-spl)
- [Cross-Aggregator Concepts to Always State](#cross-aggregator-concepts-to-always-state)
- [Sampling, Rollups, and the Truth-in-Logs Problem](#sampling-rollups-and-the-truth-in-logs-problem)
- [Cost-Conscious Querying](#cost-conscious-querying)

## Loki / Grafana (LogQL)

Loki separates **stream selectors** (label-based, fast) from **filters** (line-content). Always start with the smallest stream selector that scopes correctly, then filter.

```logql
# Errors from one service in the window
{app="checkout-svc", env="prod"} |= "level=error"

# JSON: parse then filter
{app="checkout-svc"} | json | level="ERROR"

# By trace_id (no service needed). Line-filter on the ID BEFORE parsing: the
# documented order is selector -> line filter -> parser -> label filter
{env="prod"} |= "4bf92f3577b34da6a3ce929d0e0e4736" | json | trace_id="4bf92f3577b34da6a3ce929d0e0e4736"

# Rate over time — feed into a graph or alert
sum by (path) (rate({app="checkout-svc"} | json | __error__="" | level="ERROR" [5m]))

# Error ratio over parseable log lines
sum(rate({app="checkout-svc"} | json | __error__="" | level="ERROR" [5m]))
  /
sum(rate({app="checkout-svc"} | json | __error__="" [5m]))
```

Tips:
- **`| __error__=""` is not optional in a metric query.** A line that `| json` cannot
  parse (a panic trace, a startup banner) is kept with an `__error__` label, and
  *"Metric queries cannot contain errors, in case errors are found during execution,
  Loki will return an error"* (LogQL query reference, *Pipeline Errors*). Without the
  filter, one non-JSON line in the window fails the whole ratio.
- The ratio above is error **log lines** over parseable log lines, not a request error
  rate. A request counter from metrics is the better denominator when it exists
  (`log-statistical-methods.md`).
- A stream selector needs at least one matcher that cannot match the empty string:
  `{}` and `{namespace=""}` are rejected, `{app=~".+"}` is accepted.
- `|~ ".*"` matches every line and therefore filters nothing; what a query costs is
  decided by the stream selector, so narrow that instead.
- Multi-tenant Loki selects the tenant with the `X-Scope-OrgID` header (`logcli
  --org-id`), not with a label.
- Do not expect `trace_id` to be a label (unbounded cardinality is why it is not one);
  line-filter for it as above.
- **A log query returns at most `limit` lines** — HTTP API default 100, `logcli` 30,
  server cap `max_entries_limit_per_query` (default 5000). A result count equal to one
  of these is a truncated result, not a quota drop.

## Elasticsearch / OpenSearch (KQL, DQL or Query DSL)

KQL in Kibana Discover (OpenSearch Dashboards calls its equivalent DQL; the syntax
below is valid in both):
```
service: "checkout-svc" and level: "ERROR" and @timestamp >= "2026-04-28T08:00:00Z"
```

The time picker (Kibana default: last 15 minutes) applies **as well as** the range in
the query — widen it to the window, or the query returns nothing outside it.

By trace ID:
```
trace_id: "4bf92f3577b34da6a3ce929d0e0e4736"
```

Query DSL (programmatic):
```json
{
  "query": {
    "bool": {
      "filter": [
        { "term":  { "service.keyword": "checkout-svc" } },
        { "term":  { "level.keyword":   "ERROR" } },
        { "range": { "@timestamp": { "gte": "2026-04-28T08:00:00Z", "lt": "2026-04-28T09:00:00Z" } } }
      ]
    }
  },
  "size": 0,
  "aggs": {
    "by_msg": { "terms": { "field": "msg.keyword", "size": 20 } }
  }
}
```

Tips:
- **`term` does not analyse its input, so it only works on `keyword` fields.** Under
  the default dynamic mapping every string is a `text` field (lower-cased, split into
  tokens) with a `.keyword` sub-field; `term` on `service` or `level` compares
  `"ERROR"` against the token `error` and matches nothing. Use the `.keyword`
  sub-field, or the mapping's own keyword fields (ECS declares `service.name` and
  `log.level` as `keyword`). Use `match` only when you want analysis.
- `.keyword` sub-fields default to `ignore_above: 256`: a message longer than 256
  characters is not indexed there and is **silently absent** from a `terms` top-N.
- `terms` counts are approximate across shards (`doc_count_error_upper_bound` in the
  response); raise `shard_size` before quoting a close ranking.
- Always pin a time range — the index can be huge.

## Datadog (Logs Search)

```
service:checkout-svc env:prod status:error @http.url_details.path:/v1/checkout
```

`@http.url` holds the full URL including the (obfuscated) query string, so an exact
match on a bare path misses; the parsed path is `@http.url_details.path`.

By trace:
```
trace_id:4bf92f3577b34da6a3ce929d0e0e4736
```

`trace_id` is a reserved attribute and is searched **without** `@`. It is populated
only when the service injects trace IDs into its logs and a Trace ID remapper maps
them; Datadog-SDK pipelines may store the ID in decimal, so a 32-hex W3C ID can fail
to match a correctly correlated log.

For "is this a spike?" group by `status` in Log Analytics over the window, then run the
same query over an equal-length baseline window and compare the two.

## CloudWatch Logs Insights

```
fields @timestamp, @message, level, msg, trace_id
| filter level = "ERROR"
| filter @logStream like /checkout-svc/
| sort @timestamp desc
| limit 100
```

Aggregate by message:
```
fields @timestamp, msg
| filter level = "ERROR"
| stats count(*) as n by msg
| sort n desc
| limit 20
```

Tips:
- One query can name up to 50 log groups (or select them by prefix, or all log
  groups). Every query is billed per GB scanned; there is no separate cross-group fee.
- The queries above are in Logs Insights QL, the default; CloudWatch also accepts
  OpenSearch PPL and SQL.
- **`| limit N` truncates; it does not sample** and does not reduce the data scanned.
  After `sort @timestamp desc` it returns the newest N rows — a biased slice of a long
  window. Without `limit`, results stop at 10,000 rows. For long windows aggregate with
  `stats`, and record any truncation as `Coverage: partial`.

## Splunk (SPL)

```
index=prod sourcetype=checkout-svc level=ERROR earliest=-1h@h latest=@h
| stats count by msg
| sort -count
```

By trace (`sort 0` keeps every event; plain `sort` stops at 10,000):
```
index=prod trace_id="4bf92f3577b34da6a3ce929d0e0e4736"
| sort 0 _time
```

Tips:
- Always pin `earliest=` / `latest=` in the search string. The Search & Reporting UI
  defaults to *Last 24 hours*, but REST API and CLI searches default to **all time**.
- `earliest=-1h@h latest=@h` is the previous whole clock hour, not the last 60
  minutes; say which one the report used.
- `stats count by ...` is the right primitive for "top-N by some field".

## Cross-Aggregator Concepts to Always State

When the report quotes an aggregator query, include all four:

1. **Aggregator + index/dataset**: `Loki / prod`, `Elasticsearch index logs-*`, `Datadog`.
2. **Time bounds**: absolute UTC, not "last hour". Aggregator UI defaults shift; absolute times are reproducible.
3. **The query itself**: literal, copy-pasteable.
4. **Result count**: hits, log volume scanned, sampling rate (if any), and whether the count equals a result limit.

Without these, "the aggregator showed errors" is not auditable.

## Sampling, Rollups, and the Truth-in-Logs Problem

What you can search is not always what was emitted:

- **Index exclusion / sampling** (Datadog index exclusion filters) — excluded logs are
  not searchable, but still flow to Live Tail, archives and log-based metrics. A
  log-based metric therefore counts 100% of ingested logs: use it for the true count.
- **Result limits** — see each section above (Loki 30/100/5000 lines, CloudWatch 10,000
  rows, Splunk `sort` 10,000). The most common "round number" in an investigation.
- **Retention** — an index whose ILM delete phase has run, or a Loki retention period,
  removes the start of a long window. (Elasticsearch *downsampling* applies to
  time-series data streams, not to log indices.)
- **Quotas** — Datadog's daily quota stops *indexing* (Live Tail, archives and metrics
  continue, and an event is emitted when it trips). Loki answers an over-limit push
  with HTTP 429 and the client retries; lines are lost only when the client gives up.

Before building a hypothesis on aggregator counts, check:

```bash
# Loki: does the count equal a limit (logcli 30, API 100, server 5000)? Raise it and re-run.
# Loki ingest: the shipping client's dropped-entry counters and 429s on push.
# Datadog: Logs > Configuration > Indexes for exclusion filters, and daily-quota events.
# Elasticsearch: the index's ILM delete phase (retention).
```

State sampling explicitly in `Execution Status: Coverage`. "I got 10000 ERROR lines" is meaningless if 90% were excluded or the query stopped at a limit.

## Cost-Conscious Querying

Aggregator queries cost money or quota. For each investigation:

- Build the **smallest selector that bounds correctly** (service + env + time).
- Loki: selector → line filter (`|=`) → parser → label filter, in that order. Elasticsearch
  / Splunk: indexed fields (`service`, `level`) before free text (`msg`).
- For repeated queries during an investigation, pipe the result straight into the
  pivot rather than caching it to a file — the aggregator query is the expensive
  part, and shell redirection is forbidden by §Command Safety Contract. `--output=jsonl`
  wraps each entry as `{"timestamp", "line", "labels"}` with the log body as the
  **string** in `line`, so parse it before filtering; `--limit=0` lifts the default
  of 30 entries:
  <!-- recipe: logcli-jq -->
  ```bash
  logcli query '{app="checkout-svc"} |= "ERROR"' --since=1h --limit=0 --output=jsonl \
    | jq -c '.line | fromjson? | select(.path=="/v1/checkout")'
  ```
  If a genuinely repeated re-pivot makes a local copy worth it, ask the user to
  run the query and save it themselves; do not issue a redirect yourself.
