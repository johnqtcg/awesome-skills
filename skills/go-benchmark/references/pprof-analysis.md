# pprof Analysis Reference

Deep-dive for generating and interpreting pprof profiles. SKILL.md summarises `-alloc_objects` vs `-alloc_space`; the `sync.Pool` recipe lives in `optimization-patterns.md` §1. Load this file when interpreting flame graphs, using CLI commands, or diagnosing mutex/block contention.

---

## Profile Types

| Profile | Flag | Measures | Use When |
|---------|------|----------|----------|
| CPU | `-cpuprofile` | Where goroutines spend CPU time (~100 Hz sampling) | High `ns/op`, CPU-bound code |
| Memory | `-memprofile` | Heap allocations (cumulative) | High `allocs/op` or `B/op` |
| Mutex | `-mutexprofile` | Mutex contention wait time | Parallelism doesn't scale |
| Block | `-blockprofile` | Waits on synchronization: channel send/receive, `select`, `sync.Mutex` / `RWMutex` / `WaitGroup` / `Cond` — **not** `time.Sleep`, file or network I/O | Goroutine stalls |

---

## Generating Profiles

Every profile flag takes **exactly one package**. With a pattern that matches several —
`./...`, or `./pkg/...` over a tree — `go test` stops before running anything:
`cannot use -cpuprofile flag with multiple packages` (the same for `-memprofile`, `-blockprofile`
and `-mutexprofile`). Name the package that holds the benchmark; for several packages, run one
command per package and give each profile its own file name.

```bash
# CPU only (use -run=^$ to skip unit tests)
go test -bench=BenchmarkEncode -benchmem -count=1 \
    -cpuprofile cpu-encode-before.prof -run=^$ ./pkg/mypkg

# Memory only
go test -bench=BenchmarkEncode -benchmem -count=1 \
    -memprofile mem-encode-before.prof -run=^$ ./pkg/mypkg

# Both at once
go test -bench=BenchmarkEncode -benchmem -count=1 \
    -cpuprofile cpu-encode-before.prof -memprofile mem-encode-before.prof -run=^$ ./pkg/mypkg

# Differential: capture before and after separately
go test -bench=. -count=1 -memprofile mem-before-pool.prof -run=^$ ./pkg/mypkg
# ... apply optimization ...
go test -bench=. -count=1 -memprofile mem-after-pool.prof -run=^$ ./pkg/mypkg
go tool pprof -http=:6060 -alloc_objects -diff_base mem-before-pool.prof mem-after-pool.prof
```

In the diff view: **red** = regression, **green** = improvement, **gray** = unchanged.

---

## Web UI Tabs

```bash
go tool pprof -http=:6060 cpu-encode-before.prof
```

| Tab | Best for |
|-----|----------|
| **Top** | Quick overview; sort by `flat` for self-cost, `cum` for call chains |
| **Flame Graph** | Call stack visualization; find wide boxes |
| **Graph** | Directed call graph with edge weights |
| **Source** | Per-line sample counts (`list FuncName`) |

---

## CLI Commands

```bash
go tool pprof mem-encode-before.prof
(pprof) top          # Top 10 by self (flat) cost
(pprof) top -cum     # Top 10 by cumulative cost (includes callees)
(pprof) top20
(pprof) list FuncName   # Per-line annotation (regex)
(pprof) weblist FuncName
(pprof) disasm FuncName # Assembly with sample annotations
```

**Reading `top` output:**
- `flat` = samples where this function was on top of the stack (self-cost)
- `cum` = samples where this function was anywhere in the stack
- High `cum`, low `flat` → bottleneck is in callees, not this function itself

---

## Reading Flame Graphs

- **X-axis** = share of samples. Wider = more cost. Not wall-clock order.
- **Y-axis** = call depth. In `go tool pprof -http` the root is at the **top** and each callee
  hangs **below** its caller; callers of a selected frame are drawn above it. The pprof source
  (`internal/driver/html/stacks.js`) renders callees downward and pins the root row to the top.
  `flamegraph.pl`-style images draw the same data root-at-bottom, so check which tool made the
  picture before reading "up" or "down".
