# Log Format Cheatsheet

Detect the format **before** parsing. Picking the wrong tool (e.g., `grep` against JSON) hides fields you need and creates false confidence in negative results.

## Contents

- [Detection Rules of Thumb](#detection-rules-of-thumb)
- [Parsing Recipes](#parsing-recipes)
- [Mixed-Format Sources](#mixed-format-sources)
- [Performance Notes](#performance-notes)
- [When Format Detection Fails](#when-format-detection-fails)

## Detection Rules of Thumb

| Visual cue (first non-blank line) | Likely format | Notes |
|---|---|---|
| `{"time":"2026-…","level":"INFO",…}` | Go `slog` JSON | Stdlib `slog.NewJSONHandler` |
| `{"@timestamp":"2026-…","level":"info",…}` | Bunyan / pino / Logstash | Common in Node services |
| `{"level":"info","ts":1714291200.123,"caller":…,"msg":…}` | Go `zap` (production preset) | `ts` is an epoch **float** (`EpochTimeEncoder`); `caller` and `msg` are zap defaults |
| `<14>1 2026-04-28T08:14:00Z host kube-apiserver 1234 - - …` | RFC 5424 syslog | `<PRI>` then version `1`; severity is `PRI % 8` |
| `Apr 28 08:14:00 host kube-apiserver[1234]: …` | BSD / RFC 3164 syslog as written to disk | On the wire it starts `<PRI>`; rsyslog's default file format drops it, so the file has no severity |
| `2026-04-28T08:14:00.123Z INFO  com.acme.OrderSvc - …` | JVM (Logback / Log4j) | Level keyword + dash separator |
| `[2026-04-28 08:14:00,123] {dag.py:142} INFO - …` | Python (Airflow / stdlib) | `[level=...]` square brackets common |
| `time="2026-04-28T08:14:00Z" level=info msg=…` | Go `logrus` / Docker daemon | key=value pairs (`logfmt`) |
| Multi-line block starting `panic:` or `goroutine 1 [running]:` | Go panic / runtime stack | Aggregate as one record |
| Multi-line block starting `Traceback (most recent call last):` | Python traceback | Aggregate to closing exception line |
| Multi-line block starting `Exception in thread` | Java / JVM stack trace | Aggregate to last `at …` line |

When piped through `kubectl logs` you may get **mixed** formats (one container per pod with its own format). Detect per source, not globally.

## Parsing Recipes

### slog JSON (Go ≥1.21 stdlib)

Schema (default). `time` is **local time with its offset** unless the process runs
with `TZ=UTC` — containers usually are, laptops and VMs often are not:
```json
{"time":"2026-04-28T17:14:00.123+09:00","level":"ERROR","msg":"db query failed","err":"context deadline exceeded","trace_id":"4b…"}
```

Recipes:
```bash
# Errors only
jq -c 'select(.level=="ERROR")' app.log

# Group error counts by msg
jq -r 'select(.level=="ERROR") | .msg' app.log | sort | uniq -c | sort -rn

# All log lines for one trace
jq -c --arg t "4bf92f3577b34da6a3ce929d0e0e4736" 'select(.trace_id==$t)' app.log
```

Time-bound: use the `utc` window in `log-tooling-commands.md` → *Time windows on
offset timestamps*. Comparing `.time` as a string against `…Z` bounds selects the
wrong hour whenever the offset above is not `Z`.

### zap JSON

Default production schema includes `ts` (epoch float), `level`, `caller`, `msg`, plus arbitrary fields.

```bash
# Errors only
jq -c 'select(.level=="error" or .level=="fatal")' app.log

# Convert epoch timestamp to ISO for human reading
jq -c '.ts |= todate' app.log
```

### logrus / logfmt (key=value pairs)

```bash
# All ERROR rows
grep -F 'level=error' app.log

# Pull out msg= values (quoted or bare)
grep -oE 'msg=("[^"]*"|[^ ]+)' app.log | sort | uniq -c | sort -rn
```

Logfmt → JSON, then use every `jq` recipe. Splitting on spaces breaks quoted values
(`msg="db timeout after 3s"`) and an unquoted value is not valid JSON; parse the pairs
instead — quoted values are decoded, escapes included, all values stay strings:

<!-- recipe: logfmt-to-json -->
```bash
jq -cR '[scan("([A-Za-z0-9_.-]+)=(\"(?:[^\"\\\\]|\\\\.)*\"|[^ ]*)")] | map({(.[0]): (.[1] | if startswith("\"") then fromjson else . end)}) | add' app.log
```

### syslog (RFC 5424)

Use `journalctl` whenever possible — it parses the structured fields for you:
```bash
journalctl -u my-service.service --since "2026-04-28 08:00:00" --until "2026-04-28 09:00:00" -o json
```

Plain syslog files:
```bash
# Filter by program / unit
grep -F 'kube-apiserver[' /var/log/syslog
```

Severity lives in the priority byte as **PRI = facility × 8 + severity** (RFC 5424
§6.2.1): `<11>` is user.err, `<12>` user.warning, `<14>` user.info, `<3>` kern.err,
`<27>` daemon.err. A regex on the literal number (`/^<(0|1|2|3)>/`) matches only the
kernel facility and misses every application error. Take `PRI % 8`
(0 emerg … 3 err, 4 warning, 6 info, 7 debug):

<!-- recipe: syslog-severity -->
```bash
jq -rR 'select((capture("^<(?<pri>[0-9]{1,3})>")? | .pri | tonumber % 8) <= 3)' syslog
```

Lines without a priority byte (most files under `/var/log` written by rsyslog) carry
no severity at all; use `journalctl -p err` for those.

### Container / Kubernetes

```bash
# Single pod, last 30 min, only the app container
kubectl logs <pod> -c app --since=30m --timestamps

# All replicas of a deployment. A selector makes --tail default to 10 per container.
kubectl logs -l app=order-svc --all-containers=true --since=15m --tail=-1

# Previous-instance logs (after a crash)
kubectl logs <pod> --previous

# Stream-then-pipe (handles JSON + multi-line panics)
kubectl logs <pod> --since=15m | jq -c 'select(.level=="ERROR")'
```

`--timestamps` prepends a kubelet-side ISO timestamp regardless of the inner format — useful when the application log lacks one.

### Multi-line stack traces

Treat a stack trace as **one logical record**. Dumb line-counting will overstate severity by counting every `at com.acme…` frame.

Go panic block detection: `log-tooling-commands.md` → `go-panic-awk` / `go-panic-rg`.
A panic has a blank line right after `panic: …`, so "stop at the first blank line"
keeps the message and drops the whole stack.

Python traceback block detection. The block ends at the first line after the header
that is not indented — the exception line, whatever its class is called
(`requests.exceptions.ConnectionError`, `KeyboardInterrupt`); a `…Error:` pattern
never closes on those and prints the rest of the file:

<!-- recipe: python-traceback -->
```bash
awk '/^Traceback \(most recent call last\):/ { f = 1; print; next } f { print; if ($0 !~ /^[ \t]/) f = 0 }' app.log
```

A chained exception (`During handling of the above exception…`) starts a new
`Traceback` header and is extracted as a second block.

## Mixed-Format Sources

If a single source emits multiple formats (e.g., a Go service whose stdlib `log.Print` lines coexist with `slog` JSON), split the analysis:

1. Filter by anchor (`grep '^{' app.log` for JSON, `grep -v '^{' app.log` for text).
2. Analyse each subset with its own tooling.
3. Merge the resulting timelines back together by timestamp.

Record both formats in `Execution Status: Format`.

## Performance Notes

- For files > 1 GB, use streaming pipelines (`zcat … | jq -c 'select(…)'`) rather than `cat`-then-process. Memory will not survive a `jq` over a 10 GB file held in RAM.
- `rg` is faster than `grep` on large directories and respects `.gitignore` by default.
- For repeated queries, filter once and re-pivot in the same pipeline (`jq -c 'select(.level=="ERROR")' app.log | jq -c 'select(.path=="/v1/checkout")'`) rather than re-scanning the original. Do not redirect to an intermediate file — §Command Safety Contract forbids shell redirection; if you genuinely need one on disk, ask the user to create it.
- Avoid `cat | grep | grep | grep` chains; combine with `awk '/A/ && /B/ && !/C/'` or one anchored regex.

## When Format Detection Fails

If the first 1000 lines do not match any pattern above, apply Gate 1's DEGRADE — do
not stop, and do not guess a format:

- State `Format: undetermined — field-level claims withheld`.
- Treat the input as opaque text: counting lines and quoting (redacted) lines is still
  valid; claims that depend on parsing fields (`level=`, `trace_id=`, structured
  counts) are not.
- Print the first 5 non-blank lines and ask the user what generated them, in Open
  Questions. Once the format is known, the withheld claims can be made.
