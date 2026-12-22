#!/usr/bin/env python3
"""Stand-in for local_transcript.py, used to exercise the quality evaluator.

Makes the evaluator's orchestration runnable without audio, an ASR model or an
LLM, by writing canned text. Arguments go through the real script's own parser,
so a flag it would reject, or a default that changes there, shows up here. (An
earlier copy of the flags treated "no flag" as "proofread", which hid that the
evaluator was comparing two identical runs.)

Canned keys: "<mode>:raw" (--emit-raw-asr), "<mode>:clean" (no LLM) and
"<mode>:llm" (with an LLM).
"""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import local_transcript  # noqa: E402

args = local_transcript.parse_args()
canned = json.loads(pathlib.Path(args.input).with_suffix(".stub.json").read_text(encoding="utf-8"))
llm = args.llm_backend != "none" and not args.no_llm_proofread
pathlib.Path(args.output).write_text(
    canned[f"{args.mode}:{'llm' if llm else 'clean'}"], encoding="utf-8"
)
if args.emit_raw_asr:
    pathlib.Path(args.emit_raw_asr).write_text(canned[f"{args.mode}:raw"], encoding="utf-8")