- **Self cost** = the strip at the left end of a box that its children do not cover; pprof leaves
  that gap deliberately. A wide box with little underneath it is the hotspot itself.
- **Deep narrow stack** = long call chain; look for the widest box along it.

**Signals to look for:**
- `runtime.mallocgc` prominent in CPU profile → allocation pressure causing CPU overhead
- `runtime.gcBgMarkWorker` consuming samples → reduce allocations
- `runtime.chanrecv` / `runtime.chansend` → channel contention
- `sync.(*Mutex).Lock` → lock contention (also check mutex profile)

---

## Alloc Hotspot Patterns

Open with `-alloc_objects` (see SKILL.md), then in **Source** tab use `list FuncName`.

| Signature in pprof | Fix |
|-------------------|-----|
| `runtime.makeslice` inside loop | Pre-allocate outside loop or use `sync.Pool` (`optimization-patterns.md` §1) |
| `runtime.slicebytetostring` | Avoid `string([]byte)`; `unsafe.String` only under its contract (`optimization-patterns.md` §4) |
| `runtime.convT` / `runtime.convTslice` | Avoid `any` boxing in hot path |
| `fmt.(*pp).doPrintf` | Replace `fmt.Sprintf` with `strconv` or pre-formatted strings |
| `runtime.growslice` | Pre-size: `make([]T, 0, expectedCap)` |

---

## Escape Analysis

Predict which allocations will appear before profiling:

```bash
go build -gcflags="-m" ./pkg/... 2>&1 | grep "escapes to heap"
go build -gcflags="-m=2" ./pkg/... 2>&1   # verbose: shows reasoning
```

| Escape reason | Fix |
|--------------|-----|
| Assigned to interface | Pass concrete type directly |
| Returned pointer (small struct) | Return value, not pointer |
| Closure captures variable | Pass as parameter instead |
| `fmt.Sprintf` args | `strconv.Itoa(n)` or `strconv.AppendInt` |

---

## Heap Profile: the Four Views

A Go heap profile carries four sample types. `runtime/pprof` documents `-inuse_space` as the
default.

| Flag | Measures | Use for |
|---|---|---|
| `-alloc_objects` | allocation **count** since process start, including everything already freed | GC pressure — the churn rate |
| `-alloc_space` | allocated **bytes** since process start, including everything already freed | which call sites move the most bytes |
| `-inuse_objects` | objects **live** at the sample | retention: how many objects are still held |
| `-inuse_space` | bytes **live** at the sample | closest available answer to "how big is the heap" |

**`alloc_*` is a lifetime total, not a footprint.** Code that allocates and immediately discards
1 KB a million times reports roughly 1 GB of `alloc_space` while the live heap never exceeds a
few KB. Reading `alloc_space` as "memory used" is the single most common misreading of a Go heap
profile, and it sends you optimising churn when the complaint was residency (or vice versa).

**None of the four is RSS.** Resident set size also includes the runtime's own structures,
goroutine and OS thread stacks, spans that are free but not yet returned to the OS, and anything
allocated through cgo. A heap profile showing 300 MB live against 4 GB RSS is not a
contradiction and not necessarily a leak — see the OS for RSS (`ps`, `/proc/<pid>/status`).

Pick by the question being asked:

| Complaint | Flag |
|---|---|
| "GC runs constantly" / "it's slow" | `-alloc_objects` |
| "one call site allocates enormous buffers" | `-alloc_space` |
| "the process is too big" / "memory grows" | `-inuse_space` |

---

## Profiling a Running Program

The Scope Gate sends you here when there is no benchmark yet: profiling `go test -bench`
before any benchmark exists is circular, so the first profile comes from the program
itself. Expose the endpoint, then pull a profile over HTTP — no test binary involved.

```go
import _ "net/http/pprof" // registers /debug/pprof/* on http.DefaultServeMux

func main() {
    // Internal port only. DefaultServeMux is shared, so importing this package on your
    // public listener exposes heap contents and goroutine stacks to anyone who can reach it.
    go func() { log.Println(http.ListenAndServe("127.0.0.1:6060", nil)) }()
    // ... the real server ...
}
```

