# Killer Case Patterns — Go Code Templates

> Referenced from [SKILL.md](../SKILL.md). Each pattern carries a defect hypothesis, test code, a critical assertion, and a `Kill check:` comment.
>
> The `Kill check:` sentence inside each template is a **code comment** binding the case to its hypothesis — it states what the injected defect must do, not that it was done. The `Kill: Verified` / `Kill: Unverified` label is the *result*, and it belongs in the **report**, never in the comment: a comment cannot know whether anyone ran anything. See § Verifying the Kill at the end of this file for how to obtain it.
>
> There is no "removal risk statement" in these templates and no `Verification:` label. Both were retired: the first asserted that an assertion was indispensable without running the experiment that decides it, and the second was renamed to `Kill:` so the label names the claim it carries. § Verifying the Kill keeps the two experiments apart.

## 1) Dropped-Tail in List Transform

**Defect**: Loop uses `i < len(items)-1` instead of `i < len(items)`, silently dropping the last element.

```go
// Defect hypothesis: off-by-one in range bound drops last element.
// Critical assertion: output length equals input length AND last element ID present.
// Kill check: with the named defect injected, this case MUST fail.
{
	name: "killer: last element not dropped in transform",
	setup: func(f *fakeRepo) {
		f.items = []Item{
			{ID: "1", Name: "first"},
			{ID: "2", Name: "middle"},
			{ID: "3", Name: "last"},
		}
	},
	validate: func(t *testing.T, got []Result, err error) {
		require.NoError(t, err)
		require.Len(t, got, 3, "KILLER: last element must not be dropped")
		assert.Equal(t, "3", got[2].ID,
			"KILLER: last element identity must be preserved")
		assert.Equal(t, "last", got[2].Name,
			"KILLER: last element fields must be correct")
	},
},
```

---

## 2) Missing Error Fan-In

**Defect**: One goroutine's error is not collected into the aggregate error, causing silent partial failure.

```go
// Defect hypothesis: errgroup or WaitGroup collects errors from goroutines A and C
//   but silently drops goroutine B's error.
// Critical assertion: returned error contains goroutine B's failure message.
// Kill check: with the named defect injected, this case MUST fail.
{
	name: "killer: goroutine-B error not swallowed",
	setup: func(f *fakeFetcher) {
		f.results = map[string]error{
			"task-A": nil,
			"task-B": errors.New("task-B connection timeout"),
			"task-C": nil,
		}
	},
	validate: func(t *testing.T, got []Result, err error) {
		require.Error(t, err, "KILLER: any goroutine error must fail the call")
		assert.Contains(t, err.Error(), "task-B",
			"KILLER: goroutine-B error must be surfaced")
		assert.Nil(t, got,
			"KILLER: no partial results on error")
	},
},
```

---

## 3) Terminal Branch Omits Fields

**Defect**: The success/terminal branch sets the status marker correctly but forgets to populate required business fields.

```go
// Defect hypothesis: terminal branch (e.g., max level) sets IsMax=true but
//   leaves Description empty because the code short-circuits before field population.
// Critical assertion: both marker AND business fields are set in terminal branch.
// Kill check: with the named defect injected, this case MUST fail.
{
	name: "killer: terminal branch has complete payload",
	setup: func(f *fakeRepo) {
		f.level = &Level{
			ID: "L-max", Name: "Diamond", Rank: 10,
			IsMax: true, Description: "Highest tier",
		}
	},
	validate: func(t *testing.T, got *LevelInfo, err error) {
		require.NoError(t, err)
		assert.True(t, got.IsMax,
			"KILLER: terminal marker must be true")
		assert.Equal(t, "Diamond", got.Name,
			"KILLER: terminal branch must populate Name")
		assert.Equal(t, "Highest tier", got.Description,
			"KILLER: terminal branch must populate Description")
	},
},
```

---

## 4) Map Key Collision Silent Overwrite

**Defect**: When building a map from a list, duplicate keys silently overwrite earlier entries instead of erroring or merging.

