# Benchmark Patterns Reference

Deep-dive patterns for benchmark code. The sink pattern, basic templates, and benchstat workflow are documented in SKILL.md. Load this file when you need `b.*` API details, sub-benchmark shapes, per-iteration setup/teardown, or throughput reporting.

---

## b.* API Quick Reference

| Method | Purpose | Notes |
|--------|---------|-------|
| `b.N` | Loop iteration count | Use `for i := 0; i < b.N; i++` (all versions) or `for range b.N` (Go 1.22+: range over an integer) |
| `b.ResetTimer()` | Restart the clock | Call after one-time setup |
| `b.StopTimer()` | Pause timing | Use for per-iteration teardown |
| `b.StartTimer()` | Resume timing | Pair with StopTimer |
| `b.ReportAllocs()` | Enable alloc reporting | Same as `-benchmem` for this benchmark only |
| `b.SetBytes(n)` | Set bytes/op denominator | Enables MB/s reporting |
| `b.ReportMetric(v, unit)` | Add custom metric | e.g. `b.ReportMetric(float64(hits)/float64(total), "hit-rate")` |
| `b.Run(name, f)` | Sub-benchmark | Creates `BenchmarkXxx/name` in output |
| `b.RunParallel(f)` | Parallel benchmark | `f` receives `*testing.PB`; use `pb.Next()` as loop condition |
| `b.Cleanup(f)` | Register cleanup | Runs after benchmark, including sub-benchmarks |
| `b.Skip(...)` | Skip this benchmark | Useful for platform-specific benchmarks |
| `b.TempDir()` | Temp dir | Cleaned up automatically |

---

## Sub-Benchmarks

### Input size table (O(n) functions)
```go
func BenchmarkEncode(b *testing.B) {
    sizes := []struct {
        name string
        n    int
    }{
        {"64B", 64},
        {"1KB", 1024},
        {"64KB", 64 * 1024},
        {"1MB", 1024 * 1024},
    }
    for _, tc := range sizes {
        b.Run(tc.name, func(b *testing.B) {
            data := makeData(tc.n)
            b.SetBytes(int64(tc.n))
            b.ResetTimer()
            for i := 0; i < b.N; i++ {
                sinkBytes = Encode(data)
            }
        })
    }
}
```

### Comparing two implementations

Name the variants `key=value`. benchstat compares *columns*, and only a `key=value` component of
a sub-benchmark name can become one: `-col /impl` turns `impl=plus` and `impl=builder` into two
columns with a `vs base` and a p-value. Named plain `plus` / `builder`, the same file gives two
unrelated rows and no comparison at all.

```go
func BenchmarkConcat(b *testing.B) {
    input := strings.Repeat("x", 100)
    b.Run("impl=plus", func(b *testing.B) {
        b.ResetTimer()
        for i := 0; i < b.N; i++ {
            var s string
            for j := 0; j < 10; j++ { s += input }
            sinkString = s
        }
    })
    b.Run("impl=builder", func(b *testing.B) {
        b.ResetTimer()
        for i := 0; i < b.N; i++ {
            var sb strings.Builder
            sb.Grow(len(input) * 10)
            for j := 0; j < 10; j++ { sb.WriteString(input) }
            sinkString = sb.String()
        }
    })
}
```

```bash
go test -bench=BenchmarkConcat -benchmem -count=10 -run='^$' ./pkg/mypkg | tee concat.txt
benchstat -col /impl concat.txt
```

```
          │     plus     │               builder               │
          │    sec/op    │   sec/op     vs base                │
Concat-10   513.75n ± 4%   99.70n ± 4%  -80.59% (p=0.000 n=10)

          │    plus    │              builder               │
          │ allocs/op  │ allocs/op   vs base                │
Concat-10   9.000 ± 0%   1.000 ± 0%  -88.89% (p=0.000 n=10)
```

<!-- measured: go1.26.1 darwin/arm64, Apple M4, 2026-12-07 -->

The first column named in the file (`plus`) is the base. `-count=10` runs all ten `plus` samples
before the first `builder` sample (checked in the run above), which is the sequential shape
interleaving exists to avoid — so this form suits differences well above the noise floor. For a
close call, put the variants in two binaries and interleave them (`benchstat-guide.md`).

---

## Choosing the Loop Form

On Go ≥ 1.26 `for b.Loop()` is the default: it starts the timer at the first call, stops it when
it returns false, and keeps the body from being optimised away — so neither `b.ResetTimer()` nor
a sink is needed. Three exceptions:

**1. Sub-nanosecond operations.** `b.Loop()` costs a real call per iteration. Measured on an
Apple M4, Go 1.26:

```
BenchmarkLoopEmpty-10       1.724 ns/op    ← empty for b.Loop() {}
BenchmarkClassicEmpty-10    0.2281 ns/op   ← empty for i := 0; i < b.N; i++ {}
```