```bash
# CPU: a 30-second sample of live traffic
go tool pprof -http=:6061 'http://127.0.0.1:6060/debug/pprof/profile?seconds=30'

# Heap: live bytes right now — the view that answers "why is this process big"
go tool pprof -http=:6061 'http://127.0.0.1:6060/debug/pprof/heap'

# Goroutine dump, readable without the UI
curl -s 'http://127.0.0.1:6060/debug/pprof/goroutine?debug=2' | head -50
```

- **The heap endpoint carries all four sample types**, so the `-alloc_*` / `-inuse_*` flags
  above apply unchanged to a profile fetched this way.
- **`?seconds=N` blocks for N seconds** and returns nothing before then. A short sample of a
  bursty service profiles whichever burst it happened to land in; take several.
- **Mutex and block profiles are empty over HTTP until the rates are set** —
  `runtime.SetMutexProfileFraction` / `SetBlockProfileRate`, which is the service-side
  `init()` case described below. Unlike `go test`, nothing sets them for you here.
- Save the fetched profile if you want to diff it later:
  `go tool pprof -proto 'http://…/heap' > heap-before-pool.prof`.

---

## Profile-Guided Optimization (Go 1.21+)

A CPU profile is not only a diagnosis — the compiler will consume it. This is the cheapest
win in this document: no code change, and you already produced the input in Phase 2.

```bash
# Any representative CPU profile: from a benchmark, or from the live endpoint above.
cp cpu-encode-before.prof default.pgo   # next to the main package
go build ./...                          # picked up automatically; -pgo=off disables
```

- The file must be named `default.pgo` and sit in the `main` package's directory; `go build`
  finds it with no flag. `-pgo=<path>` names one explicitly.
- Published gains are typically a few percent — real, and smaller than most source changes.
  Measure it the way you would measure any other change: two binaries, interleaved,
  `benchstat` (see `benchstat-guide.md`).
- **Feed it a profile from the workload you actually run.** A profile collected from a
  microbenchmark optimises for the microbenchmark; the inlining decisions it drives are only
  as representative as the samples behind them.
- Re-collect when the workload shifts. A stale `default.pgo` keeps steering the compiler at
  last quarter's hot path.

---

## Mutex & Block Profiling

**Under `go test` you do not enable these in code.** The testing package does it for you:
`-blockprofile` applies `-test.blockprofilerate` (default 1) via `runtime.SetBlockProfileRate`,
and `-mutexprofile` applies `-test.mutexprofilefraction` (default 1) via
`runtime.SetMutexProfileFraction` — see `src/testing/testing.go`, where both are set before the
run starts. Adding an `init()` duplicates that and hides the rate you are actually sampling at.

```bash
go test -bench=BenchmarkCacheGet -benchmem -count=1 -run=^$ \
    -mutexprofile mutex-cacheget-before.prof \
    -blockprofile block-cacheget-before.prof ./pkg/mypkg

go tool pprof -http=:6060 mutex-cacheget-before.prof   # time spent waiting for locks
go tool pprof -http=:6060 block-cacheget-before.prof   # where goroutines block
```

Change the rate with the flags, not with code:

```bash
# -blockprofilerate is in NANOSECONDS: about one sample per 10000 ns spent blocked, not
# "one event in 10000". Raise it to record less on a very hot path.
go test -bench=. -benchmem -run=^$ -blockprofile block-cacheget-sampled.prof -blockprofilerate=10000 ./pkg/mypkg
```

**An `init()` *is* the right tool for a long-running service**, which has no `go test` flags to
set the rate for it:

```go
// in a service binary, not a test
func init() {
    runtime.SetMutexProfileFraction(1) // report 1 in N contention events; 1 = every one
    runtime.SetBlockProfileRate(1)     // one sample per N ns spent blocked; 1 = every event
}
```

Both carry runtime cost at rate 1; in production sample far more sparsely.

- High `flat` on a specific `Lock` call → that lock is contended → reduce scope, use `sync.RWMutex`, or shard data
- `runtime.chanrecv` / `runtime.chansend` in block profile → channel is a bottleneck
- `time.Sleep`, file and network I/O never appear here — they are not synchronization waits. A
  goroutine that is slow because it sleeps or waits on I/O needs the execution trace (`-trace`).
