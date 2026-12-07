# Optimization Patterns

Apply these patterns after profiling confirms the hotspot. Never pre-optimize without data.

## 1. sync.Pool for Short-Lived Allocations

Use when: `runtime.mallocgc` or `runtime.newobject` appears in CPU profile, object lifetime is bounded by a single request or call.

```go
var bufPool = sync.Pool{
    New: func() any { return &bytes.Buffer{} },
}

// maxPooled bounds what goes back in. A pooled *bytes.Buffer keeps its capacity, so one
// 50 MB payload leaves a 50 MB buffer in the pool for every worker that handled one — and
// the pool holds it across GC cycles. The optimisation added to reduce memory then pins it.
// fmt bounds its own printer cache the same way (fmt/print.go: a buffer over 64 KiB is not put back).
const maxPooled = 64 << 10

func process(data []byte) []byte {
    buf := bufPool.Get().(*bytes.Buffer)
    buf.Reset() // reset on get: a Put path that returns early cannot leave stale bytes
    defer func() {
        if buf.Cap() <= maxPooled {
            bufPool.Put(buf)
        } // else: drop it, let the GC reclaim the oversized buffer
    }()

    buf.Write(data)
    // ... processing ...
    result := make([]byte, buf.Len())
    copy(result, buf.Bytes())
    return result
}
```

**Reset on get or on put — pick one and keep it.** Resetting on get (above) is robust to a
`Put` path that returns early; resetting on put keeps the pool free of stale references, which
matters when the pooled object can hold pointers. Both are correct; mixing them within one
codebase is how an object ends up reset twice or not at all. This is the skill's only `sync.Pool`
recipe — SKILL.md points here rather than carrying a second copy that could drift.

**Benchmark check:** `-alloc_objects` should drop dramatically. If it doesn't, the pool isn't being hit (check Reset and Put paths).

**Caution:** pool objects may be collected by GC at any time; never store state that must survive across calls, and never return memory backed by a pooled object (copy out, as above). It pays off when what you avoid re-creating — the allocation plus any growth, such as a buffer's capacity — costs more than a `Get`/`Put` pair; `-benchmem` before and after is the check.

---

## 2. Pre-Allocation (Slice and Map)

Use when: `runtime.growslice` or `runtime.mapassign` appears in the profile.

```go
// BAD: grows repeatedly
func collect(items []Item) []string {
    var result []string
    for _, item := range items {
        result = append(result, item.Name)
    }
    return result
}

// GOOD: single allocation
func collect(items []Item) []string {
    result := make([]string, 0, len(items))
    for _, item := range items {
        result = append(result, item.Name)
    }
    return result
}
```

For maps: `make(map[K]V, expectedSize)` avoids bucket growth. Useful when the map will hold many entries.

---

## 3. Avoid Interface Boxing in Hot Paths

Use when: `runtime.convT` / `runtime.convTslice` / `runtime.convTstring` in profile.

```go
// COSTLY WHEN IT ESCAPES: boxing a string into any
func log(msg any) { /* ... */ }
log(item.Name)

// GOOD: concrete type or a dedicated overload — no boxing to reason about
func logString(msg string) { /* ... */ }
logString(item.Name)
```

**Boxing is not unconditionally an allocation.** Converting to an interface needs somewhere to
put the value, but escape analysis decides whether that is the heap or the stack. Measured on
Go 1.26 darwin/arm64:

| Case | Result |
|---|---|
| stored to a package-level `any` (escapes) | `16 B/op`, `1 allocs/op` |
| passed to a `//go:noinline` function that only reads it | `0 B/op`, `0 allocs/op` |

So the rule is "boxing that **escapes** allocates", not "boxing allocates". Confirm with
`go build -gcflags='-m'` (look for `escapes to heap` on the conversion) or `-benchmem` before
restructuring an API around it. The `runtime.convT*` entries in a profile are the reliable
signal, because those only appear for conversions that actually allocated.