```go
// Defect hypothesis: BuildIndex uses item.Category as map key without
//   checking for duplicates, so the second "electronics" item overwrites the first.
// Critical assertion: all items are preserved (count matches input, or error on collision).
// Kill check: with the named defect injected, this case MUST fail.
{
	name: "killer: duplicate key does not silently overwrite",
	setup: func() []Item {
		return []Item{
			{ID: "1", Category: "electronics", Name: "Phone"},
			{ID: "2", Category: "electronics", Name: "Laptop"},
			{ID: "3", Category: "books", Name: "Novel"},
		}
	},
	validate: func(t *testing.T, index map[string][]Item, err error) {
		require.NoError(t, err)

		electronics := index["electronics"]
		require.Len(t, electronics, 2,
			"KILLER: both items with same key must be preserved")
		ids := []string{electronics[0].ID, electronics[1].ID}
		assert.ElementsMatch(t, []string{"1", "2"}, ids,
			"KILLER: no item silently overwritten")
	},
},
```

---

## 5) Context Cancellation Not Propagated

**Defect**: A sub-operation ignores the parent context, continuing work after cancellation instead of returning `context.Canceled`.

```go
// Defect hypothesis: inner DB call uses context.Background() instead of
//   the passed ctx, so cancellation is not propagated.
// Critical assertion: canceled context causes the operation to return
//   context.Canceled (not success or a different error).
// Kill check: with the named defect injected, this case MUST fail.
{
	name: "killer: context cancellation propagated to sub-operation",
	setup: func(f *fakeRepo) {
		// Fake respects context — returns ctx.Err() if canceled
		f.respectCtx = true
	},
	run: func(t *testing.T, svc *OrderService) {
		ctx, cancel := context.WithCancel(context.Background())
		cancel() // cancel before call

		_, err := svc.ProcessOrder(ctx, validInput)
		require.Error(t, err, "KILLER: canceled ctx must cause error")
		assert.True(t, errors.Is(err, context.Canceled),
			"KILLER: error must be context.Canceled, got: %v", err)
	},
},
```

---

## 6) Off-by-One in Pagination/Batching

**Defect**: The last batch is lost because the loop condition `offset + batchSize <= total` skips the final partial batch when `total % batchSize != 0`; the correct condition is `offset < total`.

```go
// Defect hypothesis: pagination loop uses `offset + batchSize <= total`
//   instead of `offset < total`, dropping the final partial batch.
// Critical assertion: all items across all batches are returned.
// Kill check: with the named defect injected, this case MUST fail.
{
	name: "killer: final partial batch not lost",
	setup: func(f *fakeStore) {
		// 7 items, batch size 3 → should produce batches of 3, 3, 1
		f.items = generateItems(7)
		f.batchSize = 3
	},
	validate: func(t *testing.T, got []Item, err error) {
		require.NoError(t, err)
		require.Len(t, got, 7,
			"KILLER: all 7 items must be returned including final partial batch")
		assert.Equal(t, "item-7", got[6].ID,
			"KILLER: last item in final partial batch must be present")
	},
},
```

---

## Verifying the Kill

A killer case makes two claims that are easy to conflate, and they need **different**
experiments. Running one does not establish the other.

| Claim | Experiment | Conclusion |
|-------|-----------|------------|
| **The case catches this defect** | Inject the named defect; re-run | test FAILS ⇒ claim holds |
| **This assertion is what catches it** | Inject the defect **and** delete only that assertion; re-run | test PASSES ⇒ claim holds. Test still FAILS ⇒ another assertion catches it, so the claim is **false** |

Only the first is mandatory (`Kill: Verified` / `Kill: Unverified`). The second is
optional; make it only after running it.

### A. Kill check — mandatory

**Never edit the file under test.** Inject the defect through `go test -overlay` (Go 1.16+),
which swaps a file's contents at build time and leaves the source on disk untouched:

```bash
SRC="$PWD/path/to/target.go"        # absolute path of the file under test
MUT=$(mktemp -d "${TMPDIR:-/tmp}/kill.XXXXXX")
echo "$MUT"   # shell variables do not survive between tool calls: reuse this literal path
# Write the mutated copy to "$MUT/target.go" with the Write tool — ONLY the named defect,
# e.g. H1: i < len(items)  ->  i < len(items)-1
printf '{"Replace":{"%s":"%s"}}' "$SRC" "$MUT/target.go" > "$MUT/overlay.json"
go test -count=1 -overlay="$MUT/overlay.json" ./path/to/pkg -run TestXxx -v   # MUST fail
go test -count=1 ./path/to/pkg -run TestXxx -v                                 # MUST pass
```

Why not copy the original aside, edit the real file and copy it back:

- **An interruption ships the defect.** If the session ends between the edit and the
  restore, the user's source is left mutated, and nothing in the tree says so.
- **The backup can fail silently.** `cp target.go /tmp/...` is refused inside Claude Code's
  sandbox (`/tmp` is not writable), so the "restore" would restore nothing.

Keep the `mktemp` template: on macOS, `mktemp -d` without one ignores `$TMPDIR` and the
sandbox refuses the directory it picks. `-count=1` keeps a cached PASS from standing in for
the run. On Go < 1.16 there is no `-overlay`: copy the package into a scratch module and
mutate the copy instead.

Report `Kill: Verified` and quote the observed failure, e.g.
`--- FAIL: TestExtractIDs/three_elements (0.00s) sut_test.go:31: len = 2, want 3`.
If you cannot execute it, report `Kill: Unverified` with the reason (no toolchain,
read-only checkout, defect cannot be injected without a wider rewrite) — the claim is
then explicitly a hypothesis.

### B. Assertion-necessity check — optional, and usually negative

Keep the defect injected, delete **only** the assertion in question, re-run. Use the same
overlay: add the test file with that one assertion removed as a second `Replace` entry.
Run check A first with the same keys: its FAIL is what proves the overlay applied. A B run
that PASSES because the overlay was ignored would read as a necessity it is not.

```bash
# "$MUT/target_test.go" = the test file with ONLY the named assertion removed
printf '{"Replace":{"%s":"%s","%s":"%s"}}' "$SRC" "$MUT/target.go" \
  "$PWD/path/to/target_test.go" "$MUT/target_test.go" > "$MUT/overlay.json"
go test -count=1 -overlay="$MUT/overlay.json" ./path/to/pkg -run TestXxx -v
#   PASSES -> that assertion is what caught the defect: necessity holds
#   FAILS  -> a different assertion caught it: NO necessity claim
```

**Expect the negative result more often than not.** A well-written case usually asserts
cardinality *and* identity, and a dropped-element defect trips both:

```go
if len(got) != len(items) { ... }        // fires: 2 != 3
if got[len(got)-1] != "3" { ... }        // also fires: "2" != "3"
```

Neither assertion is individually necessary *for that defect*. Necessity is a property
of an **(assertion, defect) pair**, not of an assertion — the identity assertion is
indispensable against a *reordering* defect that preserves length, and the length
assertion is indispensable against a *duplication* defect that preserves identities.
Keep both; just do not claim either is indispensable without the experiment.

### Four ways a "kill" can be fake

| Symptom | Meaning | Action |
|---|---|---|
| Mutated source does not compile | Not a kill — nothing ran | Narrow the mutation to a behavioral change |
| Test fails on the mutation **and** on the original | The test is wrong, not the code | Fix the test first |
| Test fails with a different assertion than the named one | The named assertion is not what fired | Re-bind the case, or drop the necessity claim |
| Test passes on a mutant that should change its result — even one that does not compile | The overlay was **ignored**: its key is not the path `go` uses for the file, and an unmatched key is skipped without a word. `go` takes the directory from `$PWD` when that is valid, so behind a symlink (macOS `/tmp` → `/private/tmp`) a `$(pwd -P)` or resolved path never matches | Build the key from `$PWD` in the same shell that runs `go test`, as the recipe does; check A must FAIL before B is believed |

With the overlay there is nothing to revert — confirm it anyway: `git diff` on the target
and test files must show only the tests you meant to add. A mutation left in the tree is a
shipped defect.
