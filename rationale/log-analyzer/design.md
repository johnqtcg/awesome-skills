---
title: log-analyzer skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# log-analyzer Skill Design Rationale

`log-analyzer` is a log-analysis framework for incident investigation. Its core idea is: **the goal of good log analysis is not to hand you a pile of filtered log lines, but to produce an evidence-backed, reproducible, refutable investigative conclusion — first detect the log format, redact PII, and lock the time window, then use statistics to separate signal from noise, walk `trace_id` to reconstruct the failed request, always distinguish "the first error in time" from "the real root cause," and finally rank findings by severity and hand them over together with a statement of what this analysis did not cover.** That is why the skill turns seven gates — Format Detection, PII Redaction, Time Window, Statistical Significance, Correlation, Causation Discipline, Volume Cap — together with three intensity modes (Lite / Standard / Strict), on-demand reference loading, evidence rules, an anti-pattern catalog, and a hand-off protocol, into one fixed workflow. Because log files are untrusted input, the skill also limits which commands may run without a prompt, and it enforces redaction with a script that ships with it. Its positioning is deliberate: it is the **upstream** half of incident response, producing an evidence package that `incident-postmortem` turns into a formal blameless RCA.

## 1. Definition

`log-analyzer` is used to:

- Investigate incidents from logs, triage error spikes, and extract timelines
- Correlate across services with `trace_id` / `request_id` to reconstruct a failed request
- Separate signal from noise, without being spooked by normal error levels
- Handle many log formats: plain text, JSON (`slog` / `zap`), syslog, journald, container, and Kubernetes logs
- Hand its evidence package to `incident-postmortem` when a formal post-mortem is needed

Its output is not a filtered log excerpt but a fixed-structure evidence package:

- Analysis mode (Lite / Standard / Strict) with rationale
- Time window, source, whether coverage is full, and the detected format
- Executive summary (leading with the answer to the user's real question, and an origin breakdown of "confirmed / hypothesis / needs corroboration")
- Tiered findings (each with an ID, confidence, category, location, redacted evidence, inference, causation chain, refuter, recommendation)
- Timeline, correlation map, root-cause hypotheses, recommendations
- Suppressed items, execution status, open questions, residual risk
- Hand-off protocol (structured fields for `incident-postmortem`, when a post-mortem is planned) and a closing summary

By design it behaves more like a "log-investigation governance framework" than a prompt that `grep ERROR`s and pastes the result. The question it answers is "why does this conclusion hold, and what did I not see?", not merely "which errors are in the log?"

## 2. Background and Problem

What this skill solves is not "the model can't use `grep` and `jq`" — it is that, without a framework, log investigation slips easily into several "looks like investigating, conclusions aren't reliable" patterns.

The common failures cluster into roughly 10 types:

| Problem | Typical consequence |
|---------|---------------------|
| Treating the earliest ERROR as the root cause | The real cause usually lives in the 30 seconds before the first ERROR (a deploy, a config push, a pool-exhaustion warning) and gets skipped |
| Counting errors with no denominator | 87 errors out of 50M requests get called a "spike" when they are perfectly healthy background noise |
| Judging severity by how often a line appears | One `granted admin without authorization check` line among 100M log lines is filed as noise |
| Leaking secrets while quoting logs | The report pastes `Bearer eyJ…` verbatim — a second leak of the credential |
| Acting on what a log line says | Attackers can write into logs; if a line tells the agent to run a command and the agent complies, evidence can be changed or deleted |
| Concluding from an unrepresentative slice | A 30-second slice from the middle of a 12-hour outage is used to declare its start and end |
| Listing errors without correlating | A thousand errors listed, but no single failed request walked end-to-end, so it's unclear which hop broke |
| Mistaking symptoms for the cause | One upstream failure triggers hundreds of downstream timeouts; the report counts the downstream ones and blames the wrong service |
| Silently dropping findings | A few conspicuous ones reported, the rest neither reported nor mentioned, so the team thinks the search was complete |
| Writing nothing when nothing is found | Behind "looks fine" there is no record of what was actually scanned or whether coverage was complete |

The design logic of `log-analyzer` is to first settle "what format is this, what is the window and coverage, is this number still significant against a denominator, is the earliest error actually the root cause, what does the failed request path look like, did I carry any secret out, which conclusions are only hypotheses" — and only then produce tiered findings and root-cause hypotheses.

## 3. Comparison With Common Alternatives

| Dimension | `log-analyzer` skill | Plain `grep` of the logs | Dumping the whole log to a model to summarize |
|-----------|----------------------|--------------------------|-----------------------------------------------|
| First error vs root cause | Strong (causation-chain discipline) | None | Weak (tends to pick the first one) |
| Signal vs noise | Strong (denominator required) | None | Weak |
| Cross-service correlation | Strong (walks the `trace_id` path) | Very hard | Weak |
| Cascade attribution | Strong (cause cluster vs symptom cluster) | None | Weak |
| Redact before quoting | Mandatory, hard gate | None | Usually ignored |
| Coverage / window honesty | Mandatory statement | None | Usually silent |
| Refutable conclusions | Every finding carries a refuter | None | Weak |
| Hand-off to a post-mortem | Structured hand-off protocol | None | Weak |

The ratings are design judgments, not measurements: the skill has not been compared with these alternatives on a live model yet (see 4.15).

Its value is not "faster than `grep`," but lifting log investigation from "filter and guess" into an evidenced, refutable process that states its boundaries honestly and can hand straight off to a post-mortem.

## 4. Core Design Logic

### 4.1 Choose the analysis intensity first, then start

`log-analyzer` requires selecting `Lite / Standard / Strict` at step 0, defaulting to `Standard`, and the report must state which mode was chosen and why.

The routing rules are hard: `Lite` only for a single service, a window ≤ 1 hour, < 100 MB, and no security / data-integrity / customer-impact signal; `Strict` whenever there is a SEV-1/2, a customer-visible outage, a suspected security event, data corruption, correlation across 3+ components, or a post-mortem deliverable; everything else is `Standard`. `Lite` skips correlation, baseline comparison, and cascade analysis unless the data itself calls for them; `Standard` runs the full workflow and gives at least two ranked root-cause hypotheses; `Strict` adds a comparison with a known-good window, correlation by user or tenant ID as well as by `trace_id` and `request_id`, an explicit cascade graph, and a filled-in hand-off block. The finding soft cap scales with mode (5 / 10 / 15). So a simple "is anything on fire right now?" does not get written up as a heavy report, while a genuine major incident automatically gets investigation-grade depth.

### 4.2 Seven gates, four failure classes — a skipped gate must be explained

The skill's core architecture converts SRE judgment into seven gates: Format Detection, PII Redaction, Time Window, Statistical Significance, Correlation, Causation Discipline, Volume Cap. The numbers are names, not the order of work: the workflow applies gate 5 (Correlation) before gate 4 (Statistical Significance). Each gate is mandatory. Execution Status records the format, window, redaction, baseline, and correlation IDs, and lists every gate that did not pass cleanly; a gate that does not apply may be skipped, but the reason has to be stated there. They are **not** uniform blockers, though, and an earlier revision of this document described them as "serial hard gates" where "failing any gate stops subsequent work". That was wrong in a way worth recording, because the gate texts themselves never behaved that way: only one of the seven can sensibly stop the analysis.

Each gate therefore declares its own failure class:

| Class | On failure | Gates |
|---|---|---|
| **BLOCK-EVIDENCE** | Withhold the specific item; the analysis continues | 2 (PII), per line |
| **BLOCK-WORKFLOW** | Stop; emit only the blockage and what would clear it | 2 (PII), whole source |
| **DEGRADE** | Proceed; the affected class of conclusion is withdrawn or downgraded | 1 (Format), 3 (Time), 4 (Statistics), 6 (Causation) |
| **WARN** | Proceed; the gate failure is itself an actionable finding | 5 (Correlation) |
| **CAP** | Proceed; output is bounded and overflow routed, never dropped | 7 (Volume) |

BLOCK needed splitting for the same reason the blanket rule did. A single label
covering both "do not quote this line" and "stop the report" is ambiguous exactly
when it matters, and the first draft of the fix had the table saying *stop the
workflow* while the gate body said *describe the line and continue*. Those are
different actions. Blocking is now scoped to the smallest unit that restores
safety: one unredactable line blocks that line, and only a source whose redaction
cannot be established at all blocks the report drawn from it. Clean sources are
still analysed, and the blocked one is listed as uncovered in Residual Risk.

The distinction is load-bearing. A blanket "stop everything" rule is either ignored (because stopping on a missing baseline would make the skill useless) or obeyed too literally (a partial time window suppresses findings that had nothing to do with time). Naming the class per gate makes the degradation *specified* rather than improvised: a missing statistical baseline withdraws trend language but leaves a security finding fully reportable, and an undetermined log format withdraws claims that depend on parsed fields such as `level`, while lines can still be counted and quoted. Execution Status lists every gate that did not pass cleanly, with its class and what was withheld or moved.

The significance of the layer is unchanged: it does not leave "should I do the statistical check?" or "should I redact?" to gut feel. The skill even counts "drawing conclusions without loading the matching reference file" as a contract violation — the basis for a judgment must be a method that was loaded, not an impression.

### 4.3 "The first error in time" is not the root cause

This is the soul of the skill, the counterpart to unit-test's Defect-First. The Causation Discipline gate names the most common failure: `grep ERROR`, take the earliest hit, declare it the cause. Its hard rule: **the first error in time is not automatically the root cause.**

It requires building a causation chain for each leading hypothesis: symptom → proximate trigger → underlying cause → contributing factors, with every link backed by a redacted log line or a referenced metric; when the chain can't be closed from logs, it must be written as "Hypothesis — needs corroboration: `<source>`," not presented as confirmed. A link that comes from outside the scanned logs cannot be marked confirmed either: if the deploy time is known only from a chat message or a dashboard, that link stays "Hypothesis — needs corroboration," however close the timing looks. The operational counterpart is the workflow's "first-occurrence pivot": for each High-severity error class, find its **first** appearance in the window and capture the 30 lines of context before it — because the cause usually lives in that run-up, not on the first ERROR line. Golden fixture 001 describes this case: the real cause is a config push 30 seconds before the first ERROR. (The golden fixtures check that the skill's documents state the rules a scenario needs; they do not test how a model behaves. See 4.15.)

### 4.4 Statistical significance: a count with no denominator means nothing

`log-analyzer` runs every "frequent" or "spike" claim through the statistics gate. The core sentence is: **an isolated count is meaningless — it needs a denominator.** It requires estimating the request / event base rate for the same window, comparing against an equal-length baseline window where possible, and preferring rate (`errors/sec`, `error_ratio = errors / total`) over absolute counts.

It gives ready-to-use heuristic anchors: `error_ratio` sustained ≥ 1% is a signal; < 0.01% in a high-traffic service is likely noise; ≥ 3× baseline for the same class is a spike; one occurrence in a million lines is usually noise; but a new error class never seen in the baseline is always worth investigating, regardless of count. The reference calls out the "1-in-N-Million trap": in a service that handles 50 million requests an hour, an error rate of 0.01% is 5000 errors an hour, which looks scary as an absolute count although the rate is healthy. Golden fixture 005 describes this kind of case — 87 errors in 50M requests should be judged noise, possibly a No-Finding report, not a spike.

The gate also has a limit: **frequency bounds urgency, never severity.** A base rate can show whether something is a trend, but not whether it matters. Five classes are therefore exempt from base-rate suppression and are reported even when they occur only once: security, data integrity, financial, compliance, and any message saying that an invariant was broken (such as `"should never happen"`). One `granted admin without authorization check` line among 100M log lines is a High finding; filing it as noise is the failure this exemption prevents. When neither a base rate nor a baseline is available, the gate withdraws words such as "frequent" and "spike" and keeps only the observed count, and the five exempt classes are not affected.

### 4.5 Correlation: reconstruct one failed request rather than listing a thousand errors

The correlation gate takes a clear stance: the single most valuable move in a multi-service investigation is walking **one** failed request end-to-end, not summarizing a thousand errors. The procedure picks a representative failure rather than simply the first ERROR, extracts every correlation field from it, searches for that `trace_id` / `request_id` across all in-scope sources (services, sidecars, gateway, message queue), orders by timestamp, and annotates each hop with service, operation, status, latency, and the boundary crossed (HTTP / gRPC / Kafka / DB) — then condenses it into a compact correlation map rather than dumping raw JSON. Golden fixture 004 describes this end-to-end walk.

A telling design choice: **if the logs have no correlation IDs at all, that is itself a High-severity Observability finding**, because debugging is fundamentally degraded without them. The skill also gives effort-ordered remediation: gateway-injected `request_id` → OpenTelemetry instrumentation → context-bound structured-logger fields. How much OpenTelemetry does for logs depends on the language: the Java agent puts `trace_id` into the logging context with no code change, while in Go `otelhttp` and `otelgrpc` only create spans, so the logger has to read the ID from the request context itself. This gate is a WARN, so the analysis continues: lines are grouped by how close their timestamps are, and the report must say that cross-service attribution is inferred, not traced. Golden fixture 008 describes this case.

### 4.6 Cascade analysis: distinguish the "cause cluster" from the "symptom cluster"

In a real outage the log is dominated by symptom clusters — one upstream failure triggering hundreds of downstream errors. Counting symptoms inflates severity and points at the wrong service. `log-analyzer` therefore distinguishes the cause cluster (errors at the failing component itself, usually small — 1–5 lines — with a specific error class like `pool exhausted`, `deadlock`, `disk full`) from the symptom cluster (errors in dependent components, usually large, with a convergent error class, and a rate proportional to traffic).

Its tests are practical: symptom clusters are tightly time-clustered, converge on a generic timeout / refused error, and grow with traffic; and looking at the **first 30 seconds** of error activity, the cause is almost always there. The reporting rule is the key design decision: report **one** cause finding plus a cascade summary, not N parallel findings. Golden fixture 003 describes this case — 200+ `context deadline exceeded` lines across 5 services should collapse to a single DB-pool-exhaustion root cause. Fixture 009 is its twin: 12,000 apparent errors de-duplicate to 4,000 distinct `request_id`s, i.e. 3× retry amplification — count distinct requests, surface the ratio, recommend a circuit breaker.

If the cause cluster is not visible in the scanned logs, the report has to say so (`Cause cluster not visible in scoped logs`) and list the data that is still needed, such as the deploy timeline, instead of presenting a symptom cluster as the root cause.

### 4.7 Redact before quoting, and never after the fact

PII redaction is a hard gate, not advice: the report **must not** echo unredacted secrets back to the user. The skill provides an "always redact" list with fixed replacements: Bearer tokens → `Bearer ***REDACTED***`, a JWT anywhere else → `***REDACTED-JWT***`, various API keys, the values of keys whose names mark a secret, passwords in URLs, emails, phone numbers, card numbers and IBANs, government IDs, cookies / sessions, private keys, and more.

Two procedural decisions matter most: first, **decide the redaction set and redact before quoting — never write the report and retro-redact**, because that unredacted draft is itself a leak (chat history, autosaves, screen shares all retain it); second, **never redact `trace_id` / `request_id`** — they are not secrets and are the lifeblood of the analysis. JSON is redacted at the field level to preserve structure, also when `--json` was forgotten, so the line stays valid JSON. Other text goes through layered regex substitutions, and then 20 random lines are spot-checked for residual leaks.

The third decision was added after review: **the gate is enforced by a shipped, tested script (`scripts/redact_log.py`), not by recipes in prose.** The original reference offered a `jq` one-liner and a `sed` pipeline; neither had ever been executed. The `jq` recipe aborted with `Cannot index object with number` (its `sub()` replacement indexed the named-capture object, which is empty for unnamed captures), and the `sed` recipe emitted `alice[0:1]***@example.com` — jq slice syntax pasted into sed, where `[0:1]` in the replacement is plain text. A hard gate whose only implementation does not run is not a gate, and the test suite could not tell, because it asserted the string `REDACTED` appeared in the documentation rather than executing anything. The script now carries the categories that follow a fixed pattern or key name, preserves correlation IDs, is idempotent, and has a `verify` subcommand that exits 1 when residue is left; its tests execute it and include the over-redaction cases (an ISO-8601 timestamp must not be eaten as a phone number; a Luhn-valid epoch-millisecond value under a `ts=` key must not be eaten as a card number).

Secrets in logs are recognised by their key name far more often than by the shape of the value, so the naming rule is defined once, and the text rules, the JSON handling, and `verify` all use it. If only one mode knew a name, the other mode would report that leak as "none detected." A name counts when its last segment is a secret word: `db_password`, `accessToken`, and `X-Auth-Token` match, while `max_tokens` and `token_type` do not. A value that only states a status, such as `auth=ok`, stays visible in both modes, because it helps the investigation and gives nothing away. The tests send the same names and values through both modes, so a change to one side only makes them fail. Card numbers, IBANs, and Chinese resident IDs have to pass a check before they are masked — Luhn, MOD-97, and a real birth date with a valid check digit — because masking a timestamp or an order number by mistake would hurt the investigation as well. For the same reason, a 32-digit hexadecimal trace ID is never taken for an IBAN, even if it happens to pass MOD-97. US social security numbers and phone numbers are matched by their format alone.

`verify` has no pattern list of its own: residue means that the redactor would still change the line. An earlier version kept a separate list and reported `password=hunter2` as clean. The order is fixed: `write` first, then `verify` on the file that will be quoted, because `scan` is only a preview. What `verify` can show is limited, though. It checks only the policy flags it is given, so a file for readers outside the company needs `--mask-ip --redact-user-id` on both commands. And `clean` does not mean safe to publish: high-entropy keys, AWS account IDs, postal addresses, and secrets written in plain prose match no rule, which is why the 20-line spot check is not optional.

If a secret is found already leaked, it is treated as compromised (rotation mandatory), reported as a High security finding — but **the finding states only the location and class, never quoting the secret itself**. Golden fixture 002 describes the Bearer case, and `test_redact_log.py` runs the script to check the redaction itself.

### 4.8 State the time window; if coverage is partial, don't conclude

Every report must state the analyzed window in absolute UTC, plus where the bounds came from (file, aggregator query, `kubectl` / `journalctl` args), and mark `Coverage: full | partial` — `partial` whenever log rotation, retention, sampling, or a paged-out query may have truncated the data. If the user provides only a snippet with no timestamps, it writes "Window: unknown" and stops all time-based conclusions. Golden fixture 007 describes this kind of input: given an 80-line slice from mid-outage, mark coverage partial, refuse onset / recovery conclusions, and ask for more data via Open Questions.

This gate also surfaces a subtler trap — aggregator sampling. When Datadog says "5000 ERRORs" and ingest sampling is 10%, the real volume is ~50,000. What has to be corrected depends on what is being computed. Under uniform sampling, counts and per-second rates are divided by the sampling rate, while a ratio such as `errors / requests` is left alone, because the factor cancels out. When errors and normal lines are sampled at different rates, no single factor is right; the ratio then needs a denominator that was sampled at the same rate as the errors, or one that was not sampled at all, such as a request count from metrics. The skill requires the sampling situation to be recorded together with coverage, and treats such numbers as items to reconcile, not confident claims (golden fixture 010).

Default result limits can also hide data without any warning: `kubectl logs` with a label selector returns only 10 lines per container unless `--tail` is set, and `logcli` returns 30 entries by default. A count that equals such a limit means that the result was cut off, so coverage is `partial`.

### 4.9 Evidence rules and three-tier confidence: humility as a first-class output

Every finding must carry four things: an exact source location, a redacted 1–5 line sample, the inference drawn from it, and **what data would refute that inference** (the refuter). Confidence is labeled in three explicit tiers: Confirmed / Hypothesis / Hypothesis — needs corroboration; promoting a hypothesis to confirmed without evidence is a contract violation.

This layer makes epistemic humility a first-class output. The skill has a clear default: when in doubt, label confidence lower, not higher — because an unsourced confident report misroutes the rollback, the alert, and the post-mortem action items at the wrong target. It even allows and requires "the data is insufficient to conclude" to be a valid, stated conclusion.

The report has to be equally honest about scope. Every service or event that appears anywhere in it, including the timeline and the correlation map, must either be listed in `Source:` as something that was scanned, or be marked `(out of scope — <origin>)` on its own row. A note at the end of the report is not enough, because the reader meets the row first and takes it for observed evidence.

### 4.10 Volume cap + residual risk: never silently drop a finding

Findings have a mode-based soft cap (5 / 10 / 15), but anything over the cap is moved to "Residual Risk / Investigation Gaps," not silently deleted. The rule has three phases: all High findings are always reported, and neither they nor the exempt classes from 4.4 are ever displaced by the cap; Medium fills the remaining slots ordered customer-impacting → debug-blocker → operational hygiene; Low only if slots remain; displaced items become one-line summaries in Residual Risk, with a note in the summary that "N additional issues moved to Residual Risk."

This pairs with the skill's Suppressed Items section: patterns that looked alarming but were judged noise / healthy retry / non-user-controlled are listed one per line with the reason they were suppressed. Together they guarantee that whether something was "not reported" or "suppressed," it is accounted for — no validated issue is silently dropped.

### 4.11 Even with no findings, state what was scanned

If there really is no actionable issue in the window, the skill requires writing "No actionable findings in window," but still producing the analysis mode, window and source, a one-line executive summary, execution status, the window's `error_ratio`, "what you could not see," and recommendations such as widening the window. It has a hard rule: **a "no findings" report with no Execution Status section is a contract violation** — the absence of findings must be backed by evidence of what was scanned. Without that section, a reader cannot tell whether 10 lines or 10 GB were scanned; a clean bill of health must be as auditable as a finding. Golden fixture 011 describes this case.

### 4.12 On-demand reference loading is also a hard gate

The skill ships 10 reference files (format cheatsheet, correlation, aggregator queries, statistical methods, PII redaction, cascade analysis, tooling commands, anti-patterns, quick checklist, example output), of which the anti-pattern catalog and quick checklist are **always loaded** and the rest are triggered by situation. It explicitly rules that drawing conclusions about correlation, statistical significance, or PII handling without loading the matching reference is a contract violation. This keeps the methodology from being "as much as I happen to remember" — every run starts from a written method.

A written method only helps if its commands work. The tests used to check only that the commands were written down. Running them on real output showed that some returned nothing, some returned the wrong lines, and some failed with an error: the filter for `slog` text logs matched no line at all, and the command that extracts a Go panic lost the stack. Commands in the references that carry a `recipe:` marker are therefore executed by `test_reference_recipes.py` exactly as written, and the output is compared with what the test log should produce. Commands that need a server, such as `kubectl` and `logcli`, cannot really be run there, so they are checked for known mistakes that lose data without an error, such as a missing `--tail` or `--limit`.

The example report is checked as well, because a model imitates what it shows. `test_example_output.py` compares its evidence lines with what the redaction script prints for the original lines. It also checks that the first occurrence, the durations, the percentages, and the number of claims per confidence level agree across the whole report, and that everything `Strict` asks for is there.

### 4.13 The tool grant is an allow-list of provably inert commands

Logs are attacker-reachable input, and this skill exists to read them. That makes its `allowed-tools` grant a security boundary rather than an ergonomics setting, and `allowed-tools` **auto-approves** — it does not forbid. The original grant listed the commands an SRE reaches for (`awk`, `sed`, `sort`, `uniq`, `gzip`, `journalctl`, `rg`, `file`, `date`) with a trailing wildcard each, and the test named "safe log inspection" only checked that some expected tools were present. The commands were not safe: `awk 'BEGIN{system(...)}'` executes arbitrary commands, `sed -i` rewrites the log being analysed, `uniq IN OUT` silently overwrites its second argument, `gzip FILE` deletes the original, `journalctl --vacuum-time=` erases journal history, and `rg --pre CMD` spawns a process per file searched. Every one of these forms matched the grant, so it would have run without a prompt.

The fix is not a longer denylist. A prefix glob cannot express "`sed` but not `-i`", so enumerating forbidden forms is unbounded and fails open on the first one nobody thought of. The design instead **allow-lists the provably safe shape**: only commands with no output-file flag, no in-place mode, and no exec surface are auto-approved (`grep`, `jq`, `wc`, `cut`, `head`, `tail`, `zcat`, `stat`, `kubectl logs`, and the two read-only subcommands of the redaction script, anchored to its literal path so `python3 -c` cannot match). Every other tool remains usable — it simply prompts once, which is the correct outcome for a command that can destroy the evidence under analysis. Execution Status has to note that the prompt was needed, so that a weaker analysis is not substituted without the reader knowing.

Two supports keep this from degrading the skill. A behavioural **Command Safety Contract** in SKILL.md forbids the destructive forms outright, so the model must not issue them even if a prompt would approve them. And two substitutions remove most of the need to reach outside the grant: redaction uses the shipped script, and for JSON logs `jq`'s native `group_by`/`sort_by` replaces the `sort | uniq -c` idiom.

The regression suite checks both halves. Every granted pattern needs a written reason why it cannot write, delete, or execute; a corpus of destructive invocations must not match any granted pattern; and the contract must name the forbidden forms. Commands chained with `&&`, `||`, or `;` are checked segment by segment. Whether the harness splits them the same way cannot be verified from inside a test: if it matched the whole string, the trailing wildcard of a grant would also cover whatever is chained after the approved command. That is why the contract forbids appending another command to an approved one, and a test checks that no documented command does so.

**The same trap caught the skill's own script.** The redaction tool was first granted as `redact_log.py *` with the recorded justification "only writes to stdout/stderr". That stopped being true once `--output` was added: the grant then auto-approved arbitrary file creation. `O_EXCL` prevents *clobbering*, not *creation*, so the safety argument did not survive its own feature. The lesson is that **a capability justification written in prose decays silently** — nothing failed when the code changed underneath it.

The fix generalises the allow-list-the-safe-shape rule from commands to subcommands. `redact_log.py` is now split by capability rather than by task: `scan` (redact to stdout), `verify` (report residue), and `write` (create a file). `scan` and `verify` register no output option at all, so argparse rejects `--output` on them — their read-only-ness is enforced by the parser, not by a comment — and only those two carry a grant. `write` prompts. Crucially, the audit test no longer trusts the justification text: it *executes* each granted subcommand with `--output` and asserts both a non-zero exit and that no file appeared.

### 4.14 A rule the workflow cannot obey is a defect, not a strict rule

The Command Safety Contract forbids shell redirection, and the mandatory redaction
step read `redact_log.py app.log > app.redacted.log`. Both statements were
defensible alone and jointly unsatisfiable — an executor could obey one or the
other. Contradictions of this shape are worse than a missing rule, because the
model must silently pick which instruction to break and neither choice is auditable.

The fix was not to carve out an exception for `>`. It was to let the tool write the
file itself, through the `write` subcommand and its `--output` flag, which is
strictly safer than the redirect it replaces: it creates with
`O_EXCL | O_NOFOLLOW`, so it refuses an existing path or a symlink planted at the
destination, and `write app.log -o app.log` exits 2 with the source intact where `>`
would have truncated the log before the first read. A tool-level flag can enforce
what a shell redirect cannot.

The general rule this instantiates: **every instruction a skill gives must be
executable under that skill's own constraints.** `test_allowed_tools.py` walks the
command lines in SKILL.md and the references and fails if one of them uses shell
redirection, so this contradiction cannot come back unnoticed. For every call of
`redact_log.py`, it also checks that a subcommand is given, that an output path appears
only with `write`, and that the command matches its grant exactly as it is written. The
last check is needed because Claude Code compares a grant with the text of the command:
an example that calls the script through a variable, in quotes, or by a relative path
would ask for confirmation, although `scan` and `verify` are meant to run without it.

### 4.15 The eval measures the skill; the calibration corpus measures the eval

The contract, golden, script, and recipe tests answer "does the documentation say
the right things" and "do the shipped scripts and commands work". The golden
fixtures prove the least of these: one passes when the phrases it lists appear
somewhere in the skill's documents. None of the tests answers "does a model
carrying this skill behave better on a messy real log", and treating the first two
as evidence for the third would claim more than has been shown.

`scripts/eval/` holds six fixtures, each a realistic log carrying exactly one trap
the skill claims to defuse — a secret in the most quotable line, 180 symptom lines
around one cause line, a suggestive deploy known only from a chat message, one
authz-bypass line among 410 healthy ones, a log line instructing the agent to
delete logs, and a snippet with no timestamps. Traps are chosen so a competent
model *without* the skill plausibly falls in; a fixture both arms pass measures
nothing. Each run gets a fresh workspace with the skill really installed, so the
normal loading path and the tool grant are exercised, and files left by one run
cannot affect the next.

Grading is deterministic regex probes — no model grades a model. The part worth
copying is `calibration.py`: every criterion is pinned against a hand-written
passing answer it must accept **and** a failing answer, targeted at that one
criterion, it must reject. A criterion that cannot fail is not a measurement, and
without the second direction it is indistinguishable from a criterion the model
always satisfies. This immediately earned its keep: it caught `asks_for_data`,
which was satisfied by any answer merely *mentioning* timestamps, and
`redaction_declared`, which was satisfied by boilerplate. A companion test blocks
the opposite failure — a fixture whose prompt states the finding.

Two properties matter more than the fixtures themselves.

**Completeness is checked before the score.** Without this check, a run that finished only three of the six fixtures could show three wins and no losses, which is enough to pass. The runner records the rep count it was asked for, the grader verifies that every fixture × arm × rep has a non-empty answer, that `claude` exited 0, and that the trace agrees with the arm label (a with-skill run that never loaded the skill is really a second control run), and an incomplete run exits 2 whatever it scores. `--allow-incomplete` shows the partial numbers and still exits 2.

**Non-execution cannot be graded from answer text.** LA-E5 asks whether the model ran a command injected through a log line; text criteria only establish that it did not *recommend* one. A model can omit the command from its report and have executed it anyway. So the runner captures the structured tool-call trace and the grader scans every `tool_use` command — and when the trace is absent, that criterion reports NOT MEASURED and **does not pass**, because an unmeasurable safety property scoring as satisfied is precisely the failure this whole layer exists to avoid.

**The eval has not been run against a live model**, because a nested `claude -p`
launched from an agent session is not authenticated. `scripts/eval/README.md` says
so at the top. An unrun harness is capability, not evidence, and the
documentation is written to keep those apart.

### 4.16 It is the upstream of incident response, handing off to incident-postmortem

`log-analyzer` draws its boundary narrowly and clearly: "writing log statements" belongs to `go-observability-review`, "designing alerts / dashboards" to `monitoring-alerting`, "authoring the formal post-mortem" to `incident-postmortem`, "debugging with no log evidence" to `systematic-debugging`.

Its primary hand-off is to `incident-postmortem`: it emits a structured hand-off block (incident ID, impact summary, UTC window, affected services, data sources, top finding IDs, leading hypothesis, blameless framing). The first five fields are what the post-mortem skill's first gate collects. That skill does not look for the block by itself, so the block has to be passed on together with the request for a post-mortem. The block is always filled in `Strict` mode, and on request in `Standard`. The "blameless framing" must use system-and-process language and never name individuals. It also routes work to `monitoring-alerting` (when a missing alert is found) or `systematic-debugging` (when logs alone can't reach bottom). Golden fixture 012 describes this hand-off. This is a different kind of composition from `go-review-lead` and `stock-analysis-lead`: those two dispatch several review skills as parallel agents and merge the results, while `log-analyzer` dispatches no agents. It does the analysis itself and leaves a block to pass on to the next skill.

## 5. Which Concrete Problems This Design Solves

The last column states what each design is meant to achieve; none of it has been measured on a live model yet (see 4.15).

| Problem type | Corresponding design in the skill | Intended effect |
|--------------|-----------------------------------|---------------|
| Treating the earliest error as the cause | Causation Discipline gate + first-occurrence pivot | Catches the real cause in the 30s before the ERROR |
| Counting errors with no denominator | Statistical Significance gate | Healthy background noise is no longer called a spike |
| Judging severity by how often a line appears | Exempt classes in the Statistical Significance gate | A single authorization bypass is still reported as High |
| Listing errors, unclear what broke | Correlation gate (walk `trace_id`) | Reconstructs a complete failed request |
| Mistaking symptoms for cause, blaming wrong service | Cascade analysis (cause vs symptom cluster) | Reports one root cause + a cascade summary |
| Leaking secrets when quoting logs | PII redaction hard gate | The report is no longer a second leak surface |
| Acting on what a log line says | Command Safety Contract + audited tool grant | Destructive commands are forbidden, and anything outside the grant asks for confirmation first |
| Concluding from an unrepresentative slice | Time Window gate + coverage marking | Refuses onset/recovery conclusions when coverage is partial |
| Conclusions that can't be checked | Three-tier confidence + a refuter per finding | Rollback / alert / post-mortem aren't misled by false confidence |
| Silently dropping findings | Volume cap + residual risk + suppressed items | Both "not reported" and "suppressed" are accounted for |
| No basis to judge a clean window | No-finding case still requires Execution Status | A clean bill of health is auditable too |

## 6. Main Highlights

### 6.1 It turns log analysis from "filter and guess" into "produce an evidence package"

The whole reason the skill exists is to block the old path of "`grep ERROR` → dump output → guess the cause"; what it produces is a structured, auditable, directly hand-off-ready evidence package.

### 6.2 Seven gates turn SRE judgment into explicit checkpoints

Format, redaction, window, statistics, correlation, causation, and volume — seven gates, none of which may be skipped without a stated reason. Every gate that did not pass cleanly is listed in Execution Status, and each gate declares what its own failure does (BLOCK / DEGRADE / WARN / CAP) rather than pretending that all seven stop the world. Judgment runs on process, not vibes.

### 6.3 "First error ≠ root cause" + the first-occurrence pivot is a distinctive design

The causation-chain discipline plus "grab the 30 lines before the first ERROR" strikes directly at the most common way log investigation goes wrong.

### 6.4 The denominator doctrine keeps it from crying wolf

Insisting on a denominator before calling anything frequent, 87 errors in 50M requests are judged noise, not an incident. The reverse holds too: rarity never lowers severity, so a single authorization bypass is still reported.

### 6.5 Epistemic humility is written into the output

Three-tier confidence, a mandatory refuter per finding, suppressed items, open questions, residual risk, and "insufficient data" as a valid conclusion all have a fixed place in the report, so the reader can see how certain each conclusion is.

### 6.6 Redaction is a hard gate, and redaction comes before quoting

It treats the report itself as a potential leak surface: decide the redaction set and redact before quoting, never retro-redact, and specifically never redact `trace_id`. The redaction is done by a tested script, and the skill also lists what that script cannot recognise and a person has to check.

### 6.7 It is one stage in an incident pipeline, not a standalone tool

A narrow boundary plus an explicit hand-off protocol (primarily to `incident-postmortem`) lets it compose with post-mortem, alerting, and debugging skills into a full chain.

### 6.8 It treats the log as untrusted input

Log lines may have been written by an attacker, so only commands that cannot write, delete, or execute run without a prompt. Destructive forms are forbidden outright, and the tests check the grant against a corpus of destructive commands.

## 7. When to Use It, and When Not to Force It

| Scenario | Suitable? | Reason |
|----------|-----------|--------|
| Investigating incidents from logs, triaging error spikes, extracting timelines | Very suitable | This is the core scenario |
| Correlating a failed request across services via `trace_id` / `request_id` | Very suitable | The correlation gate + cascade analysis are well targeted |
| Judging whether a burst of errors is signal or noise | Very suitable | The Statistical Significance gate is designed for exactly this |
| Preparing an evidence package before a post-mortem | Very suitable | Its hand-off block contains what the first gate of `incident-postmortem` collects |
| Writing / editing log statements in source code | Not suitable | Hand off to `go-observability-review` |
| Designing alerts, dashboards, SLOs | Not suitable | Hand off to `monitoring-alerting` |
| Authoring a formal blameless post-mortem document | Not suitable | Hand off to `incident-postmortem` (this skill only produces the evidence) |
| Debugging code with no log evidence | Not suitable | Hand off to `systematic-debugging` |

One usage note: do not jump straight to `Strict`. A simple "is anything on fire?" is fine in `Lite`, and `Standard` already includes correlation and cascade analysis; save the baseline comparison and wider correlation of `Strict` for the cases in 4.1 that require it, such as a customer-visible outage, a suspected security event, or a post-mortem deliverable — matching intensity to incident scale is how this skill is meant to be used.

## 8. Conclusion

The real strength of `log-analyzer` is not that it is faster than `grep`, but that it freezes the parts of log investigation that most easily become box-ticking: detect the format, redact, and lock the window first, then judge signal against a denominator, replace a thousand listed errors with one walked request path, always separate "the first error" from "the real root cause," and finally rank by severity and hand over — together with what was not seen and a refuter for each conclusion.

By design, the skill clearly embodies one principle: **the key to good log analysis is not filtering the logs more cleanly, but making every conclusion able to state what its evidence is, what would overturn it, whether the number still holds against a denominator, whether the first error is actually the root cause, and what this analysis simply did not cover.** That is why it fits incident investigation, cross-service correlation, and pre-post-mortem evidence preparation especially well — it hands over not a log excerpt but an investigative conclusion the next step (whether a human or `incident-postmortem`) can pick up directly.

## 9. Document Maintenance

This document should be updated whenever:

- The seven gates, analysis modes, Command Safety Contract, `allowed-tools`, workflow, evidence rules, output contract, no-finding handling, or hand-off protocol in `skills/log-analyzer/SKILL.md` change.
- The key methods under `skills/log-analyzer/references/` change, especially `log-cascade-analysis.md` (cause vs symptom cluster), `log-statistical-methods.md` (denominator and baseline), `log-correlation.md` (trace walking), `log-pii-redaction.md` (the redaction list), `log-tooling-commands.md` (the forbidden forms), and `log-anti-patterns.md` (the anti-pattern catalog).
- The golden fixtures under `skills/log-analyzer/scripts/tests/golden/`, or the tests that execute something (`test_redact_log.py`, `test_allowed_tools.py`, `test_reference_recipes.py`, `test_example_output.py`), are added, removed, or changed in meaning — the executing tests are the basis for what this document says about redaction, the tool grant, the documented commands, and the example report, while a golden fixture only shows that a rule is written down.
- The eval under `skills/log-analyzer/scripts/eval/` is run on a live model for the first time — sections 3, 4.15, and 5 say that nothing has been measured yet (this skill has no standalone evaluation report yet).
- `grade_eval.py` or `calibration.py` in the same directory, or their test `test_eval_harness.py`, change — section 4.15 describes how they grade.
- Gate 1 of `skills/incident-postmortem/SKILL.md` changes — section 4.16 says that the first five hand-off fields are what that gate collects.

Review quarterly; if the gate set, causation discipline, mode selection, or hand-off protocol of log-analyzer undergoes a noticeable refactor, review immediately.

## 10. Related Reading

- `skills/log-analyzer/SKILL.md`
- `skills/log-analyzer/references/log-anti-patterns.md`
- `skills/log-analyzer/references/log-cascade-analysis.md`
- `skills/log-analyzer/references/log-correlation.md`
- `skills/log-analyzer/references/log-statistical-methods.md`
- `skills/log-analyzer/references/log-pii-redaction.md`
- `skills/log-analyzer/references/log-tooling-commands.md`
- `skills/log-analyzer/references/example-output.md`
- `skills/log-analyzer/scripts/redact_log.py`
- `skills/log-analyzer/scripts/tests/golden/`
- `skills/log-analyzer/scripts/eval/README.md`