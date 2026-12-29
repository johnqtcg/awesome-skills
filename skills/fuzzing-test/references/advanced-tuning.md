# Advanced Fuzz Tuning

Load this file only when diagnosing ineffective fuzz runs or runs that passed without fuzzing, debugging OOM/leak/flaky failures, or tuning fuzz performance.

## Coverage Feedback

### Evaluating Fuzz Effectiveness

**`-coverprofile` cannot be combined with `-fuzz`.** The toolchain rejects it outright
(verified on Go 1.26.1, same on 1.25.x):

```
$ go test -run=^$ -fuzz=^FuzzXxx$ -fuzztime=30s -coverprofile=fuzz_cover.out .
cannot use -coverprofile flag with -fuzz flag
```

So coverage analysis is **two steps**, not one — explore first, then profile what the
exploration produced:

```bash
# 1. EXPLORE. `-cover` (no profile) IS accepted with -fuzz and prints a console summary.
go test -run=^$ -fuzz=^FuzzXxx$ -fuzztime=30s -cover .

# 2. PROFILE by replaying the corpus. `-run` mode takes every coverage flag.
#    This covers the committed corpus in testdata/fuzz; add the cached interesting
#    inputs first if you want the exploration's reach (see below).
go test -run='^FuzzXxx$' -coverprofile=fuzz_cover.out .

go tool cover -func=fuzz_cover.out | grep -E "total:|<target_package>"
go tool cover -html=fuzz_cover.out -o fuzz_cover.html
```

To profile what the *fuzzer* reached rather than only the committed corpus, copy the
cached inputs into the corpus directory before step 2:

```bash
CACHE="$(go env GOCACHE)/fuzz/<module>/<pkg>/FuzzXxx"
mkdir -p testdata/fuzz/FuzzXxx && cp "$CACHE"/* testdata/fuzz/FuzzXxx/   # do NOT commit these
go test -run='^FuzzXxx$' -coverprofile=fuzz_cover.out .
```

Those copies are throwaway analysis inputs. What belongs in git: SKILL.md §Corpus Management.

### Signs of Ineffective Fuzzing

| Symptom | Likely Cause | Action |
|---------|-------------|--------|
| Coverage plateaus quickly (<60%) | Harness `t.Skip` rate too high or input guards too restrictive | Measure the skip rate (below); relax guards; build struct inputs from native arguments (§Structured Input) |
| Coverage plateaus at high % but no bugs | Target is well-tested already | Increase fuzz budget or accept current coverage |
| Fuzz runs but only hits error-return paths | All seeds fail early validation | Add valid seed inputs via `f.Add(...)` |
| Very slow iterations (<100/sec) | Target is expensive per call | Add tighter size bounds, profile the target, consider `High` cost class |

### Skip Rate Monitoring

If `t.Skip()` fires on >50% of iterations, the fuzzer is wasting effort — and go never tells
you: the fuzz status line counts executions, not skips, and `-v` lists only skipped *seeds*.
Measure it with a temporary file next to the harness:

```go
// skiprate_test.go — temporary instrumentation; delete it after measuring.
package yourpkg

import (
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"sync/atomic"
	"testing"
)

var skipRateRuns, skipRateSkips atomic.Int64

// countSkip must be the first statement in the f.Fuzz body: `defer countSkip(t)`.
// A deferred call still runs after t.Skip, and t.Skipped reports it.
func countSkip(t *testing.T) {
	n := skipRateRuns.Add(1)
	if t.Skipped() {
		skipRateSkips.Add(1)
	}
	dir := os.Getenv("SKIPRATE_DIR")
	if dir == "" || (n&(n-1) != 0 && n%10000 != 0) {
		return
	}
	// One file per fuzz worker process, overwritten with that worker's running totals.
	line := fmt.Sprintf("%d %d\n", n, skipRateSkips.Load())
	_ = os.WriteFile(filepath.Join(dir, strconv.Itoa(os.Getpid())), []byte(line), 0o600)
}
```

Add `defer countSkip(t)` as the **first** statement of the `f.Fuzz` body, then:

```bash
dir="$(mktemp -d "${TMPDIR:-/tmp}/skiprate.XXXXXX")" &&
SKIPRATE_DIR="$dir" go test -run='^$' -fuzz='^FuzzXxx$' -fuzztime=20s . &&
cat "$dir"/* | awk '{n += $1; s += $2} END {if (n) printf "skip rate %.1f%% of %d inputs\n", 100*s/n, n; else print "nothing recorded"}'
```

Give `mktemp` its template: without one, macOS ignores `TMPDIR` and writes under
`/var/folders`, which an agent sandbox refuses. The `&&` chain stops at the first failure,
so a fuzz run that finds a bug prints the bug, not a rate.

Each worker writes its running totals at powers of two and every 10 000 inputs, so the sum
trails the newest inputs slightly — close enough to compare against 50%.

Measured with exactly this instrumentation — one run each, Go 1.26.1, darwin/arm64 (Apple
M-series), 10s and default workers unless noted. `test_templates_compile.py` re-measures the
50% side of the Template D and decode-and-skip rows on every run; the exact percentages are
this machine's.

| Harness | Skip rate |
|---|---|
| Template A (size guard only) | 0.0% |
| Template B (size guard + UTF-8 domain guard) | 5.0% |
| Template C (`sep == ""` + size guard) | 4.1% |
| Template D (fields as fuzz arguments) | 0.0% |
| `[]byte` + `json.Unmarshal` + `t.Skip()` on error, 3 valid seeds | 98.9% and 99.4% |
| the same with 10 valid seeds (20s, one worker) | 98.2% |
| the §Structured Input `Order` via `go-fuzz-headers` `GenerateStruct`, skip on error | 98.2% and 98.8% |

**More valid seeds do not fix a decode-and-skip harness.** The mutator edits bytes, and
almost every byte edit breaks the JSON whatever the seeds were. Remove the decode step
instead — §Structured Input below.

## Troubleshooting

### Passed Without Fuzzing

`go test -fuzz` exits 0 in every case below, although the fuzzer generated no input (each one
run on Go 1.26.1). SKILL.md §Execution Integrity Gate says what proves a real run; for a script,
use the `awk` check in `ci-strategy.md` §One Target Per `-fuzz` Invocation.

| Output | Cause |
|---|---|
| `testing: warning: no fuzz tests to fuzz`, then `PASS` | `-fuzz` matches no target: the name is misspelled, or `-skip` hides it |
| `PASS`, with no `fuzz:` line and no warning | The package has no fuzz target, or the harness calls `f.Skip` before `f.Fuzz` (`-v` prints the skip and its reason) |
| `? <pkg> [no test files]` | Wrong package, or a build tag excludes the file: pass `-tags` |
| `ok <pkg> … [no tests to run]` | `-fuzz=` is empty, for example from an unset shell variable |
| The last `fuzz:` line is `gathering baseline coverage: 1/3 completed` | `-fuzztime` ended while seeds and cached inputs were still being replayed (go can also fail this with `context deadline exceeded`) |
| `execs: 3 (…), new interesting: 0 (total: 3)` | Only the 3 inputs the run started with were executed. A count does this too: `-fuzztime=3x` with 3 seeds |

The status line does not name its target: an unanchored `-fuzz=FuzzParse` also matches
`FuzzParseHeader` if that is the only match. Anchor the name, or add `-v` and read
`--- PASS: FuzzParseHeader`.

A replay (`-run`) can pass without replaying, too. A misspelled target prints `[no tests to
run]`, and a misspelled corpus entry prints a plain `ok`. With `-v`, an entry that ran has its
own line, `--- PASS: FuzzXxx/<entry>`.

### Fuzz process OOM / killed

```go
// problem: unbounded allocation inside fuzz target
func FuzzDecode(f *testing.F) {
    f.Fuzz(func(t *testing.T, data []byte) {
        Decode(data) // may allocate huge buffers from crafted headers
    })
}

// fix: bound input size AND add allocation guard in production code
f.Fuzz(func(t *testing.T, data []byte) {
    if len(data) > 1<<16 { // 64KB max
        t.Skip()
    }
    Decode(data)
})
```