Roughly 1.5 ns of harness per iteration. If the operation under test is in that range, the
harness dominates — use the classic loop and subtract a baseline:

```go
// Measure the harness itself, then subtract it from the real result.
func BenchmarkAddBaseline(b *testing.B) {
    for i := 0; i < b.N; i++ { // empty body, same loop shape
    }
}

var sinkInt int

func BenchmarkAdd(b *testing.B) {
    for i := 0; i < b.N; i++ {
        sinkInt = add(i, 3)
    }
}
```

Report `BenchmarkAdd − BenchmarkAddBaseline`. Why this matters concretely — the same cheap
function, three ways:

```
BenchmarkClassicEmpty-10      0.2281 ns/op   ← baseline
BenchmarkClassicDiscard-10    0.2258 ns/op   ← `_ = add(...)`: EQUAL to baseline, call eliminated
BenchmarkClassicSink-10       0.2882 ns/op   ← sink: above baseline, call survives
```

Without the baseline row, `0.2258` and `0.2882` look like the same measurement. The baseline is
what proves the discard version measured nothing.

**2. Inside `b.RunParallel`** — `b.Loop()` is not usable; `pb.Next()` is the loop condition.

**3. Go 1.24–1.25, when allocations are the question.** `b.Loop` arrived in 1.24, but the way it
keeps calls alive changed in 1.26. `go doc testing.B.Loop` on 1.25: *"Currently, this is
implemented by disabling inlining of functions called in a b.Loop loop."* On 1.26: *"…a compiler
transformation that wraps such variables with a runtime.KeepAlive intrinsic call."* Without
inlining, escape analysis cannot see that a small constructor's result stays local, so the
benchmark reports an allocation production code never makes. The probe:

<!-- probe: bloop-inlining -->
```go
type T struct{ a [4]int }

// newT is inlinable; once inlined, &T{} does not escape and stays on the stack.
func newT(i int) *T {
    t := &T{}
    t.a[0] = i
    return t
}

func BenchmarkInlineLoop(b *testing.B) {
    i := 0
    for b.Loop() {
        sinkInt = newT(i).a[0]
        i++
    }
}

func BenchmarkInlineClassic(b *testing.B) {
    for i := 0; i < b.N; i++ {
        sinkInt = newT(i).a[0]
    }
}
```

| Toolchain | `for b.Loop()` | classic `b.N` loop |
|---|---|---|
| go1.25.10 | 32 B/op, 1 allocs/op | 0 B/op, 0 allocs/op |
| go1.26.1 | 0 B/op, 0 allocs/op | 0 B/op, 0 allocs/op |
| go1.27.4 | 0 B/op, 0 allocs/op | 0 B/op, 0 allocs/op |

<!-- measured: go1.25.10, go1.26.1, go1.27.4 darwin/arm64, Apple M4, 2026-12-07 -->

Time moves with it: on go1.25.10 the `b.Loop` form measured ~11 ns/op against ~0.26 ns/op for
the classic loop. So on 1.24–1.25, measure `allocs/op` and small inlinable calls with the classic
loop and a sink; `b.Loop` is still fine there for work that is not inlined into the loop anyway.
1.24 is not in the table — no 1.24 toolchain was available to measure — so treat it like 1.25
until it is measured.
`test_doc_execution.py` re-runs this probe on every toolchain in the table that is in the local
module cache and fails if the figures above stop matching.

---

## Multi-Return Sinks

A store to a package-level variable cannot be elided, so **one** sink is enough to keep a
multi-return call alive:

```go
var sinkBytes []byte

func BenchmarkMarshal(b *testing.B) {
    input := buildInput()
    for b.Loop() {
        sinkBytes, _ = json.Marshal(input) // sufficient: the store to sinkBytes is observable
    }
}
```

Sink the error too only when you want it inspected — e.g. to fail the benchmark on an
unexpected error, which is worth doing when a silent error path would make the benchmark
measure the cheap failure branch instead of the real work:

```go
func BenchmarkMarshal(b *testing.B) {
    input := buildInput()
    for b.Loop() {
        out, err := json.Marshal(input)
        if err != nil {
            b.Fatal(err) // otherwise you may be benchmarking the error return
        }
        sinkBytes = out
    }
}
```

Under `b.Loop()` no sink is required at all; keep one only if you also want the value inspected.

---

## When a Sink Changes `B/op`

A value stored in a package-level variable has to live on the heap. When the call is inlined and
its result could have stayed on the stack, that allocation comes from the sink and not from the
function. Measured in a classic loop, with `newT` from the probe in §Choosing the Loop Form:

| Loop body | `newT` inlined | `newT` marked `//go:noinline` |
|---|---|---|
| `sinkT = newT(i)` | 32 B/op, 1 allocs/op | 32 B/op, 1 allocs/op |
| `sinkInt = newT(i).a[0]` | 0 B/op, 0 allocs/op | 32 B/op, 1 allocs/op |

<!-- measured: go1.25.10, go1.26.1, go1.27.4 darwin/arm64, Apple M4, 2026-12-29 -->

Sink the whole value only if real callers keep it. If they use it locally, call the function in
`b.Loop()` without a sink (Go ≥ 1.26), or sink one field of it in a classic loop and read only
`B/op` and `allocs/op` from that run: the compiler can drop the work that does not feed the
field, so `ns/op` may cover only part of the function.

---

## Parallel Benchmarks

**The ordinary package-level sink becomes a data race here.** Inside `b.RunParallel`, the body
runs on N goroutines concurrently; `sinkAny, _ = cache.Get(...)` has every one of them writing
the same variable. `go test -race -bench=.` fails with `WARNING: DATA RACE`, so the benchmark
cannot be run under the race detector at all — and a racy benchmark is not a valid measurement.

Writing the shared variable *after* the loop does not fix it either: each goroutine still
performs that write.

```go
// BAD: shared sink written from every goroutine — fails under -race
func BenchmarkCacheGet(b *testing.B) {
    b.RunParallel(func(pb *testing.PB) {
        for pb.Next() {
            sinkAny, _ = cache.Get("key-42")
        }
    })
}

// GOOD: goroutine-local accumulation, single atomic publish per goroutine
var sinkTotal atomic.Int64

func BenchmarkCacheGet(b *testing.B) {
    cache := NewCache(1000)
    populateCache(cache)
    b.ResetTimer()
    b.RunParallel(func(pb *testing.PB) {
        var acc int // local: nothing shared while the timer runs
        for pb.Next() {
            v, _ := cache.Get("key-42")
            acc += len(v)
        }
        sinkTotal.Add(int64(acc))
    })
}

// GOOD (alternative): no accumulator, keep the last value alive
func BenchmarkCacheGetKeepAlive(b *testing.B) {
    cache := NewCache(1000)
    populateCache(cache)
    b.ResetTimer()
    b.RunParallel(func(pb *testing.PB) {
        var local any
        for pb.Next() {
            local, _ = cache.Get("key-42")
        }
        runtime.KeepAlive(local)
    })
}
```

Pick the accumulator when the result is cheap to reduce (length, sum, hash);
pick `runtime.KeepAlive` when the result is a struct or pointer you do not want to touch.

`b.Loop()` is **not** usable inside `RunParallel` — `pb.Next()` is the loop condition there.

Control goroutine count: `go test -bench=BenchmarkCacheGet -benchmem -cpu=1,2,4,8`

Always run parallel benchmarks under the race detector once:
`go test -race -bench=BenchmarkCacheGet -benchtime=100x -run='^$' .`
A benchmark that cannot survive `-race` is measuring undefined behaviour.

---

## Per-Iteration Setup/Teardown

Use `b.StopTimer` / `b.StartTimer` when you must reset state between iterations:

```go
func BenchmarkInsert(b *testing.B) {
    db := openTestDB(b)
    for i := 0; i < b.N; i++ {
        b.StopTimer()
        db.Exec("TRUNCATE t")
        b.StartTimer()
        sinkErr = db.Exec("INSERT INTO t VALUES (?)", generateRow())
    }
}
```

> `StopTimer/StartTimer` adds overhead itself. If per-iteration reset is cheap, prefer regenerating the value without stopping the timer.

---

## Reading the Output Line

```
BenchmarkEncode/4096B-8   50000   24800 ns/op   8192 B/op   12 allocs/op
                      │       │         │            │             └─ heap allocs per call
                      │       │         │            └─ bytes allocated per call
                      │       │         └─ nanoseconds per call
                      │       └─ iterations run
                      └─ GOMAXPROCS (number of logical CPUs used)
```

`B/op` and `allocs/op` only appear with `-benchmem` (or `b.ReportAllocs()` on that
benchmark). Their absence means they were not measured — not that they are zero.

---

## Throughput Benchmarks (b.SetBytes)

`b.SetBytes(n)` makes the framework report `MB/s`:

```go
func BenchmarkCompress(b *testing.B) {
    data := makePayload(64 * 1024)
    b.SetBytes(int64(len(data)))
    b.ResetTimer()
    for i := 0; i < b.N; i++ {
        sinkBytes, sinkErr = compress(data)
    }
}
```

Output: `BenchmarkCompress-8   2000   850000 ns/op   77.10 MB/s   65792 B/op   2 allocs/op`

`MB/s` is `bytes per op ÷ ns/op × 1000` with MB = 10⁶ bytes: 65536 B in 850000 ns is 77.10 MB/s.
