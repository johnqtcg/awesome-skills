---
name: local-transcript
description: Transcribe a specified local video or audio file into cleaned final `.txt`, `.pdf`, or `.docx` transcripts using speech recognition with Apple Silicon GPU acceleration and optional LLM-based proofreading. Use when the user wants text extracted from a local media file path such as `.mp4`, `.mov`, `.mkv`, `.webm`, `.mp3`, `.m4a`, or `.wav`, and the output language should follow the spoken language in the media automatically. Prefer this skill for local-file transcription workflows that should produce cleaned transcripts with natural paragraphs, deterministic Chinese cleanup, and simplified Chinese output for Chinese speech. LLM proofreading is available but off by default.
disable-model-invocation: true
allowed-tools: Read, Write, Bash(whisper*), Bash(mlx_whisper*), Bash(ffmpeg*), Bash(uv run*)
---

# Local Transcript

## Overview

Use this skill to turn a local media file into cleaned final transcript files in `.txt`, `.pdf`, or `.docx` format. Extract audio with `ffmpeg`, transcribe with `mlx-whisper` (Apple Silicon GPU) or `faster-whisper` (CPU fallback), then clean the transcript with deterministic replacements for known ASR bugs. LLM contextual proofreading is an opt-in second layer (`--llm-backend local|claude`) — see §LLM Proofreading Is Opt-In for why it is not the default.

## Workflow

1. Validate the input path.
2. Confirm the requested output format.
3. Check dependencies.
4. Resolve the ASR mode: `fast`, `balanced`, or `accurate`.
5. Reuse cached audio/raw transcript/clean transcript layers when available.
6. Extract or reuse 16 kHz mono WAV audio.
7. Transcribe with the selected ASR backend (language auto-detected or user-specified via `--language`).
8. Clean the transcript (see §Cleaning Rules).
9. Paragraphize and write the requested final file(s).

## Format Resolution Gate

- If the user explicitly requests `txt`, `pdf`, or `word/docx`, use that format directly.
- If the user requests multiple formats, generate all requested formats from the same cleaned transcript.
- If the user asks to transcribe a file but does not specify an output format, ask a short follow-up question before execution: `Which output format do you want: txt, pdf, or docx?`
- Do not guess the output format from context alone when the user did not say.

## Dependency Gate

Before running, verify `ffmpeg` and `uv` (`uv run` installs the Python packages
declared at the top of the script). If a dependency is missing, stop and say
which one.

**This is an Apple-Silicon-first tool.** Say so rather than presenting the
fallbacks as an equivalent path — they are usable, not seamless.

| Platform | ASR | LLM proofreading (opt-in) | PDF fonts |
|---|---|---|---|
| Apple Silicon | `mlx-whisper` on the GPU, default | `local` (`mlx-lm` + Qwen2.5, no API key) or `claude` | macOS system fonts, found automatically |
| Intel Mac / Linux / Windows | `--backend faster-whisper` (CPU, markedly slower) | `claude` only (needs the `claude` CLI); `local` requires MLX | outside macOS, WenQuanYi Zen Hei or DejaVu Sans if installed; otherwise pass `--pdf-font` |

On a non-Apple-Silicon machine pass `--backend faster-whisper`, or the run
fails on a missing `mlx` import.

ASR models are downloaded from HuggingFace Hub on first use: about 0.5 GB for
`fast`, 1.6 GB for `balanced`, 3.1 GB for `accurate`. Tell the user before the
first `accurate` run.

Every cache file, the extracted audio included, is written under a temporary
name and renamed once it is complete, and a cache file that fails to parse is
discarded and treated as a miss — an interrupted run degrades to a re-run rather
than to a corrupt or shortened transcript.

Caches live under `/tmp/local-transcript`. Set `LOCAL_TRANSCRIPT_CACHE` (and
`LOCAL_TRANSCRIPT_MODELS` for faster-whisper models) where `/tmp` is not
writable. MLX models use the normal HuggingFace cache.

## LLM Proofreading Is Opt-In

`--llm-backend` defaults to `none`. Pass `--llm-backend local` (mlx-lm) or
`--llm-backend claude` to turn the second correction layer on.

The default was flipped after measuring the `local` backend
(`Qwen2.5-7B-Instruct-4bit`) on three 30-minute Chinese podcast transcripts:

- It corrected **none** of the ~130 homophone errors a human reader found
  across the three (需求策/需求侧, 地域难度/地狱难度, 天王/天网, 万物被裹/万物百吉饼, …).
- Three chunks across two runs failed output validation, exhausted their
  retries, and fell back to the unproofread original — the documented
  behaviour, but it means the pass cost time and returned nothing.
- One chunk copied the prompt's own `待校对文本:` label into the transcript
  body. Validation now rejects that, but it had shipped.
- It dominated wall-clock: 350s of a 510s run.

Three transcripts from one speaker is not a general verdict on LLM
proofreading, and it says nothing about the `claude` backend, which was not
measured. Nor was the current prompt: it asks only for corrections the model is
sure of, while the measured one asked for as many as possible. The measurement
is still enough to stop paying for proofreading by default.