If OOM persists even with size bounds, the target may have amplification (e.g., decompression bomb). Add `runtime.MemStats` checks or fix the production code.

### Coverage not growing after initial burst

1. Check skip rate (see above).
2. Inspect uncovered branches with `-coverprofile` — are they behind input constraints the fuzzer can't reach?
3. Add targeted seed inputs that exercise uncovered paths.
4. If target has complex state setup, consider splitting into smaller fuzz targets per sub-function.

### Goroutine / resource leak under fuzz

Fuzz harness runs thousands of iterations in one process. Leaks accumulate:

```go
// problem: target opens resources not cleaned per iteration
f.Fuzz(func(t *testing.T, data []byte) {
    r := NewReader(data) // opens internal goroutine
    r.Parse()
    // r.Close() missing — goroutine leak × 10000 iterations
})

// fix: always close, use t.Cleanup
f.Fuzz(func(t *testing.T, data []byte) {
    r := NewReader(data)
    t.Cleanup(func() { r.Close() })
    r.Parse()
})
```

### Flaky fuzz failures

- Non-deterministic target (time, random, global state) → stub it, or fuzz the pure layer.
- Map iteration order → use `sort` before comparison.
- Floating-point comparison → use epsilon tolerance.
- Results still vary after stubbing → a soft warning (check 4), not a rejection: assert only
  what holds on every run, flag the non-determinism, and raise the cost class.

## Go Version Details

