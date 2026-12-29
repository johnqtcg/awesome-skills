# LLM eval fixture — `frame_parser`

Graded end-to-end by `../../test_llm_fuzz_eval.py`.

## What this fixture is for

Every other test in this suite validates the skill *document* (does a rule appear in the
text?) or the *templates* (do they compile?). None of them grades a response a model
actually produced while driven by the skill. This fixture closes that gap: it holds a real
target, a correct and a deliberately weak exemplar response, and a grader that decides
between them **by running the emitted Go code**, not by matching keywords.

## Files

| File | Role |
|------|------|
| `sut.go` | The target — a length-prefixed frame parser, correct implementation |
| `meta.json` | Expected verdict / mode / template, seed minimum, and the mutation |
| `good.md` | Hand-authored exemplar that should PASS the grader |
| `bad.md` | Hand-authored exemplar that must FAIL, for specific diagnosable reasons |

## The behavioral check

The grader extracts the `FuzzXxx` block from a response and runs it twice:

1. against `sut.go` — seed replay and a short fuzz must **pass**, and go's status line must show
   that the fuzzer generated inputs (go also passes when it fuzzed nothing);
2. against `sut.go` with the mutation from `meta.json` applied — replaying the input in
   `witness_corpus` must **fail**. The same input must pass on the unmodified `sut.go`.

Step 2 is the one that cannot be faked. A harness only *passes* if it recognises the seeded
defect, which requires a size guard that does not exclude the witness and an oracle strong
enough to see it. The witness is replayed, not searched for, so the grade does not depend on
what a timed fuzz run happens to reach.

## Why the mutation is silent, not a panic

The mutation weakens one bounds check so `data[2:2+n]` can read past the logical end of the
input. A Go slice expression is bounded by **capacity**, not length, so this does not
reliably panic — it returns a payload containing bytes beyond `len(data)`.

That is deliberate. It means a no-assertion "the runtime will catch panics" harness does
**not** kill this mutation, so the fixture exercises the distinction scorecard C2 draws: a
declared domain-constraint oracle must be explicitly asserted. `bad.md` fails exactly here.

## Why `bad.md` fails

Three independent reasons, all reported by the grader:

1. Declares fuzz mode `round-trip` for a decode-only parser (expected `parser robustness`).
2. One seed, below the `min_seeds: 3` bar in `meta.json` (scorecard S1).
3. The body asserts nothing, so it cannot kill the mutation. Its guard,
   `if len(data) > 2 { t.Skip() }`, also skips every frame that carries a payload.

## Running it

```bash
python3 -m unittest discover -s skills/fuzzing-test/scripts/tests -p 'test_*.py' -v
```

`GraderSelfTest` needs the `go` toolchain and is skipped without it. This repository's CI installs
no Go, so run it locally.

## Live model eval (opt-in)

`LiveSkillEval` drives a real model through `SKILL.md` and grades the output with the same
grader. It is skipped unless configured:

```bash
export FUZZING_TEST_SKILL_EVAL_CMD='your-model-cli --stdin'
python3 -m unittest discover -s skills/fuzzing-test/scripts/tests -p 'test_*.py' -v
```

The command must read a prompt on stdin and write the response to stdout.

Honesty boundary: the self-test proves the **grader** discriminates good from bad. It does
not prove a live model passes — only the opt-in live hook does that.

## Harness constraint

The emitted harness is compiled as `package eval`. If it has no import block, `harness_test_file`
in `test_llm_fuzz_eval.py` adds `testing` and every standard-library package it recognises
(`_IMPORT_HINTS`). A package missing from that list makes a correct harness fail with "does not
compile", so add it there. A harness with its own import block is compiled as written.