**Not attributable to the LLM**: a run also produced 128–185 `,，` artifacts
per transcript. Those came from `join_lines()` treating a halfwidth comma as
unpunctuated and appending a full-width one — a bug in this skill, now fixed
and covered by regression tests. Do not cite it as evidence against the model.

## Known Risks and Their Switches

| Behaviour | Default | Why |
|---|---|---|
| Chinese proper-noun unification (`--unify-names`) | **off** | A character-frequency heuristic with no lexicon. Any legitimate low-frequency word one character away from a frequent one is rewritten — with 11 `苹果汁` and one `苹果醋`, the cider becomes juice. Enable only when the audio is name-dense and you will read the run log, which prints every substitution. |
| LLM proofreading of any language but Chinese (`--llm-proofread-en`) | off | The prompt is written for Chinese and has not been measured on anything else. ASR is already strong on English, where proofreading risks more than it fixes. |
| LLM backend unavailable | **hard failure** | Without the `claude` CLI, or `mlx-lm` for `local`, the run stops before the transcription starts and names the fix. Going on would report `LLM proofreading: claude` for text nobody proofread, and cache it. Only reachable once you opt in with `--llm-backend`. |
| LLM proofreading itself (`--llm-backend local\|claude`) | **off** | Measured net-negative on Chinese podcast speech — see §LLM Proofreading Is Opt-In. |

## Default Behavior

- Input: one local media file path
- Default output format for direct script usage: `txt`
- Default output file: same directory as the media file, named `<stem>-transcript.<ext>`
- Default ASR backend: `mlx` (Apple Silicon GPU acceleration via mlx-whisper)
- Default and recommended ASR mode: `balanced`
- Mode presets. On `mlx` they differ only in the model; none of them turns LLM proofreading on:
  - `fast`: `whisper-small-mlx`
  - `balanced`: `whisper-large-v3-turbo` (recommended)
  - `accurate`: `whisper-large-v3-mlx`, the full model, of which turbo is a cut-down, faster version. Larger and slower; whether it is more accurate on a given recording has not been measured here.
- Fallback backend: `--backend faster-whisper` for non-Apple-Silicon machines (CPU-only, slower)
- Default cache behavior: reuse three cache layers for the same unchanged media file
  - extracted WAV audio (validated by RIFF/WAVE header, not merely non-empty)
  - raw ASR transcript
  - cleaned final transcript (re-cleaned when the script, the options, a replacements file or the availability of OpenCC change); a run that reuses it repeats the warnings of the run that made it
- LLM proofreading: **off by default** (`--llm-backend none`); opt in per run
  - Optional backend: `local` — uses `mlx-lm` on Apple Silicon GPU. No API key, no network, no cost.
    - `balanced`/`accurate` mode: `Qwen2.5-7B-Instruct-4bit` (higher quality)
    - `fast` mode: `Qwen2.5-3B-Instruct-4bit` (faster, ~50% less proofreading time)
  - Alternative backend: `claude` — uses `claude -p` CLI (requires API access)
  - Splits text into ~2500-char chunks with 400-char context overlap from the previous chunk
  - Short tail chunks (<500 chars) are automatically merged into the previous chunk to avoid validation failures
  - Video/audio title is passed to the LLM as domain context for better proper-noun correction
  - A remark that the model puts before the text (`以下是：…`) is removed only if the source opens with the text behind it and not with the remark; otherwise it stays, because the speaker may have said it
  - Output validation: rejects a response that is too short/long, opens with meta-commentary, collapses the line structure, loops on one line, invents a number, or **echoes one of the prompt's own field labels** (`待校对文本`, …) anywhere in the body — the label check ignores labels the source text already contained
  - Retry: on both backends, a chunk that fails or is rejected is tried once more before falling back to the original text
  - Chunks that kept their original text are counted in the run log; pass that count on to the user
  - Transcripts in any language but Chinese need `--llm-proofread-en` **in addition to** `--llm-backend`
  - Custom model: `--llm-model <hf-repo>` together with `--llm-backend local`
- Language: auto-detected from speech, or set with `--language zh` / `--language en`
  - Cantonese (`yue`) is cleaned as Chinese and comes out in simplified characters
  - Japanese is joined without spaces and keeps its own characters
  - Other languages keep their spaces and punctuation
- Final deliverable: cleaned transcript in the user-requested format(s) only
- PDF output: the font is chosen by checking that it has the transcript's characters. A few missing ones give a warning. If no font covers the text, or the script needs letter shaping or right-to-left layout (Arabic, Hebrew, Hindi…), the PDF is refused and `docx` or `txt` is the answer
- PDF and DOCX output: emit transcript body only, without prepending headers

## Execution

Run (default: mlx backend, balanced mode, no LLM proofreading):

```bash
uv run /absolute/path/to/skills/local-transcript/scripts/local_transcript.py "/absolute/path/to/video.mp4"
```

Request PDF output:

```bash
uv run /absolute/path/to/skills/local-transcript/scripts/local_transcript.py "/absolute/path/to/video.mp4" --format pdf
```