Similarly: `fmt.Sprintf` in hot paths boxes every argument. Replace with `strconv`:

```go
// BAD: fmt.Sprintf boxes n into any — 24 B/op, 2 allocs/op measured
s := fmt.Sprintf("count=%d", n)

// GOOD: 0 allocs/op *while `s` stays on the stack*
var buf [32]byte
s := string(strconv.AppendInt(buf[:0], int64(n), 10))
// or, with nothing to escape at all:
b = strconv.AppendInt(b, int64(n), 10)
```

**The same escape caveat as boxing applies to this one.** `string([]byte)` is a conversion, and
escape analysis decides whether the result lives on the stack or the heap — so the line above is
not unconditionally allocation-free. Measured on go1.26.1 darwin/arm64 (Apple M4), identical
source both times:

| Where the result goes | Result |
|---|---|
| passed to a `//go:noinline` function that only reads it | `0 B/op`, `0 allocs/op` |
| stored to a package-level `string` (escapes) | `8 B/op`, `1 allocs/op` |

<!-- measured: go1.26.1 darwin/arm64, Apple M4, 2026-09-18 -->

Returning the string from the function, storing it in a struct that outlives the call, or putting
it in a channel all escape. If the value must escape, the conversion allocates and the win over
`fmt.Sprintf` is the *boxing and formatting* (2 allocs → 1), not zero. Check with
`go build -gcflags='-m'` rather than assuming either way.

---

## 4. String ↔ []byte Conversion

Use when: `runtime.slicebytetostring` or `runtime.stringtoslicebyte` in profile.

```go
// BAD: allocates on every call
func process(b []byte) string {
    return string(b) // allocates new string
}

// FASTER, WITH A CONTRACT: no copy — the string aliases b's memory
import "unsafe"
func process(b []byte) string {
    return unsafe.String(unsafe.SliceData(b), len(b))
}
```

This is not a drop-in fix. Go strings are immutable, and code everywhere relies on that — as map
keys, in caches, across goroutines. The aliased string changes under you if anyone writes to `b`
afterwards, which rules out exactly the buffers that show up in hot paths: a reused read buffer
(`bufio.Scanner.Bytes()`, a `[]byte` read into in a loop), a pooled buffer, a slice of a larger
array someone else owns. Use it only when `b` is freshly allocated, owned by this code, and never
written again while the string can be reached; otherwise keep `string(b)` and its one copy.

---

## 5. Escape Analysis Fixes

Run: `go build -gcflags="-m" ./pkg/... 2>&1 | grep "escapes to heap"`

| Escape reason | Fix |
|--------------|-----|
| Assigned to `any`/interface | Pass concrete type; add typed overloads |
| Returned pointer (small struct) | Return value copy instead of pointer |
| Closure captures loop variable | Pass variable as parameter to closure |
| `fmt.Sprintf` arg | `strconv.Itoa`, `strconv.AppendInt`, `[]byte` builder |
| Slice appended to interface slice | Use typed slice |

---

## 6. Reducing Lock Contention

Use when: `sync.(*Mutex).Lock` prominent in CPU or mutex profile.

- **Narrow lock scope**: move expensive work outside the locked section
- **Read-heavy workloads**: upgrade `sync.Mutex` to `sync.RWMutex`
- **Hot counter**: use `sync/atomic.Int64` instead of mutex-guarded `int64`
- **Per-key sharding**: split a global map into N shards, each with its own lock

```go
// Shard example for high-contention cache
const numShards = 64

type ShardedCache struct {
    shards [numShards]struct {
        sync.RWMutex
        data map[string]any
    }
}

func (c *ShardedCache) shard(key string) int {
    h := fnv.New32a()
    h.Write([]byte(key))
    // Reduce while still unsigned. `int(h.Sum32()) % numShards` is negative on a 32-bit
    // platform for every hash >= 2^31 — about half the keys — and the index then panics.
    return int(h.Sum32() % numShards)
}
```