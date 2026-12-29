# Quality Evaluation

For maintaining this skill, or for choosing between modes with numbers. Not
needed for a normal transcription. Run the commands from the skill directory.

## Three kinds of checks

| Check | Command | What it shows |
|---|---|---|
| Regression suite | `bash scripts/run_regression.sh` | The pipeline around the ASR library, using canned text. It cannot show that a mode runs on the real library. |
| Live test | `LOCAL_TRANSCRIPT_LIVE=1`, see below | Every mode transcribes a short synthetic clip. |
| Quality evaluation | `scripts/run_quality_eval.py` | Error rates against a reference transcript. |

Run the live test after any change to a model name or to the arguments passed to
the ASR library. Two of the three modes were once broken while the regression
suite was green: `accurate` asked `mlx-whisper` for beam search, which it does
not implement, and `fast` named a model that does not exist.

```bash
LOCAL_TRANSCRIPT_LIVE=1 uv run --no-project --with 'pytest>=8,<9' --with mlx-whisper --with reportlab --with python-docx --with opencc-python-reimplemented python -m pytest scripts/tests/test_live_modes.py -v
```

It needs Apple Silicon with GPU access (not a sandboxed or headless session) and
downloads about 5 GB of models the first time.

## Measuring quality

No corpus ships with the skill, because audio is not committed. Without one the
evaluator exits 2 and grades nothing. macOS `say` can build one whose reference
text is exact by construction:

```bash
python3 scripts/make_reference_corpus.py --out ./corpus
python3 scripts/run_quality_eval.py --corpus ./corpus --modes fast,balanced,accurate
```

Synthetic speech has no accent, noise or hesitation, so its error rate is a
**floor, not an accuracy estimate**. Use it to compare configurations and catch
regressions. For a real-world number, point `--corpus` at real recordings with
hand-checked references.

Two texts are scored for each sample and mode:

| Options | Baseline | Compared with |
|---|---|---|
| none | raw ASR text | final transcript |
| `--llm-backend local` or `claude` | transcript without the LLM | transcript with it |
| the same plus `--true-raw` | raw ASR text | transcript with the LLM |

To see whether proofreading helps:

```bash
python3 scripts/run_quality_eval.py --corpus ./corpus --modes balanced --llm-backend local
```

The report gives the character error rate, the recall of names listed in the
manifest, and the characters fixed and broken, so a pass that repairs one word
while breaking another does not average out. Exit codes: 0 within thresholds,
1 a threshold was missed, 2 nothing was measured.

## Not measured yet

- Whether `accurate` has a lower error rate than `balanced` on real recordings.
- Whether proofreading with the current prompt removes more errors than it adds,
  on either backend. The measurement in `SKILL.md` used an earlier prompt and
  only the `local` backend.
