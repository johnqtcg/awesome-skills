# Anti-Examples: Common Fuzzing Mistakes

Nine concrete code patterns showing what NOT to do, with corrections.

### Mistake 1: Fuzzing a trivial function (Gate 1 failure)

```go
// BAD: trivial arithmetic — fuzz adds zero value over unit tests
func FuzzAdd(f *testing.F) {
	f.Add(1, 2)
	f.Fuzz(func(t *testing.T, a, b int) {
		got := Add(a, b)
		if got != a+b {
			t.Fatalf("Add(%d, %d) = %d", a, b, got)
		}
	})
}
// GOOD: don't fuzz — write table-driven unit tests instead.
```

### Mistake 2: Declaring an invariant, then dropping the result (Gate 3 / C2 failure)

The defect is the **mismatch**, not the missing `t.Fatal`. A harness that declared
round-trip or a domain constraint at the gate and then discards the value cannot fail for
the reason it was written.

```go
// BAD: the gate declared "output is always a valid Transform result", and the
// harness then throws the result away — the invariant is never checked.
f.Fuzz(func(t *testing.T, data []byte) {
	result, _ := Transform(data)
	_ = result // never checked
})
// GOOD: assert the invariant that was declared.
f.Fuzz(func(t *testing.T, data []byte) {
	result, err := Transform(data)
	if err != nil {
		return
	}
	if !isValid(result) {
		t.Fatalf("invalid result: %+v", result)
	}
})
```

**A no-panic / robustness harness is NOT this mistake.** If the declared oracle is "no
panic, hang, or OOM for any input", the runtime is the assertion and no `t.Fatal` is
required — state it in a one-line comment so the omission reads as deliberate. `No t.Fatal
is required` is the same wording SKILL.md `C2` and `applicability-checklist.md` use, on
purpose: this rule must read identically wherever an agent loads it.

```go
// OK: declared oracle is no-panic robustness; the fuzzer fails the target on any panic.
f.Fuzz(func(t *testing.T, data []byte) {
	_, _ = Transform(data)
})
```

See SKILL.md scorecard `C2` and `applicability-checklist.md` §Oracle Forms — C2 is graded
against the declared oracle, never by searching for an API token.

### Mistake 3: Skip rate explosion from decoding in the harness

```go
// BAD: decode the fuzz bytes, skip on error. Measured 98-99% skipped with 3 or 10 VALID
// seeds: the mutator edits bytes, and almost every edit breaks the JSON.
f.Fuzz(func(t *testing.T, data []byte) {
	var req Request
	if err := json.Unmarshal(data, &req); err != nil {
		t.Skip()
	}
	_, _ = ProcessRequest(req)
})
// GOOD: make the struct's fields the fuzz arguments (SKILL.md Template D), or compose
// non-native fields from native ones (advanced-tuning.md §Structured Input). Adding valid
// seeds does not help, and neither does go-fuzz-headers: both measured ≈98-99% skipped.
```

### Mistake 4: Missing size guard causes OOM

```go
// BAD: no bound, risk of OOM or pathological allocation spikes
f.Fuzz(func(t *testing.T, data []byte) {
	_, _ = ParseLargeBlob(data)
})
// GOOD: bound input before expensive parsing
```

### Mistake 5: Fuzzing global/external state

```go
// BAD: global/external state dominates behavior; results are non-deterministic
f.Fuzz(func(t *testing.T, data []byte) {
	_, _ = CreateOrder(context.Background(), db, data)
})
// GOOD: fuzz the pure validation layer and cover DB behavior with integration tests.
```

### Mistake 6: Time/random-based assertions

```go
// BAD: assertion depends on wall clock or randomness
f.Fuzz(func(t *testing.T, data []byte) {
	require.Equal(t, time.Now().Unix(), Parse(data).Timestamp)
})
// GOOD: assert structural properties and stable invariants only.
```

### Mistake 7: Dropping crash corpus or regression input

```go
// BAD: fix the bug but discard the crashing input
os.RemoveAll("testdata/fuzz/FuzzParseXxx")
// GOOD: keep the crashing corpus entry and replay it in CI.
```

### Mistake 8: A round-trip seed the codec cannot represent

The seed fails on **correct** code, so the harness is red before it has tested anything.
This one actually shipped in this skill's Template B.

```go
// BAD: encoding/json rewrites invalid UTF-8 to U+FFFD, so this seed can never round-trip.
f.Add("nul\x00and\xffbyte", int32(-1))
// got={A:nul and�byte} want={A:nul and\xffbyte}  -> FAIL on a correct implementation

// GOOD: awkward but representable — NUL, a combining mark, and an astral rune all survive.
f.Add("nul\x00 combining é \U0001F30D", int32(-1))
```

Same class: a codec that drops sub-second precision, clamps integer width, or rejects NaN.
Keep seeds inside the representable domain and let the fuzzer explore outside it — an input
the codec legitimately rejects belongs behind `t.Skip()`, not an assertion.

Rule of thumb: every seed must pass against the correct implementation. If it does not, the
seed is wrong, not the code. Enforce it with `go test -run='^Fuzz' ./...` in CI — `go vet`
cannot see this, because the harness compiles perfectly.

### Mistake 9: `got != orig` on a normalizing codec

If a codec is *allowed* to canonicalize its input, raw equality reports a bug on every
correct normalization.

```go
// BAD: fails whenever the codec canonicalizes (Unicode NFC, key order, number format)
if got != orig { t.Fatalf("round-trip mismatch") }

// GOOD (option 1): compare canonical/semantic forms
if !semanticallyEqual(got, orig) { t.Fatalf(...) }

// GOOD (option 2): assert idempotence — normalization may happen once, never drift after
again, err := Decode(mustEncode(t, got))
if err != nil || again != got {
	t.Fatalf("round-trip not idempotent: %+v vs %+v", again, got)
}
```

**Order of preference — this is the same ruling SKILL.md §Template B states, and it must
read the same wherever you load it.** Idempotence is **strictly weaker** than a guarded
equality check: it forbids drift, not a one-shot wrong transform. Measured on Go 1.26.1
against a codec mutated to flip the sign of large integers, same seeds in both harnesses:
guarded equality **caught** it, the idempotent variant **missed** it — the corrupted value
re-encodes to itself, so pass 2 agrees with pass 1.

So: reach for a domain guard plus strict equality first (option 1 above, or
`utf8.ValidString`-style filtering); fall back to idempotence only when no guard can
express the contract. Idempotence beats raw `got != orig` on a normalizing codec, which is
the only comparison Mistake 9 is about — it does not beat the guard.