Prioritize speed (smaller model):

```bash
uv run /absolute/path/to/skills/local-transcript/scripts/local_transcript.py "/absolute/path/to/video.mp4" --mode fast
```

Use the largest model (3.1 GB download on first use):

```bash
uv run /absolute/path/to/skills/local-transcript/scripts/local_transcript.py "/absolute/path/to/video.mp4" --mode accurate
```

Enable local LLM proofreading (off by default — read §LLM Proofreading Is Opt-In first):

```bash
uv run /absolute/path/to/skills/local-transcript/scripts/local_transcript.py "/absolute/path/to/video.mp4" --llm-backend local
```

Use claude CLI for proofreading (requires API access):

```bash
uv run /absolute/path/to/skills/local-transcript/scripts/local_transcript.py "/absolute/path/to/video.mp4" --llm-backend claude
```

Use a different local LLM model:

```bash
uv run /absolute/path/to/skills/local-transcript/scripts/local_transcript.py "/absolute/path/to/video.mp4" --llm-backend local --llm-model mlx-community/Qwen2.5-14B-Instruct-4bit
```

Specify language explicitly (skip auto-detection):

```bash
uv run /absolute/path/to/skills/local-transcript/scripts/local_transcript.py "/absolute/path/to/video.mp4" --language zh
```

Enable LLM proofreading for a transcript in English or any other language but Chinese (needs both flags — `--llm-proofread-en` alone does nothing while the backend is `none`):

```bash
uv run /absolute/path/to/skills/local-transcript/scripts/local_transcript.py "/absolute/path/to/english-video.mp4" --llm-backend local --llm-proofread-en
```

Use CPU fallback backend:

```bash
uv run /absolute/path/to/skills/local-transcript/scripts/local_transcript.py "/absolute/path/to/video.mp4" --backend faster-whisper
```

Force a fresh transcription (ignores every cache layer, extracts the audio again):

```bash
uv run /absolute/path/to/skills/local-transcript/scripts/local_transcript.py "/absolute/path/to/video.mp4" --format pdf --force-transcribe
```

Load extra replacements from a JSON file:

```bash
uv run /absolute/path/to/skills/local-transcript/scripts/local_transcript.py "/absolute/path/to/video.mp4" --replacements-file custom_fixes.json
```

The file is a JSON object, for example `{"特休斯之船": "忒修斯之船"}`. Every match is
replaced, also inside longer words: `"百度人": "摆渡人"` would turn `百度人工智能` into
`摆渡人工智能`. Use strings long enough to be unambiguous.

Request multiple formats:

```bash
uv run /absolute/path/to/skills/local-transcript/scripts/local_transcript.py "/absolute/path/to/video.mp4" --format txt --format pdf --format docx
```

## Cleaning Rules

- Remove timestamps if present.
- Collapse caption-style short lines into natural paragraphs.
- **Paragraph breaks are layout, not sentence boundaries.** Whisper's Chinese
  output carries almost no sentence terminators — 5 periods in a 10,000-character
  transcript is typical — so `paragraphize()` cannot always break where a
  sentence ends. It prefers a real terminator, overflows up to
  `PARAGRAPH_HARD_RATIO`× the soft limit waiting for one, and then breaks
  anyway **without inventing a period**. A paragraph that ends without
  punctuation is continuing into the next one; that is honest, where the old
  behaviour (stamping `。` on every length-based cut) split single sentences in
  two and asserted a boundary the speaker never uttered. Inside a paragraph,
  Chinese and Japanese lines that end without a mark are joined with a comma.
- For Chinese, in this order:
  1. Convert traditional to simplified Chinese.
  2. Apply the built-in replacements (`scripts/zh_replacements.json`), plus any `--replacements-file`. The built-in table is deliberately tiny: an entry is allowed only if it cannot occur inside correct text.
  3. Make punctuation full-width wherever it touches Chinese text; `1,000`, `8:30` and URLs are left alone.
  4. Only with `--llm-backend`: LLM proofreading with the file name as context, then steps 2–3 again.
  5. Only with `--unify-names`: unify near-duplicate names. See §Known Risks — it can rewrite a legitimate word.
- `--replacements-file` applies to every language.
- Preserve English output as English.
- Collapse a looping ending ("www www www…", the same credit line three times) to one copy and print what was collapsed. Nothing is removed for being short, and a hallucinated line that appears once is kept.
- Do not invent missing content.

## Output Contract

For every run, report:

1. Input file
2. Detected or inferred transcript language
3. ASR backend used (mlx or faster-whisper)
4. ASR mode used
5. Model used
6. LLM proofreading status, including any chunks that kept their original text
7. Requested output format(s)
8. Cache status for audio/raw transcript/clean transcript
9. Final output path(s)
10. Total processing time
11. Warnings from the run log: collapsed endings, characters missing from a PDF

If execution fails, report the exact failed step and stop.

## Script

Use `scripts/local_transcript.py` for the workflow. Prefer the script over retyping the pipeline manually.

To compare modes or proofreading on recordings with a known transcript, or to
change this skill, read `references/quality-evaluation.md`.
