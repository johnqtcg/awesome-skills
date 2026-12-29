---
title: load-test skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# load-test Skill Design Rationale

`load-test` is a service-level performance-testing framework. Its core idea is: **a load test that has to end in a pass or fail does not start with "throw some traffic at it and see" — it starts with the SLOs, because without an SLO every performance number is just noise you cannot judge as good or bad. Once the SLOs exist, they drive scenario selection, script design, and the load generator's own resource planning; then percentiles (not averages), scenario discipline, a tiered scorecard, and an Uncovered-Risks section that is never empty make it clear what the test actually proved and what it did not.** That is why the skill turns four gates — Context Collection, SLO-First, Scope Classification, Output Completeness — together with depth selection, degradation modes, a 19-item checklist, scenario/tool selection, an anti-example catalog, a three-tier scorecard, and an output contract, into one fixed workflow. It also checks that the numbers behind a verdict can support it: a latency verdict needs a load model that keeps sending requests while the service stalls, and a threshold must not pass when it has matched no samples.

## 1. Definition

`load-test` is used to:

- Write load-test scripts for HTTP services, with k6 by default and vegeta when only a constant rate is needed (gRPC, `wrk` scripts, and distributed runs are only partly covered, see 4.13)
- Help the user pin down SLOs (latency, throughput, error rate, availability) whenever the goal is a pass/fail verdict
- Select the right scenario for the testing goal (smoke / load / stress / breakpoint / soak / spike)
- Analyze results, deliver an SLO pass/fail verdict, and locate bottlenecks
- Do capacity planning, or investigate latency / throughput problems during a production incident
- Answer design questions such as "k6 or vegeta?" or "how many VUs?" directly

Design questions get a direct answer. For everything else, its output is not just a script or a bare "the test passed," but a fixed-structure report:

- Context summary (target service, protocol, deployment, SLOs)
- Mode and depth (Write / Review / Analyze × Lite / Standard / Deep) with rationale
- SLO definition
- Scenario design
- The script, or a review of the script
- Results analysis (percentile table, error classification, per-metric SLO verdict)
- Bottleneck assessment
- Prioritized recommendations
- Uncovered risks (mandatory — never empty)
- A one-line three-tier scorecard verdict

By design it behaves more like a "load-testing governance framework" than a prompt that just emits a k6 script. The question it answers is "why does this test count?", not merely "send some requests for me."

## 2. Background and Problem

What this skill solves is not "the model can't write a k6 script" — on the contrary, the April 2026 evaluation shows the base model already knows load testing quite well. The real problem is that, without a framework, load testing slips easily into several "looks done, doesn't actually count" patterns.

The common failures cluster into roughly 10 types:

| Problem | Typical consequence |
|---------|---------------------|
| Running with no SLO | You get numbers like p99=312ms, 4500 RPS — but no one knows if that is good or bad, so no decision can be made |
| Reporting latency as an average | avg=45ms looks great, yet hides p99=2.1s — 1% of users wait more than 2 seconds |
| Measuring without warmup | The first 30s mixes in connection-pool setup and cold caches, inflating p99 by 5-10x |
| Declaring pass after too short a run | "Passed" after 30s, but GC, connection-pool exhaustion, and memory leaks only surface after minutes |
| Judging p99 with a closed model, which sends the next request only after a response | When the service stalls, fewer requests go out, so the slow period contributes few samples and p99 reads low |
| A filtered threshold that matches no samples | The threshold passes and k6 exits 0, even when every measured request missed the SLO |
| Requesting the same record every time | 100% cache hit rate; the real database path is never exercised |
| Load generator co-located with the target | The two fight for CPU, so you measure resource contention, not service performance |
| The load generator itself gets crushed | `maxVUs` set too high; when the service saturates k6 keeps spawning VUs, OOMs minutes later, and it looks like "the load test crashed" although it was the service that could not sustain the rate |
| The report never says what was *not* tested | The team reads the result as a complete answer, silently omitting spike, single-replica failure, idempotency, and other critical unverified scenarios |

The design logic of `load-test` is to first settle "what is the pass criterion, what question is this test answering, how is the load modeled, can the generator take it, which conclusions are backed by data, and what was left untested" — and only then decide what script to write, which scenario to run, and how to render the verdict.

## 3. Comparison With Common Alternatives

