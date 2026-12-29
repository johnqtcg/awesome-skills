# Log-Analysis Tooling Commands

A focused reference for the unix toolset most useful in log analysis. The point is not exhaustiveness — it is *which command for which question*.

## Contents

- [Forbidden Forms](#forbidden-forms)
- [`jq` — JSON Logs](#jq--json-logs)
- [`rg` (ripgrep) — Fast Scanning](#rg-ripgrep--fast-scanning)
- [slog text format (`key=value`)](#slog-text-format-keyvalue)
- [`awk` — Field-Aware Filtering](#awk--field-aware-filtering)
- [`journalctl` — systemd Journal](#journalctl--systemd-journal)
- [`kubectl logs` — Container Logs](#kubectl-logs--container-logs)
- [Streaming / Large Files](#streaming--large-files)
- [Bucket Counts (Histograms)](#bucket-counts-histograms)
- [Identifier Stripping (Pre-Counting)](#identifier-stripping-pre-counting)
- [Diff Two Windows](#diff-two-windows)
- [Common Pitfalls](#common-pitfalls)

## Forbidden Forms

Referenced from SKILL.md §Command Safety Contract. Every entry below writes,
deletes, or executes, or hides a command that does. **Never issue these**,
regardless of whether a permission prompt would approve them — the user cannot
audit what they did not see proposed.

| Forbidden form | What it actually does | Use instead |
|---|---|---|
| `sed -i` / `sed … w FILE` / `s///w FILE` | edits the source log **in place** | `sed` to stdout; let the user redirect |
| `sort -o FILE` | writes FILE (works even when input == output) | `sort` to stdout |
| `sort --compress-program=CMD` | spawns CMD for spill files | `sort` to stdout |
| `uniq IN OUT` | second positional arg is an **output file**, silently overwritten | `uniq IN` |
| `awk 'BEGIN{system("…")}'` | arbitrary command execution | `awk` reading to stdout only |
| `awk '… > "f"'` / `printf > "f"` / `\| "cmd"` | file write / command pipe from inside awk | same |
| `gzip FILE` (no `-c`) | **replaces** FILE with FILE.gz — the log is gone | `gzip -c`, or `zcat` to read |
| `journalctl --vacuum-size=` / `--vacuum-time=` / `--vacuum-files=` | permanently deletes archived journals | `journalctl --since/--until` |
| `journalctl --rotate` / `--flush` / `--relinquish-var` | mutates journal storage | same |
| `rg --pre CMD` / `--pre-glob` | spawns a process for **every file searched** | plain `rg` / `grep` |
| `file -C` | compiles and writes a `.mgc` magic file | `file` without `-C` |
| `date -s` / `--set` | sets the system clock | read timestamps; never set them |
| any `kubectl` verb but `logs` | mutates cluster state | `kubectl logs` |
| `>`, `>>`, `tee`, `dd`, `truncate` | writes files | print to stdout, or use the tool's own `--output` |
| `APPROVED && CMD`, `APPROVED \|\| CMD`, `APPROVED; CMD` | `CMD` could ride on the approval of the command before it | one command per call; a pipe between read-only commands is fine |

When a step genuinely must produce a file, use the tool's own writer rather than
carving out an exception for `>`. A subcommand can enforce what a shell redirect
cannot: `redact_log.py write -o PATH` creates with `O_EXCL | O_NOFOLLOW`, so it
refuses an existing path or a symlink and cannot overwrite the log being read. It
is not auto-approved, so it prompts once — creating a file deserves a human.

Verified by execution, or against upstream documentation (systemd
`man/journalctl.xml` for the vacuum family; ripgrep `flags/defs.rs` for `--pre`:
*"ripgrep will unconditionally spawn a process for every file that is searched"*).
The attack corpus in `scripts/tests/test_allowed_tools.py` asserts none of these
can be auto-approved.

**Auto-approved (cannot write, delete, or execute):** `grep`, `jq`, `wc`, `cut`,
`head`, `tail`, `zcat`, `stat`, `kubectl logs`, and the two read-only subcommands
`redact_log.py scan` / `redact_log.py verify`.

**Allowed but prompts:** `awk`, `sed`, `sort`, `uniq`, `rg`, `journalctl`, `file`,
`date`, and `redact_log.py write` — for the first eight, safe and destructive forms
share a prefix so a glob cannot separate them; `write` creates a file. Propose them
normally and note the prompt in Execution Status.

The script grants are written as
`Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/redact_log.py scan *)` and `… verify *)`,
each anchored on the literal interpreter + path + subcommand so `python3 -c
'<anything>'` cannot match. `scan` and `verify` register no output option, so
argparse rejects `--output` on them — their read-only-ness is enforced by the
parser rather than by this paragraph. The match is on the text of the command, so
a variable that holds the path, quotes around it, or a relative path prompt as well.

### `${CLAUDE_SKILL_DIR}` version facts

Added in Claude Code **v2.1.69**. Verified by fetching `anthropics/claude-code`
`CHANGELOG.md` and locating the mention *relative to the version headings*: the
file contains exactly one `CLAUDE_SKILL_DIR` line — *"Added `${CLAUDE_SKILL_DIR}`
variable for skills to reference their own directory in SKILL.md content"* — and it
sits inside the `## 2.1.69` block. (Reviews have twice proposed `v2.1.73`; that
block does not contain the entry. Re-check by walking back to the nearest `^## `
heading, not by proximity search — the changelog is reverse-chronological, which is
how the wrong neighbour gets picked.)

The current skills documentation states it is substituted in **two places — the
skill's markdown content and Bash rules in `allowed-tools`** — and gives no
separate version for the second. An earlier revision of this file claimed a
distinct `v2.1.129` gate for `allowed-tools`; that number is supported by neither
source and has been removed. If a build ever did leave the rule unsubstituted it
would simply never match, so the command would prompt instead of auto-running — a
safe degradation, not a failure.

## `jq` — JSON Logs

Common patterns:

```bash
# Filter by level
jq -c 'select(.level=="ERROR")' app.log

# Multi-condition filter
jq -c 'select(.level=="ERROR" and .path=="/v1/checkout")' app.log

# Time-bound: see "Time windows on offset timestamps" below -- not a string compare

# Project a subset of fields
jq -c '{time, level, msg, trace_id}' app.log

# Top-N error messages
jq -r 'select(.level=="ERROR") | .msg' app.log | sort | uniq -c | sort -rn | head -20

# Errors per minute (bucket on first 16 chars of ISO timestamp)
jq -r 'select(.level=="ERROR") | .time[0:16]' app.log | sort | uniq -c

# Walk one trace
jq -c --arg t "4bf92f3577…" 'select(.trace_id==$t)' *.log | jq -s 'sort_by(.time)'

# Convert epoch float to ISO (zap default)
jq -c '.ts |= todate' app.log

# Redaction: drop a field
jq -c 'del(.password)' app.log

# Redaction: rewrite a field
jq -c '.authorization = "***REDACTED***"' app.log
```

Notes:
- `-c` = compact; one log line per output line.
- `-r` = raw (no JSON quoting); use when feeding to `sort`/`uniq`.
- `--arg` injects a shell variable safely (no quoting issues).

### Time windows on offset timestamps

slog's `JSONHandler` writes **local time with its offset** (`2026-04-28T17:14:00.12+09:00`)
unless the process runs with `TZ=UTC`. A string comparison against `…Z` bounds then
selects the wrong hour, silently: measured on such a file, the lexicographic filter
missed both in-window events carrying an offset and kept one *after* the bound
(`09:00:00.5Z` sorts before `09:00:00Z`, because `.` < `Z`). Convert to epoch first:

<!-- recipe: utc-window -->
```bash
jq -c --arg from "2026-04-28T08:00:00Z" --arg to "2026-04-28T09:00:00Z" '
  def utc: (.[0:19] + "Z" | fromdateiso8601)
    - ((capture("(?<s>[+-])(?<h>[0-9]{2}):(?<m>[0-9]{2})$")
        | (if .s == "+" then 1 else -1 end) * ((.h | tonumber) * 3600 + (.m | tonumber) * 60)) // 0);
  select((.time | utc) >= ($from | fromdateiso8601) and (.time | utc) < ($to | fromdateiso8601))' app.log
```

`utc` drops fractional seconds, which is exact for whole-second bounds. A string
compare is safe only when every line uses the same offset **and** the same precision.

## `rg` (ripgrep) — Fast Scanning

```bash
# Grep with context, all files
rg -A 2 -B 2 "context deadline exceeded" /var/log/

# Count matches by file
rg -c "ERROR" /var/log/

# Machine-readable match records (path, line number, submatches) for jq
rg --json "ERROR" app.log | jq 'select(.type=="match")'
```

Go panic / `fatal error:` block, multi-line. ripgrep's default engine has no
look-around (`(?=…)` is a parse error without `--pcre2`), so the block is described
by what its lines look like rather than by where it stops:

<!-- recipe: go-panic-rg -->
```bash
rg -U '^(panic|fatal error): .*\n(\n|goroutine [0-9]+ \[.*\n|\t.*\n|[^\s{(][^\s(]*\(.*\)\n|created by .*\n|\[signal .*\n|\.\.\..*\n)*' app.log
```

`rg` defaults: respects `.gitignore`, recursive, faster than grep on big trees.

## slog text format (`key=value`)

slog's `TextHandler` writes `time=… level=ERROR msg="…" k=v`. The level is the field
`level=ERROR`, never a bare `ERROR` — an `awk '$2=="ERROR"'` filter prints nothing and
reads as "no errors". Anchor on the line shape so a `level=ERROR` quoted inside a
`msg` does not match:

<!-- recipe: slog-text-errors -->
```bash
grep -E '^time=[^ ]+ level=ERROR ' app.log | tail -100
```

Top messages. `msg` values are quoted when they contain a space, so splitting on
whitespace cuts them in half; extract the field instead:

<!-- recipe: slog-text-top-msgs -->
```bash
grep -E '^time=[^ ]+ level=ERROR ' app.log | grep -oE 'msg=("[^"]*"|[^ ]+)' | sort | uniq -c | sort -rn
```

## `awk` — Field-Aware Filtering

```bash
# Print lines between two timestamp prefixes. Runs to end of file if no line
# matches the second pattern -- check the last line printed.
awk '/2026-04-28T08:00/,/2026-04-28T09:00/' app.log
```

Go panic / `fatal error:` block. A panic is `panic: …`, a **blank line**, then one
`goroutine N […]:` section per goroutine (blank-line separated), each a function line
ending in `)` followed by a tab-indented `file:line`. Stopping at the first blank line
keeps only the message and loses the stack. Keep going while lines look like a stack;
stop at the first line that does not (a JSON record, a timestamped text line):

<!-- recipe: go-panic-awk -->
```bash
awk '
  /^(panic: |fatal error: )/ { f = 1 }
  f && !/^(panic: |fatal error: |goroutine [0-9]+ \[|created by |\[signal |\.\.\.|[[:space:]]|$)/ && !/^[^{ \t(][^ \t(]*\(.*\)$/ { f = 0 }
  f' app.log
```

## `journalctl` — systemd Journal

```bash
# Service errors in window
journalctl -u my-service.service \
  --since "2026-04-28 08:00:00" --until "2026-04-28 09:00:00" \
  -p err

# JSON output for jq pipelines
journalctl -u my-service.service --since "1 hour ago" -o json | jq -c .

# Boot-scoped (current boot only)
journalctl -b -p err

# Follow mode
journalctl -u my-service.service -f
```

Priority numbers: `0=emerg, 1=alert, 2=crit, 3=err, 4=warning, 5=notice, 6=info, 7=debug`. `-p err` includes 0–3.

## `kubectl logs` — Container Logs

```bash
# One pod, last 30 min, with kubelet timestamp prefix
kubectl logs <pod> -c <container> --since=30m --timestamps

# All replicas of a deployment. With a selector, --tail DEFAULTS TO 10 lines per
# container (kubectl logs --help); without --tail=-1 the window is silently truncated.
# -f across more than 5 pods also needs --max-log-requests.
kubectl logs -l app=order-svc --all-containers=true --since=15m --tail=-1

# Previous instance (after a crash)
kubectl logs <pod> --previous

# Stream then filter through jq
kubectl logs <pod> --since=15m | jq -c 'select(.level=="ERROR")'

# Tail n lines
kubectl logs <pod> --tail=200
```

When pods are too many to specify, switch to a label selector (always with `--tail=-1`,
and record `Coverage: partial` if you capped it) or use `stern` (third-party tool for
multi-pod streaming).

## Streaming / Large Files

For files > 1 GB, never `cat` to memory.

```bash
# Stream a gzip'd log
zcat app.log.gz | jq -c 'select(.level=="ERROR")'

# Sort on the first field in byte order (LC_ALL=C: much faster than a locale-aware
# sort, and sort spills to temp files itself -- no need to load the file)
LC_ALL=C sort -k1,1 app.log | head -100

# Parallel jq on a directory (to stdout; pipe onward rather than redirecting)
ls *.log | xargs -P 4 -I{} jq -c 'select(.level=="ERROR")' {}

# Tail a live stream and feed jq incrementally
tail -F app.log | jq -c 'select(.level=="ERROR")'
```

## Bucket Counts (Histograms)

For a quick per-minute or per-second rate:

```bash
# Per-minute bucket on slog JSON
jq -r 'select(.level=="ERROR") | .time[0:16]' app.log | sort | uniq -c

# Per-second
jq -r '.time[0:19]' app.log | sort | uniq -c

# Per-hour
jq -r '.time[0:13]' app.log | sort | uniq -c
```

Per-15-minute — trimming digits cannot express it (`[0:13]` is the hour); floor the
minutes instead:

<!-- recipe: bucket-15min -->
```bash
jq -r 'select(.level=="ERROR") | .time | .[0:14] + ((.[14:16] | tonumber / 15 | floor * 15) | tostring | if length < 2 then "0" + . else . end)' app.log | sort | uniq -c
```

Buckets are in each timestamp's own offset. If lines carry different offsets, convert
with the `utc` definition above before bucketing.

The shape of the output (step / ramp / spike) often reveals what kind of failure you are looking at — see `log-statistical-methods.md`.

## Identifier Stripping (Pre-Counting)

<!-- recipe: strip-ids -->
```bash
jq -r 'select(.level=="ERROR") | .msg' app.log \
  | sed -E '
      s/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/<UUID>/g;
      s/[0-9]{8,}/<NUM>/g;
      s/(order|user|tenant)[-_][a-z0-9-]+/\1_<ID>/g;
    ' \
  | sort | uniq -c | sort -rn | head -20
```

This collapses cardinality before counting. The full identifier value is still available in the original lines for trace walking.

Portability, measured on macOS: `\b` inside `sed -E` is a GNU extension that BSD sed
treats as no match, so a `\b[0-9]{8,}\b` rule replaces nothing there and the counts
stay uncollapsed. The UUID runs first, so `[0-9]{8,}` needs no word boundary. The
`[-_]` separator is required, not optional: `[-_]?` also turned `users` into
`user_<ID>`.

## Diff Two Windows

Process substitution keeps both sides as pipes, so no intermediate file is
written and no stale `/tmp` file from an earlier run can be compared by mistake.

```bash
# Reuse the same two pipes for each comparison direction.
now() { jq -r 'select(.level=="ERROR") | .err.code // .msg' last-hour.log | sort -u; }
was() { jq -r 'select(.level=="ERROR") | .err.code // .msg' baseline.log  | sort -u; }

comm -23 <(now) <(was)   # new error classes
comm -12 <(now) <(was)   # persistent error classes
comm -13 <(now) <(was)   # error classes that disappeared (also interesting)
```

## Common Pitfalls

- **`grep ERROR app.log`** without anchoring — matches `ERRORLESS`, etc. Use `\bERROR\b` or `level="ERROR"` for JSON.
- **Reading a JSON log with awk on whitespace** — JSON values with embedded spaces break field counting. Use `jq`.
- **Forgetting `LC_ALL=C` on sort** for very large files — locale-aware sort is dramatically slower.
- **Quoting in shell**: prefer `--arg` (jq) and double-quoting variables. Single quotes in a `--arg` value are common bugs.
- **String-comparing timestamps** — wrong whenever lines carry an offset (slog's
  default) or mixed precision. Use the `utc` window above.
- **`kubectl logs -l` without `--tail=-1`** — 10 lines per container, silently.
- **GNU-only regex in `sed`/`grep` on macOS** — `\b`, `\s` in BSD `sed -E` do not do
  what GNU does. Prefer `jq` (identical everywhere) or patterns without them.
- **Empty output is not "no errors"** until the filter has matched a known-positive
  line. Run it once on a line you know should match.