| Go Version | Fuzzing Capabilities |
|-----------|---------------------|
| < 1.18 | No native fuzzing — use `go-fuzz` (dvyukov) or skip. Judge by `go version` (effective toolchain), **not** by the `go` directive in `go.mod` — a `go 1.16` module fuzzes fine under a modern toolchain |
| 1.18+ | `testing.F` available, supported types: `[]byte`, `string`, `bool`, `int`/`uint` variants, `float32`/`float64` |
| 1.20+ | Current corpus layout and CI patterns apply as written here |
| 1.22+ | Per-iteration loop variables ([Go 1.22 release notes](https://go.dev/doc/go1.22)) — older examples that copy the loop variable no longer need to |
| 1.23+ | Range-over-function iterators are a **language feature** ([Go 1.23 release notes](https://go.dev/doc/go1.23)). In 1.22 they were a preview requiring `GOEXPERIMENT=rangefunc`, so a harness using them is not portable to 1.22 |

## Race Detection + Fuzz

```bash
# run fuzz with race detector — catches concurrent bugs
go test -run=^$ -fuzz=^FuzzXxx$ -fuzztime=30s -race .
```

Caveats:
- `-race` increases per-iteration cost ~2-10x — reduce `-fuzztime` accordingly.
- Race detector + fuzz is most valuable for targets that use goroutines internally.
- If the target is a pure function with no concurrency, `-race` adds cost with no benefit.
- Document it when `-race` is skipped because the package is too slow for a bounded fuzz
  window — an unexplained omission reads as an oversight.

## Fuzz Worker Parallelism

```bash
# control fuzz worker count (defaults to GOMAXPROCS)
GOMAXPROCS=4 go test -run=^$ -fuzz=^FuzzXxx$ -fuzztime=60s -parallel=4 .
```

Guidelines:
- For CPU-bound targets: `GOMAXPROCS = num_cores` (default).
- For memory-heavy targets: reduce `-parallel` to avoid OOM.
- CI runners: set explicit `-parallel=2` to avoid starving other jobs.

## Deserialization Cost in a Harness

Only relevant when a harness must decode its input. Prefer composing it (§Structured Input):
a harness that decodes and skips on error loses 98–99% of its inputs (§Skip Rate Monitoring),
which outweighs any per-op difference below. When decoding is unavoidable, these are the
measured costs:

| Method | Measured cost | When to use |
|--------|--------------|-------------|
| `encoding/binary.Read` | **57 ns/op**, 64 B, 2 allocs | Fixed-layout structs; highest `execs/sec` |
| `json.Unmarshal` | **441 ns/op**, 232 B, 5 allocs | Readable seeds, nested/optional fields — the default |
| `encoding/gob` (`NewDecoder` per input) | **5 293 ns/op**, 7 216 B, 163 allocs | Rarely worth it in a harness — see below |
| `go-fuzz-headers` `GenerateStruct` | ≈98% of inputs skipped on a nested struct | Not a way to lower the skip rate — see §Structured Input |

Conditions: Go 1.26.1, darwin/arm64 (Apple M4), one 4-field struct (`uint8,int32,uint32,uint16`),
`-benchmem -count=3`. **These are one machine's numbers — the ordering is the transferable
part, and even that depends on your struct.** Re-measure before optimising:

```bash
go test -run='^$' -bench=. -benchmem -count=5 . | tee bench.txt && benchstat bench.txt
```

Why `gob` loses here: a harness gets a fresh `[]byte` per iteration, so it builds a new
`gob.Decoder` and re-reads the type descriptor every time — 163 allocations against JSON's 5.
`gob` is fast on a long-lived stream, which a harness never has.

## Structured Input: Compose It From Native Arguments

Go fuzzes `string`, `[]byte`, the integer and float types, `bool`, `rune` and `byte`
directly, several arguments per target. A struct made of those needs no decoding — its
fields become the arguments (SKILL.md Template D). Build everything else from them:

```go
// Order has a slice, a map, an optional pointer and a nested struct.
func FuzzValidateOrder(f *testing.F) {
	f.Add("o-1", "red,blue", "sku-1", int64(2), true, int64(5), int64(3))
	f.Add("", "", "", int64(0), false, int64(0), int64(0))      // boundary: all zero
	f.Add("o-2", "x", "sku-2", int64(-1), true, int64(1), int64(9)) // burst above max

	f.Fuzz(func(t *testing.T, id, tags, sku string, qty int64, hasBurst bool, limit, burst int64) {
		if len(id)+len(tags)+len(sku) > 4096 {
			t.Skip()
		}
		o := Order{ID: id, Lines: map[string]int64{sku: qty}, Limit: Limit{Max: limit}}
		if tags != "" {
			o.Tags = strings.Split(tags, ",") // slice: cut one argument into elements
		}
		if hasBurst {
			o.Limit.Burst = &burst // optional field: a bool plus a value
		}
		err := ValidateOrder(o)
		if err == nil && o.Limit.Burst != nil && *o.Limit.Burst > o.Limit.Max {
			t.Fatalf("accepted burst %d above max %d", *o.Limit.Burst, o.Limit.Max)
		}
	})
}
```

No input is rejected, and each field is mutated on its own, which is what coverage guidance
needs. One key/value pair covers a map unless the target branches on its size; then add
pairs. Keep the argument list to what the target actually branches on.

**`go-fuzz-headers` is not the fix.** `GenerateStruct` reads every string and slice as a
4-byte big-endian length followed by that many bytes (`GetString` in `consumer.go`), so a
random length almost never fits the data that is left. Measured at
`v0.0.0-20240806141605-e8a1dd7889d6` on the `Order` above: 0 of 20 000 random inputs
(0–255 bytes) decoded, every one failing with `not enough bytes to create string`, and two
10s fuzz runs skipped 98.2% and 98.8%. The first field fails, so the struct stays empty even if the
harness ignores the error.

## Fuzz Performance Baseline

Before investing in long fuzz runs, establish a baseline:

```bash
go test -run=^$ -fuzz=^FuzzXxx$ -fuzztime=5s . | tail -3
# fuzz: elapsed: 6s, execs: 821941 (0/sec), new interesting: 31 (total: 242)
# PASS
# ok  	example.com/pkg	6.191s
```

`execs/sec` is execs ÷ elapsed, here 821941 / 6 ≈ 137 000. The rate in parentheses covers only
the time since the previous status line, so on the last line it is often 0.

| Metric | Healthy | Concern | Action |
|--------|---------|---------|--------|
| execs/sec | >1000 | <100 | Profile target, add size bounds |
| new interesting | Growing | Plateaued at 0 | Check seeds, relax guards |
| total interesting | >10 in 30s | <5 | Target may have low branch diversity |

If `execs/sec` is too low for meaningful exploration, simplify the harness before asking for
a longer fuzz window: a slow harness does not get better by running longer.