| Dimension | `load-test` skill | Just asking the model to "write a k6 script" | Treating load testing as "run some traffic and read the numbers" |
|-----------|-------------------|----------------------------------------------|------------------------------------------------------------------|
| SLO-first | Strong | Weak | Almost none |
| Percentile discipline | Strong | Strong (matched the skill in the evaluation) | Weak (tends to report averages) |
| Goal-driven scenarios | Strong | Medium | Weak |
| Tool / load-model choice | Strong (open vs closed model matters) | Weak | Weak |
| Load-generator health | Strong (VU count from Little's Law, memory budget) | Almost none | Almost none |
| Bottleneck attribution | Strong (app / infrastructure / test-artifact tiers) | Strong (matched the skill in the evaluation) | Weak |
| Auditable results | Strong (three-tier scorecard + uncovered risks) | Weak | Weak |
| Honesty about what was *not* tested | Mandatory | Usually silent | Usually silent |

One conclusion worth stressing from the evaluation: the value is not "teaching the model how to load test," but lifting load testing from a pile of loose numbers into a conclusion that has a pass criterion, is reproducible, is auditable, and honestly states its boundaries.

## 4. Core Design Logic

### 4.1 Define the SLO before any pass/fail verdict

The second of the skill's four gates is SLO-First. If the user wants a pass/fail decision and has no SLO, the skill stops and helps define one first. This step is the intellectual core of the whole skill.

The reason is direct: the product of such a load test is a *judgment* — "did this service meet its target under the target load?" Without an SLO there is no "met" line, and every p99 or RPS is an uninterpretable number. The skill fixes the minimum SLO set at four items: latency (p50 and p99), throughput (minimum sustained RPS), error rate (spelled out as "< 0.1% 5xx," not "low error rate"), and availability.

The gate applies only to verdicts. Measuring a baseline, finding the ceiling, calibrating a tool, and collecting data for later regression checks can all start without an SLO, as long as the run is declared exploratory before it starts. Their results just cannot be reported as pass or fail.

An SLO is also not prose written down for humans to read — it must land in k6's `thresholds` block and become the machine-checked basis for pass/fail. A breached threshold fails the run. A `check()` comparison cannot take its place, because it judges each response on its own and gives no statistical result such as p99.

Together these rules avoid the outcome that anti-example AE-2 describes: testing a great deal and then not being able to say whether the numbers are good or bad.

### 4.2 Treat percentiles as correctness, not taste

`load-test` insists that latency be reported as p50 / p95 / p99 / p99.9 / max, and never concluded from an average. The reference doc puts it bluntly — if 99% of requests take 10ms and 1% take 5 seconds, the average is 60ms, and that 60ms is "a number no one actually experiences."

It even turns the *shape* of the distribution into a readable diagnostic signal: p99 under 3× p50 is a healthy narrow distribution; p99 over 10× p50 indicates bimodal behavior or resource contention (cache hit vs miss, GC pauses, connection-pool exhaustion); a sudden jump at a specific percentile usually means a hard limit was hit — a connection pool, a thread pool, or a rate limiter.

The point of this layer: judging latency by an average is not a "style choice" — it is a defect that yields the wrong conclusion. Averages still have a place in capacity math such as Little's Law, just not in the latency verdict.

### 4.3 Scenarios are driven by the testing goal

The skill breaks load scenarios into six types, each tied to a specific question rather than a vague "apply some pressure":

- smoke: does it work at all under light load?
- load: can it hold the target RPS?
- stress: past the target, where does it start to degrade?
- breakpoint: where is the absolute ceiling?
- soak: will a long run leak memory or drain the connection pool?
- spike: a sudden 10× burst then drop — can it recover?

It explicitly requires "pick the scenario by the testing goal," not fire off a batch of requests. At Deep depth, four of them form one escalating suite (smoke → load → stress → breakpoint). Soak runs separately, because flat sustained load does not fit into an escalating suite.

### 4.4 The load model decides which latency numbers can carry a verdict

The skill separates two load models, because they answer different questions:

- **Closed model** (`constant-vus`, `ramping-vus`, or `--vus` on the command line): each virtual user (VU) sends its next request only after the previous response has returned, so the service sets the pace. It suits soak tests, user journeys with think time, and questions about N concurrent users.
- **Open model** (`constant-arrival-rate`, `ramping-arrival-rate`): requests start on a fixed schedule, whether or not the earlier ones have returned. It is required wherever a latency percentile has to be trusted: load, stress, breakpoint, and SLO sign-off. Think time does not belong here. The rate already is the schedule, so a `sleep()` only raises the number of VUs needed.

The reason is *coordinated omission*, a classic load-testing trap. When responses slow down from 50 ms to 2 s, each closed-model VU sends forty times fewer requests. The slow period then contributes only a sliver of the samples, and p99 barely moves. An open model keeps starting requests on schedule, so the stall is sampled at the full rate and shows in p99. The skill therefore treats a closed-model percentile as a lower bound, to be reported as "at least this slow" together with the throughput that was actually reached. A smoke test can stay closed because it checks errors, not latency.

k6 supports both models and is the default tool. vegeta sends requests at a fixed rate, which k6 can do as well. Its advantage is that it needs no script, so it fits when a constant rate is the only requirement and a list of requests is enough. Its reference doc makes the same point about slow responses: they "queue up, which is exactly how you find saturation points." `wrk` is for measuring maximum raw throughput.

### 4.5 Treat the load generator itself as a first-class citizen

This is the most distinctive — and most experience-hardened — layer of `load-test`. Many load-testing guides care only about the service under test; this skill spends a great deal of space on whether the machine *generating* the load will fall over first.

It mandates several things:

- The load generator must be deployed separately from the target — never the same machine, pod, or network bottleneck; otherwise you measure CPU contention, not service performance
- The generator's own capacity must be verified: watch its CPU and memory, and with k6 also `dropped_iterations`
- The number of VUs comes from Little's Law: needed VUs = rate × the duration of one full iteration, including every request and any `sleep()`. `preAllocatedVUs` is set close to that number, ideally from a measured iteration. `maxVUs` is an optional cushion on top, limited by the generator's memory; twice the needed VUs is a starting point, not a fixed multiplier
- For sustained k6 tests at 1000 TPS or more, the peak memory is calculated before the run. If it exceeds 80% of the generator's RAM, `maxVUs` has to come down or the run has to be shorter

`maxVUs` needs the most care: the reference doc names an oversized value as the main source of load-generator OOM crashes, and anti-example AE-7 shows how one happens. A 4k TPS test sets it to 8000 ("comfortable headroom"). When the service saturates, k6 keeps spawning VUs to sustain the rate. At ~3 MB per VU, 8000 × 3 MB = 24 GB, and the generator OOMs at the six-to-eight-minute mark. This gets misread as "the load test crashed" when really the service could not sustain the target rate. The correct fix caps `maxVUs` at 1600; when the service saturates, k6 then reports `dropped_iterations` instead of running out of memory. Section 4.10 covers how to read that number.

The 3 MB is one measurement from an internal 4k TPS run, not a constant. In a later measurement, a VU that only sleeps took 0.25 MB, and a VU that parsed its own copy of a 1.3 MB file took about 15 MB. The skill therefore asks for a measurement with the user's own script, and for test data to be kept in a `SharedArray`, which holds one copy for all VUs.

Memory also depends on what the run records. `--out csv` and `--out json` (AE-8) write one row per request, and the rows pile up in memory when the disk cannot keep up. A summary costs almost no memory and is enough for a final verdict, but it has no timestamps. A question such as "when did it get worse" needs a remote time-series output instead.

The skill freezes these lessons into a formula, into anti-examples (AE-7, AE-8), into a checklist item, and into a Hygiene scorecard item — precisely so no one steps on the same rake twice.

### 4.6 Warmup and sufficient duration are hard constraints

`load-test` requires measurement to begin only after warmup — JVM warmup, connection-pool fill, and cache priming are all excluded from the measured window; in k6 the warmup scenario and the measured scenario carry different `phase` tags, and the thresholds judge only the measured one, which keeps warmup samples from polluting the SLO verdict. It equally stresses duration: at least 1 minute for smoke, 3-5 minutes for load, 15+ minutes for soak (30-60 minutes or more is recommended), because GC, connection-pool exhaustion, and memory leaks take minutes to appear. The base model's only substantive miss in the evaluation was exactly failing to flag "30 seconds is not enough": its corrected script ran longer, but its review never listed the short duration as a defect.

### 4.7 Test data must be realistic — avoid cache bias

Hitting the same ID every time means a 100% cache hit rate and a database path that never gets tested. The skill requires parameterized data feeds with a realistic distribution, so the cache hit/miss ratio resembles production. It is both a checklist item and a scorecard item, so it does not depend on in-the-moment memory.

The fix must not cause a new problem. By default k6 names its metric series after the full URL, so a path that contains a user ID creates one series per ID: 365 series from 400 requests in one measurement. Each series takes memory on the load generator. Requests with a dynamic path therefore set `tags.name`, which groups them into one series.

### 4.8 Degradation modes and "never fabricate performance numbers"

In reality the inputs are often incomplete: maybe there is a script but no results, or results but no SLOs. `load-test` handles this with a degradation-mode table that states, for each kind of input, "what can be delivered and what cannot be claimed," and requires an explicit `# DEGRADED:` marker. If a required input is missing, the skill stops only when it really cannot be obtained; otherwise it delivers a generic scenario template and an SLO questionnaire. Even with a complete service spec and SLOs, as long as there are no results it can deliver a script, a scenario, and an analysis plan, but no performance numbers. It has one iron rule: never fabricate performance numbers, and never claim SLO compliance without data. This keeps the skill honest when information is missing, instead of forcing out a conclusion that merely looks complete.

### 4.9 The three-tier scorecard decides whether the test itself counts

After every analysis the skill applies a three-tier scorecard: Critical (all 3 must pass — any failure means redo the test), Standard (4 of 5), Hygiene (3 of 5). Critical covers non-negotiable items such as "SLO defined before the test," "warmup excluded," and "steady-state duration sufficient."

The significance of this layer is that it converts "can this script be used for a production load test?" from "feels about right" into a trackable state: if Critical is not all-pass, the script is FAIL, not "could use some polish." In the evaluation, the base model reviewed the same defective script without giving this kind of verdict, while the skill reported an explicit Critical 0/3.

The scorecard judges the test method, not the service. The service gets a separate SLO verdict: PASS, WARN (all SLOs pass, but there are anomalies), FAIL, or INCONCLUSIVE (not enough data). A well-run test can pass the scorecard and still show that the service misses its SLO.

A run that was declared exploratory before it started needs no SLO (4.1), so that Critical item does not apply to it. The other two must still pass, and the run gets no pass or fail on performance. Calling a run exploratory after the results are known does not count, because an SLO that was missed could then simply be dropped.

### 4.10 Bottleneck attribution has three tiers — first separate "service problem" from "test problem"

When analyzing results, `load-test` uses a three-tier bottleneck taxonomy: the application tier (serialized processing, N+1 queries, missing connection pooling, unbounded goroutines, synchronous external calls), the infrastructure tier (too few replicas, database bottleneck, network bandwidth), and a particularly important third tier — problems with the *test method itself* (the generator became the bottleneck, the generator sits across a slow network from the target, cache-warming artifacts).

Each is paired with an observable signal (e.g. "adding replicas doesn't help and DB query time dominates" points to a database bottleneck; "min latency equals the network RTT" points to a cross-network deployment). Breaking out that third tier is a mature move — it exists specifically to stop the analyst from blaming the service for a test-rig defect.

The opposite mistake is covered too. `dropped_iterations` above 0 only says that no VU was free when an iteration was due. The skill names three possible causes and the order in which to check them. First, the generator is exhausted: its CPU, memory, or network is at the limit. Second, the VU limit is too low, so that it does not cover the rate even while the service responds normally. Third, the service became so slow that every VU was busy. Only the third means that the service cannot sustain the target rate. Before these checks, the metric supports neither "the service is fine, the test broke" nor "the service cannot keep up."

### 4.11 Uncovered risks are never empty

Section §9.9 "Uncovered Risks" of the output contract is the skill's most representative invention, and it is mandated to never be empty. Outside Advise mode (4.14), it forces every delivery to spell out what was not tested this time: soak not run, memory-leak risk unvalidated; only read paths tested, write-path capacity unknown; single-region test, cross-region latency unmeasured, and so on.

Its value is that a result which omits this section is easily read as a complete answer, silently dropping spike, single-replica failure, and idempotency. The rule turns those blind spots from "no one mentioned them" into "explicitly listed open items." This is exactly what a bare `k6 run` never produces. In both evaluation scenarios that allow a comparison, the run without the skill left this section out.

### 4.12 Defects are traceable by number, not off-the-cuff commentary

`load-test` turns common defects into a numbered anti-example catalog (AE-1 no warmup, AE-6 concluding from an average, and so on). Reviewing a script, it says "CRITICAL-3 — AE-1: missing warmup / ramp-up," rather than a vague "consider adding a warmup."

The benefit is that the team now has a precise reference point back into `SKILL.md`, so the review standard is consistent and reproducible across the whole team, instead of a different opinion each time based on personal experience. The number itself still needs a check, though: the evaluation report quotes the review with the skill as labelling the 30-second run AE-3, while the catalog lists that defect as AE-5.

### 4.13 Real investment in triggering and boundaries

`load-test`'s `description` uses a task-type enumeration to cover trigger phrases. The evaluation gives only an estimate of how well this works: all 10 should-trigger prompts were expected to trigger, and 6 of the 8 should-not-trigger prompts were expected not to. The two uncertain ones were "CPU is high" and "set up a k6 Cloud account."

The skill states its boundaries in the scope section. HTTP services are the main subject. gRPC, `wrk` / Lua scripting, and distributed execution are partly covered: the same method applies, but the skill has no reference patterns for them and must say so when a task centers on one of them. Micro-benchmarks, database-only benchmarks, browser performance, chaos engineering, and infrastructure provisioning are out of scope. It also draws a clear line with `go-benchmark`: the latter does function-level micro-profiling, while `load-test` does service-level end-to-end testing — one leaning micro, the other macro.

### 4.14 The mode decides which inputs are required and what is delivered

Gate 3 sorts every request into one of four modes. The mode decides which inputs Gate 1 asks for and what has to be delivered:

| Mode | Required input | Deliverable |
|------|----------------|-------------|
| Write | The service endpoint and protocol | A runnable test script and its run command |
| Review | The script | Findings on the script and improvements |
| Analyze | The results and the SLOs | An SLO verdict and a bottleneck report |
| Advise | None | A direct recommendation with its reason and main trade-off |

Advise is for questions such as "k6 or vegeta?" or "how many VUs?", where there is no script or result to work on. It skips the output contract in §9, and it must not make up a script, results, or a verdict. The other three modes must deliver every section of the contract that applies to them. If one is missing, Gate 4 stops the delivery until the gap is filled.

Write mode delivers a script and a run command, not a finished run: the only load-testing commands that `allowed-tools` pre-approves are the version checks, and nothing that sends load. The version checks are granted as exact commands. A trailing wildcard would also approve `wrk -v <url>`, which prints the version and then starts a real load test. `k6 inspect <script>` sends no load, but it asks for permission too: the script name differs every time, so only a wildcard could cover it, and that would also approve `k6 inspect --log-output=file=<path> <script>`, which creates the file or appends to it.

### 4.15 A threshold that passes must have judged the right samples

k6 evaluates a filtered threshold such as `http_req_duration{phase:test}` only over the samples that carry the tag. If there are none, the threshold passes. In one real run, the measured requests all took 900 ms against a 200 ms SLO, and k6 still exited 0, because the measured scenario had no `phase` tag. The skill's own AE-1 example once had this mistake. A misspelled tag or a renamed scenario fails in the same silent way.

So every filtered threshold needs two things: the measured scenario must set the tag, and a second threshold on the same filter must require at least some samples, for example `'http_reqs{phase:test}': ['count>0']`. An upper limit such as `rate<0.01` does not protect against this, because it also holds when there are no samples.

Two more rules prevent numbers that do not show what they seem to show:

- A custom `Rate` metric must record a value on every iteration. If it records only failures, it reports 0% when nothing fails and 100% as soon as one request fails, never the real error ratio.
- A stepped vegeta ramp must be reported step by step. One merged report mixes all steps into a single distribution and hides the step where p99 crosses the SLO, which is exactly what the ramp is meant to find. The script that searches for the breakpoint checks the success ratio as well, because requests that fail fast keep p99 low.

### 4.16 The shipped examples are tested for what they do, not only for being valid

The reference scripts are the part of the skill that gets copied most, so it is not enough that they are valid. Three passages once passed every check while contradicting the skill itself: p99 verdicts taken from a closed-model executor, an AE-4 fix that created one metric series per user ID, and a claim that VU memory cannot be reduced from the script.

The regression suite therefore also tests behavior:

- In `SKILL.md` and `k6-patterns.md`, a percentile threshold on `http_req_duration` may judge only arrival-rate scenarios, and every filtered threshold in a script must come with its tag and with the second threshold described in 4.15.
- The AE-1 example runs in real k6 with only its duration and load reduced, and once more with the tag removed. The second run must fail.
- Some tests confirm the k6 behavior that a rule relies on, for example that a threshold without samples passes. If a k6 release changes this, the test fails.
- The golden fixtures record the answers expected from the skill, so they have to follow the same rules. A script in a fixture may break a rule only if the expected answer names the defect.

A skipped test does not count as a pass. Some checks need k6 and a local port, and when they cannot run, `scripts/run_regression.sh` says at the end which layers were left out. Whether the scripts for these runs can still be found in the documents is tested separately, without k6 and without a port. Otherwise a lookup that no longer matches would stay hidden behind the skip.

The suite tests the documents and their examples, not how a model behaves with the skill. vegeta itself is never run: its commands are checked against a list of known subcommands and flags, and the breakpoint script runs with a stand-in for vegeta. There are no test cases yet for gRPC, `wrk`, or distributed runs.

## 5. Which Concrete Problems This Design Solves

| Problem type | Corresponding design in the skill | Actual effect |
|--------------|-----------------------------------|---------------|
| Running with no pass criterion | SLO-First gate + `thresholds` | Every pass/fail verdict has an explicit target line |
| Averages hiding the tail | Percentile discipline (p50/p95/p99/p99.9/max) | Tail problems are no longer masked by a pretty average |
| Firing traffic with no goal | Six scenarios chosen by goal | Scenario aligned to the question being answered |
| Slow responses hiding latency | Open-model (arrival-rate) scenarios for latency verdicts | A stall shows in p99, and the true saturation point is findable |
| A threshold passes without judging any sample | A tag on the measured scenario + a second threshold that requires samples | A missing or misspelled tag fails the run |
| The generator falling over first | VU count from Little's Law + memory budget | Generator doesn't OOM; results reflect the service |
| Cold-start / short-run contamination | Warmup separation + duration floor | Numbers reflect steady state, not startup noise |
| Cache bias | Parameterized realistic data | The database path is actually exercised |
| Blaming test-rig issues on the service | Three-tier bottleneck attribution | First separate service from test problems |
| Results read as a complete conclusion | §9.9 Uncovered Risks (mandatory) | Blind spots become explicit open items |
| Reviews based purely on personal experience | Numbered anti-examples + three-tier scorecard | Reviews are reproducible and auditable |
| A short question gets a full report | Advise mode | A direct recommendation, without a made-up script or result |

## 6. Main Highlights

### 6.1 It turns load testing from "running numbers" into "a judgment with a pass criterion"

SLO-First is the foundation of the whole skill and the most fundamental difference between it and "just running a k6."

### 6.2 The increment the evaluation measured is structure and blind spots, not domain knowledge

This is the most honest — and most important — conclusion in the evaluation. It shows the base model already knows load testing well: in the Analyze (results analysis) scenario, using the skill versus not is only +14.3pp apart, with both sides independently computing the saturation RPS and both pointing at the database connection pool. The skill's real leverage is in the Review scenario — a gap of +62.5pp — because that is where it matters whether you can systematically name the defects, give a numbered verdict, and list the blind spots. Overall, with the skill these two scenarios reach 15/15 (100%) versus 9/15 (60%) without, a gap of about +40pp. Counting only the checks on the test method itself, it is 9/9 versus 8/9. The Write scenario gives no usable comparison, because the run without the skill appears to have read the skill's files.

In other words, the value measured there is mostly not "knowing more," but "forcing you to write the conclusion with complete structure and to list the blind spots explicitly." This value profile closely resembles that of `go-benchmark`.

The evaluation dates from April 2026 and covered an early version of the skill. The memory budget, Advise mode, the open-model rule for latency, and the rule about thresholds without samples were added later, and no with/without comparison has been made for them.

### 6.3 Its attention to load-generator health is unusually rare

The skill sizes the VU count via Little's Law, computes a memory budget, and writes generator OOM and the `--out csv` memory cost up as anti-examples. The memory figures per VU and per sample come from measured runs. Because they change with the k6 version and the script, the skill asks users to measure again on their own setup.

### 6.4 §9.9 Uncovered Risks is a highly distinctive invention

Forcing every script, review, and analysis to state "what was not tested," turning silent omissions into explicit open items, is enormously practical in team settings.

### 6.5 The three-tier scorecard makes "does this test count?" decidable

The Critical / Standard / Hygiene tiers quantify "is this script safe?" into a trackable state instead of a gut feeling.

### 6.6 Bottleneck attribution separates "service problem" from "test artifact"

Breaking out "test-method errors" as a distinct third tier specifically prevents misattributing test-rig issues — generator OOM, cross-network latency — as service bottlenecks.

## 7. When to Use It, and When Not to Force It

| Scenario | Suitable? | Reason |
|----------|-----------|--------|
| Writing load-test scripts and defining SLOs for an HTTP service | Very suitable | This is the core scenario |
| Reviewing the quality of an existing load-test script | Very suitable | Review is exactly where its increment was largest in the evaluation (+62.5pp) |
| Analyzing results, locating bottlenecks | Suitable | Useful, but the base model is already strong here, so the increment is smaller |
| Capacity planning | Suitable | Deep depth escalates the load step by step from smoke to breakpoint |
| A single question such as "k6 or vegeta?" | Suitable | Advise mode answers it directly, without a full report |
| Exploratory runs without an SLO, such as measuring a baseline or finding the ceiling | Suitable | They are allowed, but the result cannot be reported as pass or fail |
| Investigating latency / throughput in a production incident | Suitable | The three-tier bottleneck attribution is well targeted |
| gRPC services, `wrk` / Lua scripts, distributed k6 | Partly suitable | The method applies, but there are no reference patterns for them |
| Function-level micro-benchmarks | Not suitable | Hand off to `go-benchmark` |
| Database-only benchmarks, browser / UI performance | Not suitable | Beyond service-level load testing |
| Chaos-engineering fault injection, infrastructure provisioning | Not suitable | Out of scope |

One expectation to set: in the evaluation, `load-test` had the highest context and runtime overhead of the skills it was compared against (about 107% more tokens per run), because it had to read `SKILL.md` and long reference files. How much is loaded depends on the depth: Lite needs no reference file, Standard loads the one that fits the task, and Deep loads all three. For a quick smoke check, the Lite depth is enough — there is no need to spin up the heavy workflow every time. Some requests call for more: several endpoints or authentication need at least Standard, and a soak or breakpoint test needs Deep.

## 8. Conclusion

The real strength of `load-test` is not that it writes a k6 script faster, but that it freezes the parts of load testing that most easily become box-ticking: define the SLO before any verdict, let the SLO drive the scenario and the script, and at the same time bring the load model, the load generator's own resource health, percentile discipline, warmup separation, cache bias, bottleneck attribution, and "what was not tested" all under constraint — ending in two auditable verdicts: an SLO verdict on the service, and a three-tier scorecard on whether the test itself can be trusted.

By design, the skill clearly embodies one principle: **the key to a high-quality load test is not running larger traffic, but making every test able to state its own pass criterion, how the load was modeled, whether the numbers are statistically sound, whether the bottleneck lies in the service or the test rig, and which risks this run simply did not cover.** That is why it fits writing scripts, reviewing scripts, and pre-release performance validation especially well — while for pure results analysis it is mostly helping you complete the structure and surface blind spots, rather than supplying knowledge you did not already have.

## 9. Document Maintenance

This document should be updated whenever:

- The gates, modes, depth selection, degradation modes, checklist, scenario/tool selection, anti-example catalog, three-tier scorecard, or output contract in `skills/load-test/SKILL.md` change.
- The key patterns, load-model and threshold rules, memory model, or bottleneck-attribution method in `skills/load-test/references/k6-patterns.md`, `vegeta-patterns.md`, or `analysis-guide.md` change.
- The tested behavior or the known gaps recorded in `skills/load-test/scripts/tests/COVERAGE.md` change.
- The core results backing this document (scores, trigger accuracy, with/without-skill deltas, etc.) in `evaluate/load-test-skill-eval-report.md` or `evaluate/load-test-skill-eval-report.zh-CN.md` change.

Review quarterly; if the SLO gate, scenario definitions, scorecard structure, or trigger-condition description of `load-test` undergoes a noticeable refactor, review immediately.

## 10. Related Reading

- `skills/load-test/SKILL.md`
- `skills/load-test/references/k6-patterns.md`
- `skills/load-test/references/vegeta-patterns.md`
- `skills/load-test/references/analysis-guide.md`
- `skills/load-test/scripts/tests/COVERAGE.md`
- `outputexample/load-test/checkout-load-test.js`
- `outputexample/load-test/checkout-load-test-analysis.md`
- `evaluate/load-test-skill-eval-report.md`
- `evaluate/load-test-skill-eval-report.zh-CN.md`