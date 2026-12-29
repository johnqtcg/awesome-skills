---
title: local-transcript skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# local-transcript Skill Design Rationale

`local-transcript` is an end-to-end transcription delivery framework for local audio and video files. Its core idea is: **the goal of transcription is to turn a local media file into a finished deliverable by explicitly handling format resolution, dependency checks, audio extraction, ASR selection, Chinese cleanup, optional LLM proofreading, paragraphing, cache reuse, and final-file export.** That is why the skill links Format Resolution, Dependency, ASR mode selection, three-layer caching, the Chinese cleanup pipeline, and structured reporting into one explicit workflow. It also holds the cleanup to one rule: it must not damage correct text in order to fix wrong text.

## 1. Definition

`local-transcript` is used for:

- turning a local audio or video file into `txt`, `pdf`, or `docx`,
- converting Chinese transcripts into simplified Chinese with normalized punctuation and natural paragraphs,
- correcting known Whisper mistakes through a small built-in replacement table and an optional user-supplied one, with LLM proofreading as an opt-in second layer,
- preferring GPU-accelerated `mlx-whisper` on Apple Silicon,
- falling back to CPU transcription on other machines, by passing `--backend faster-whisper`,
- reducing repeat-run cost through layered cache reuse.

Its output is not only the transcript text. It also includes:

- the input file,
- the detected or inferred language,
- the ASR backend, mode, and model,
- LLM proofreading status,
- requested output formats,
- cache status for audio / raw transcript / clean transcript,
- final output paths,
- total processing time,
- and warnings from the run log, such as characters missing from a PDF.

From a design perspective, it is closer to a local transcription delivery pipeline than to a prompt that merely knows how to invoke Whisper.

Only the user can start it: the frontmatter sets `disable-model-invocation: true`.

## 2. Background and Problems

The main problem this skill addresses is not that agents cannot invoke transcription tools. It is that local transcription tasks often stop at an awkward intermediate state:

- recognition runs, but too slowly,
- text appears, but quality is poor,
- output exists, but still falls far short of a reusable deliverable.

Without a clear framework, the most common failures cluster into nine categories:

| Problem | Typical consequence |
|---------|---------------------|
| Only bare ASR is run | The output remains full of homophone errors, semantic mistakes, and broken paragraph structure |
| Backend selection is poor | Apple Silicon still runs a CPU path and wastes the machine's main advantage |
| Simplified/traditional conversion and punctuation are ignored | Chinese output is inconsistent and not ready for delivery |
| Systematic ASR errors and contextual errors are treated the same way | Cleanup remains highly manual and hard to reuse |
| Proper nouns are not unified | The same person, place, or term appears under multiple spellings |
| Automatic cleanup changes text that was already correct | The transcript reads well but says something the speaker did not say, and nothing shows where |
| No cache exists | Every rerun repeats the full pipeline from scratch |
| Output format is not treated as an explicit requirement | The user still has to manually convert into `pdf` or `docx` |
| Backend / model / cache / timing are not reported honestly | The user gets a file but cannot tell how it was produced |

The design logic of `local-transcript` is to decompose "how do we reliably produce a finished transcript artifact?" into explicit stages, then assign stable defaults and fallback paths to each stage.

## 3. Comparison with Common Alternatives

It helps to compare the skill with a few common alternatives:

| Dimension | `local-transcript` skill | Running Whisper once directly | Manual cleanup after a raw transcript |
|-----------|--------------------------|-------------------------------|---------------------------------------|
| End-to-end workflow completeness | Strong | Weak | Medium |
| Apple Silicon performance use | Strong | Weak | Weak |
| Chinese cleanup and simplified normalization | Strong | Weak | Medium |
| Homophone and semantic correction | Weak by default; depends on the user's replacements file | Weak | Medium |
| Proper-noun consistency | Opt-in (`--unify-names`) | Weak | Weak |
| Cache reuse | Strong | Weak | Weak |
| Multi-format final export | Strong | Weak | Weak |
| Auditability | Strong | Weak | Weak |

Its value is not only that it turns audio into text. Its value is that it upgrades transcription from one-shot recognition into a repeatable, deliverable, reusable local document-production workflow.

## 4. Core Design Rationale

### 4.1 It Treats "Finished Deliverable" as the Goal vs. "Raw Transcript"

From the beginning, `local-transcript` defines the output as:

- a cleaned final transcript,
- in `txt`, `pdf`, or `docx`,
- with natural paragraphing,
- and language / punctuation normalization where needed.

This is critical because most transcription workflows stop after ASR. The March 2026 evaluation, run on one 30-minute Chinese video, makes the gap very clear: without-skill can already produce 5000+ characters, but the result is still 917 short lines, traditional Chinese, mixed punctuation, and uncorrected errors. With-skill is the one that actually reaches a reusable document. The version evaluated then had LLM proofreading on by default. A default run today still converts to simplified Chinese, normalizes punctuation, and forms paragraphs, but it does not correct most recognition errors (see 4.8 and 4.9).

### 4.2 The Format Resolution Gate Must Be Explicit

At the skill layer, output format is not allowed to be guessed when the user has not specified it. It instead requires:

- direct use of `txt`, `pdf`, or `docx` when explicitly requested,
- generating all requested outputs when multiple formats are named,
- asking a short follow-up if the user asked for transcription but not the output format.

The underlying script still keeps a direct-CLI default of `txt`, but the skill intentionally treats explicit format confirmation as part of the execution discipline.

This is a direct design choice because "transcribe this" is not only a processing request; it is also a delivery request. Whether the user wants `txt`, `pdf`, or `docx` changes the later export path, font handling, and final usability. So the skill treats format as a required execution input, not as a contextual guess.

### 4.3 The Dependency Gate Comes Before Real Execution

`local-transcript` makes its dependency surface explicit and validates different dependency classes at different points:

- `ffmpeg`,
- `uv`, which installs the Python packages the script declares,
- `mlx-whisper`,
- `mlx-lm`,
- `faster-whisper`,
- `opencc`,
- `reportlab`,
- `python-docx`,
- optionally the `claude` CLI,
- and a PDF font that has the transcript's characters.

The value of this design is that it makes dependency requirements explicit and moves as much failure as possible earlier. Transcription tasks tend to be expensive in runtime, so discovering that `ffmpeg` is missing halfway through is costly. The implementation is layered, though: system-level prerequisites surface early, while Python dependencies such as `mlx-whisper` and `faster-whisper` are loaded and validated only when their execution paths are entered. LLM proofreading runs after the transcription, but what it needs, the `claude` CLI or `mlx-lm`, is looked up before the transcription starts, and the run stops if it is missing. The PDF font is chosen when the PDF is written, because only then is the text known, and the PDF is written after the other formats, because it is the only format that can refuse a language. Files the user names (`--replacements-file`, `--pdf-font`) are checked before transcription starts. The MLX packages also carry platform markers, so `uv run` does not try to install them on Linux, Windows, or an Intel Mac, where they do not exist. So the most accurate description is "dependency requirements are explicit; early checks happen where possible; branch-specific dependencies are validated on the path that needs them."

### 4.4 The Default Backend Is `mlx` vs. a More General CPU Path

The default backend in `local-transcript` is `mlx`, favoring Apple Silicon GPU execution.

The value of this choice is clear because one of the real engineering gains in this kind of local workflow is not merely "knowing about Whisper," but knowing that:

- Apple Silicon should default to `mlx-whisper`,
- larger and better models can still run much faster on the right hardware,
- CPU transcription is a fallback path, not the main path.

The March 2026 evaluation makes this very visible: the with-skill ASR stage took 116.4s, while the without-skill CPU path took about 670s, a 5.8x slowdown. More importantly, the with-skill run used the larger model and still finished faster. That means the skill is not making a speed-vs-quality trade-off; it is making correct use of platform-specific capability. That run used `balanced`, which is still the default mode; `fast` and `accurate` were not measured.

The fallback is not automatic. On other machines the user has to pass `--backend faster-whisper`; otherwise the run stops on the missing `mlx` import. The skill also requires the agent to say that this is an Apple-Silicon-first tool instead of presenting the two paths as equivalent, because the fallback is usable but not seamless: it runs on the CPU, it is markedly slower, and the local LLM backend needs MLX.

### 4.5 `fast`, `balanced`, and `accurate` Are Fixed Presets

The skill does not expose users directly to a pile of low-level ASR parameters. Instead it collapses them into three presets:

- `fast`,
- `balanced`,
- `accurate`.

`balanced` is the default and the recommended mode. What a mode changes depends on the backend: on `mlx` it is only the Whisper model, on `faster-whisper` also the beam size, the voice-activity detection settings, and the chunk length. If local LLM proofreading is turned on, `fast` also uses the smaller of the two default LLMs.

The key point here is that the main user decision in transcription is usually not "what beam size should I use?" but:

- do I care more about speed or quality right now,
- can this machine afford a more expensive path,
- should LLM proofreading be added as a second-stage correction layer, which no mode turns on by itself.

Fixed presets hide unnecessary tuning complexity while still preserving understandable behavior differences. That makes delivery more stable and reduces trial-and-error. `accurate` is also the largest download on first use, so the skill requires the agent to tell the user before the first run.

**Revised 2026-12-22.** On `mlx` the presets now differ only in the model: `whisper-small-mlx`, `whisper-large-v3-turbo`, `whisper-large-v3-mlx`. `accurate` used to be defined as the turbo model with `beam_size=5`. At first the beam size was never passed to `mlx-whisper`, so the mode decoded exactly like `balanced`. From 2026-08-01 it was passed, and the mode failed, because `mlx-whisper` 0.4.3 has no beam search and raises an error. `fast` named a repository that does not exist. The suite was green because its fake ASR library accepted any argument, and one test even asserted that the beam size was passed. The fake now refuses beam search as the real library does, and an opt-in live test runs every mode on the real library with a short synthetic clip. Whether `accurate` is more accurate than `balanced` on real recordings is still unmeasured.

### 4.6 Three-Layer Caching Is a Core Engineering Choice

`local-transcript` caches three layers:

- extracted WAV audio,
- raw ASR transcript,
- cleaned final transcript.

This is especially important because transcription workflows naturally have high rerun cost and frequent repeated exports. A user may:

- first want `txt`,
- then later ask for `pdf`,
- or rerun the same transcription request for the same input.

What the current script supports most clearly is reusing work for identical inputs and avoiding repeated audio extraction or ASR for format-only re-exports. It does not expose a standalone "refresh clean layer only" path. The clean-cache key covers every cleanup option, the contents of a replacements file, whether OpenCC is available for the conversion to simplified Chinese, and a hash of the script itself; the hand-kept version it replaces had not been raised when the cleaning code changed, so old text could be returned. When any of these changes, the cached ASR text is cleaned again without a new ASR run. So the design should be understood as "reduce repeated work substantially" rather than "any stage can be rerun independently at will."

The keys cover this much because a wrong hit is hard to notice: it returns a plausible transcript that was produced under a different configuration, and nothing in the output reveals it. The raw-transcript key therefore covers the media file, the backend and mode, and the language hint, so that a run with `--language ja` does not reuse an auto-detected result. The media file itself is identified by its path, size, modification time, and samples of its content, because path, size, and a timestamp in whole seconds could all match after a file was replaced.

An interrupted run does not damage the cache either. All three layers are written to a temporary file that gets its real name only once it is complete, and a cache file that does not parse is discarded. For the audio, a later check of the file could not replace this order: when an extraction is stopped with Ctrl-C, `ffmpeg` closes the file properly, so a WAV with only the first minutes of a recording has a correct header and looks finished. An interruption therefore costs a re-run, not a corrupt or shortened transcript. `--force-transcribe` ignores all three layers, so the audio is extracted again as well.

### 4.7 Chinese Cleanup Is Designed as a Multi-Layer Pipeline

The Chinese cleanup path in `local-transcript` is deliberately layered:

1. simplified-Chinese conversion,
2. deterministic replacements,
3. full-width punctuation,
4. contextual LLM proofreading, followed by steps 2 and 3 again (opt-in),
5. proper-noun unification (opt-in).

The layers are separate because Chinese transcription errors are not all the same kind of error:

- some are systematic high-frequency ASR mistakes,
- some require sentence-level context to fix,
- some only become visible as document-wide inconsistency.

Rules alone cannot solve the contextual cases. LLM alone is slower and needlessly expensive for already-known Whisper failure modes. The layered design gives each type of error its own mechanism, and the two steps that guess, LLM proofreading and proper-noun unification, each have their own switch. In a default run, contextual errors and inconsistent names therefore stay in the transcript unless a `--replacements-file` covers them.

### 4.8 Deterministic Replacements and LLM Proofreading Coexist

By default, the script uses a built-in Chinese replacement table, while also allowing an optional external JSON replacement file and an LLM proofreading layer.

The design value is that it separates two error families:

- universal, cross-video Whisper bugs,
- video-specific, domain-specific, or contextual mistakes.

The first family is best handled by deterministic replacement because it is almost free and highly reliable. The second family needs context, from an LLM or from the user.

**Revised 2026-12-22.** The built-in table had 19 entries and now has 3. Replacement is plain substring matching, so an entry damages every correct sentence that happens to contain it. Tests now cover nine of the removed entries with correct sentences that they used to damage. For example, `百度人` → `摆渡人` turned `百度人工智能` into `摆渡人工智能`, `进入区` → `禁入区` broke `进入区块链`, and `虚视` → `叙事` broke `谦虚视为`. An entry may stay only if it cannot occur inside correct text. Corrections for one video or topic, including the `大便车` and `配剂制` examples from the evaluation, belong in a `--replacements-file`, where the user has decided that they fit.

The same principle, not damaging correct text in order to fix wrong text, changed two more rules. The ending is no longer trimmed by length, which silently removed real last words such as "再见" or "forty two"; only a repeated ending is reduced, to one copy, and the run log says so. And in Chinese and Japanese, punctuation is no longer turned into half-width by Unicode normalisation.

### 4.9 LLM Proofreading Is Opt-In (revised 2026-08-02)

The skill originally turned LLM proofreading on by default for Chinese and off
for English, reasoning that Chinese ASR output carries more homophone and
near-sound errors and therefore has more to gain. The reasoning about *where the
errors are* was right. The assumption that the local model *fixes* them was
never measured, and when it finally was, it did not hold.

Measured on three 30-minute Chinese podcast transcripts with the `local`
backend (`Qwen2.5-7B-Instruct-4bit`):

- zero of roughly 130 human-identified homophone errors were corrected
  (需求策/需求侧, 地域难度/地狱难度, 天王/天网, 万物被裹/万物百吉饼, …);
- three chunks across two runs failed validation, exhausted their retries and
  fell back to the unproofread original;
- one chunk copied the prompt's own `待校对文本:` label into the transcript body
  (validation now rejects that, but it shipped);
- the pass consumed 350s of a 510s run — still the main runtime cost, now with
  no measured benefit to set against it.

So `--llm-backend` defaults to `none`. Both backends remain available per run.
Every language other than Chinese also needs `--llm-proofread-en`, because the
prompt is written for Chinese and has not been measured on anything else.

The scope of this claim: three transcripts, one speaker, one backend. It is not
a verdict on LLM proofreading generally, and the `claude` backend was never
measured. It is enough to stop paying the cost by default — the burden of proof
belongs on the feature, not on the user who has to clean up after it.

A separate lesson sits underneath this one. The same runs produced 128–185 `,，`
artifacts per transcript, which looked like more LLM damage and was cited as
such. It was not: `join_lines()` treated a halfwidth comma as unpunctuated and
appended a full-width one. Blaming the model for the pipeline's own bug nearly
buried a real defect, and is why §4.9's revision separates *measured model
behaviour* from *artifacts we manufactured ourselves*.

The March 2026 evaluation does not contradict this measurement. It ran the
LLM together with a larger replacement table and proper-noun unification, and
its report credits nine of the same corrections both to the LLM and to those two
steps, so it did not show what the LLM contributed on its own.

In a transcript, a plausible but wrong rewrite does more damage than a surviving
ASR typo. The prompt therefore asks only for corrections the model is sure of.
The measurement above used an earlier prompt that asked for as many corrections
as possible; the current one has not been measured.

When the pass is turned on, its output is still checked before it is used. The
script first cuts off a remark in front of the text, such as `以下是校对后的文本：`,
whether it stands on its own line or on the same line as the text. Speakers also
begin with `好的，…` or `以下是…`, and a lost sentence is worse than a remark that
stays. So a remark is cut only if the first words behind it are the first words of
the source, each at its place, and the source does not open with the remark or
something close to it. Behind a separate line that only a model writes, such as the
one above, a roughly equal opening is enough. Otherwise the remark stays, and the
checks below decide. The script then rejects
the answer if it is much shorter or longer than the source, still opens with
commentary or does not open like the source, collapses the line structure, loops on one line, introduces a number
the source does not contain, or echoes a label from the prompt. On both backends,
a chunk that fails or is rejected is tried once more; after that the original
text is kept, and the run log reports how many chunks were not proofread.

### 4.10 Proper-Noun Unification Is Opt-In and Runs After the LLM Pass

With `--unify-names`, `local-transcript` performs an additional limited CJK variant-consolidation pass at the end of the Chinese cleanup, merging certain low-frequency near-duplicate forms into a dominant form when they match the script's heuristics.

The pass addresses one specific problem: the same name can appear in slightly different forms in different parts of a transcript. It is not general entity resolution; it is a bounded document-level consistency safeguard for CJK variants of 3 to 4 characters. In the March 2026 evaluation, when the pass still ran by default, it merged two one-off variants of "哈萨尼" into the dominant form.

It is off by default because it counts character sequences and has no dictionary, so it cannot tell a misrecognized name from a different word. With 11 occurrences of `苹果汁` (apple juice) and a single `苹果醋` (apple vinegar), it rewrites `苹果醋` as `苹果汁`. The skill recommends it only when the audio is full of names and someone will read the run log, which prints every substitution.

### 4.11 Externalizing the Script Is Such an Important Skill Design Choice

The core capability of `local-transcript` is not only written in `SKILL.md`; a much larger share of the engineering logic lives in `scripts/local_transcript.py`.

This is highly efficient because:

- the complex execution logic does not need to be loaded into the model context every time,
- the skill can stay focused on orchestration and parameter strategy,
- the real engineering capability executes through the script at near-zero context cost.

This is also a major reason the token efficiency was so strong in the March 2026 evaluation: more than a thousand lines of execution logic run through the script rather than consuming model context.

Material that only a maintainer needs is kept out of `SKILL.md` in the same way. How to measure transcription quality is described in `references/quality-evaluation.md`, which a normal transcription does not need to load.

### 4.12 Output Contract with Backend, Cache, and Proofreading Status

The Output Contract requires:

- input,
- language,
- backend,
- mode,
- model,
- LLM proofreading status,
- requested formats,
- cache status,
- final paths,
- total time,
- warnings from the run log.

The value here is that the result becomes more than "here is your file." It becomes "here is the execution path the run actually took." That matters for:

- reproducing problems,
- comparing different modes,
- checking whether cache reuse actually happened,
- tracking whether the result went through cleaning and LLM proofreading.

It makes local media processing far less of a black box. For the record to be worth reading, a step that did not run must not be reported as done. A missing `claude` CLI therefore stops the run, because returning the text unchanged would look like a successful proofread and would be cached as one. For the same reason, warnings about collapsed endings and unproofread chunks are stored with the cleaned text, and a later run that reuses it from the cache repeats them. The log does not list what the replacement table or the LLM corrected, though, so this is closer to a high-visibility execution record than to a perfectly precise audit log.

### 4.13 Paragraph Breaks Are Layout, Not Sentence Boundaries

Whisper's Chinese output has almost no sentence-ending punctuation; five periods in a 10,000-character transcript is typical. The script therefore cannot always end a paragraph where a sentence ends. It waits for a real sentence ending, lets the paragraph run a little past its target length while it waits, and then breaks anyway, without adding a period.

A paragraph that ends without punctuation simply continues in the next one. Adding a period at every length-based break would split single sentences in two and claim a boundary that the speaker never made. Only the last paragraph of a Chinese or Japanese transcript is given a period, because the document really does end there. Inside a paragraph, recognized lines that end without a mark are joined with a comma: with nothing between them they would run together, and a comma does not claim that a sentence ended there.

### 4.14 Three Kinds of Checks Answer Different Questions

The skill separates its checks by what each one can show:

- the regression suite tests the pipeline around the ASR library with canned text, so it cannot show that a mode runs on the real library,
- an opt-in live test transcribes a short synthetic clip in every mode, and has to be run after any change to a model name or to the arguments passed to the ASR library,
- `scripts/run_quality_eval.py` measures the character error rate and the recall of listed names against a reference transcript.

The live test exists because two of the three modes were once broken while the regression suite was green (see 4.5). The quality evaluator is cautious in the same way. Without a corpus it exits with 2 and grades nothing, so a missing measurement cannot be read as a good result. It counts the characters a step fixed and the characters it broke separately, so a step that repairs one word while breaking another does not average out. A corpus can be built from synthetic speech, but that speech has no accent, noise, or hesitation, so its error rate is a floor and not an accuracy estimate.

Two questions are still open: whether `accurate` has a lower error rate than `balanced` on real recordings, and whether proofreading with the current prompt removes more errors than it adds, on either backend.

## 5. Problems This Design Solves

Combining the current `SKILL.md`, script behavior, and the evaluation report, the skill solves the following problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| Raw ASR output is not reusable | End-to-end workflow + final export | Produces directly usable document artifacts |
| Apple Silicon performance is wasted | Default `mlx` backend | Improves both speed and quality |
| Chinese homophone and semantic errors remain | A small safe replacement table, a user replacements file, opt-in LLM proofreading | Fixes known errors; a default run does not guess at the rest |
| Cleanup damages text that was already correct | An entry rule for the built-in table, separate switches for the steps that guess, trimming only repeated endings, no added periods at paragraph breaks | Lowers the risk that a correct sentence is rewritten |
| Simplified/traditional and punctuation are inconsistent | OpenCC + punctuation normalization | Makes output more natural for Chinese reading |
| The same proper noun appears under many spellings | Opt-in proper-noun unification (`--unify-names`) | Improves consistency in recordings with many names |
| Rerun cost is too high | Three-layer audio/raw/clean cache | Reduces rerun cost for repeated execution of the same input and for format re-exports |
| Output format needs are left implicit | Format Resolution Gate | Prevents wrong-format delivery |
| Execution is hard to audit | Output Contract | Makes backend, mode, cache, timing, and warnings visible |
| Tests pass but a mode fails on the real library | An opt-in live test for every mode | A wrong model name or an unsupported argument shows up in a real run |

## 6. Key Highlights

### 6.1 It Treats Transcription as Document Delivery, Not Speech Recognition

This is the most important positioning difference in the skill. Its target is the finished transcript artifact, not the raw recognition output.

### 6.2 Its Apple Silicon Default Path Is a Major Engineering Strength

`mlx-whisper` plus local GPU execution is one of the skill's biggest engineering advantages, and the March 2026 evaluation validated this directly for the default `balanced` mode.

### 6.3 Its Chinese Cleanup Pipeline Is Unusually Complete

Simplified conversion, deterministic replacements, and punctuation always run; LLM proofreading and proper-noun unification are separate opt-in layers.

Other languages take a simpler path. Cantonese is treated as Chinese, Japanese is joined without spaces, and the rest keep their spaces. For PDF output, reportlab draws a missing glyph as a black box without an error, so the font is chosen by checking it against the transcript, and a PDF that would be unreadable is refused.

### 6.4 Its Layered Cache Matches Real Repeat-Use Workflows

This makes it more than a one-shot script. It can support repeated export and format changes like a production workflow, even though the current cache granularity is not a fully independent stage-by-stage refresh interface.

### 6.5 Externalizing the Script Is a Big Token-Efficiency Win

Complex logic runs in the script while the LLM only loads orchestration rules. That is a key reason the March 2026 evaluation rated the token efficiency of that version so highly.

### 6.6 The Current Version Adds Value Mainly Through Engineering Completeness

The March 2026 evaluation tested the version of that time on one 30-minute Chinese video: all 17 assertions passed with the skill, and only 1 passed without it. The other 16 fall into two groups:

- 12 concern wrong words and names. Two of them passed only because that ASR run did not produce the error; the report credits the rest to LLM proofreading, the replacement table, and proper-noun unification. These mechanisms are now opt-in or much smaller, so a default run no longer makes most of these corrections.
- 4 concern simplified Chinese, paragraphing, full-width punctuation, and speed. The mechanisms behind them still run by default.

The report also lists caching and multi-format export, but the run used `--format txt --force-transcribe`, so neither was exercised. The skill has not been evaluated again since it changed. The value of a default run today therefore lies mainly in the engineering around recognition: fast local transcription, consistent Chinese formatting, cache reuse, and finished output files. `local-transcript` is not a single-point optimization; it is a full local transcription engineering practice.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Turning a local audio or video file into a finished transcript | Very suitable | This is the core use case |
| Chinese media transcription | Very suitable | Simplified conversion, full-width punctuation, and paragraphing run by default; most homophone errors still need a replacements file or manual correction |
| Local transcription on Apple Silicon | Very suitable | The default `mlx` path is a major advantage |
| Transcription on an Intel Mac, Linux, or Windows | Usable, with limits | It needs `--backend faster-whisper`, which runs on the CPU and is markedly slower; the local LLM backend is not available |
| Exporting into `txt`, `pdf`, or `docx` | Suitable | The export path is already built in |
| Repeated transcription tasks that may need reruns | Suitable | The layered cache is highly valuable |
| Cases where only a rough raw transcript is needed | Not always | The full pipeline may be heavier than necessary |
| PDF output in Arabic, Hebrew, or Hindi | No | The script refuses to write such a PDF; `docx` or `txt` works |
| Remote URLs or non-local files | No | The skill is scoped to local file paths |

## 8. Conclusion

The real strength of `local-transcript` is not that it can run Whisper locally once. It is that it systematizes the engineering judgments most often skipped in local transcription work: confirm the output format and dependencies first, choose the right ASR backend and mode, reduce rerun cost through layered cache reuse, then upgrade the raw recognition result into a finished transcript through simplified conversion, deterministic replacements, and optional LLM proofreading and proper-noun unification, and finally explain the whole execution through structured output. The steps that could change correct text are kept small, printed in the run log, or switched off by default.

From a design perspective, the skill embodies a clear principle: **high-quality transcription is not just "recognize the words"; it is making the words fast enough, accurate enough, clean enough, and repeatable enough to become stable document output.** That is why it is especially well suited to Chinese local-media transcription and finished transcript delivery.

## 9. Document Maintenance

This document should be updated when:

- the Workflow, Format Resolution Gate, Dependency Gate, LLM Proofreading Is Opt-In, Known Risks and Their Switches, Default Behavior, Cleaning Rules, or Output Contract in `skills/local-transcript/SKILL.md` change,
- the default backend, mode presets, cache keys, LLM proofreading logic, proper-noun unification logic, paragraphing, output exporters, or dependency list in `skills/local-transcript/scripts/local_transcript.py` change,
- key rules in `skills/local-transcript/scripts/zh_replacements.json` change,
- the checks or the "Not measured yet" list in `skills/local-transcript/references/quality-evaluation.md` change,
- key supporting conclusions in `evaluate/local-transcript-skill-eval-report.md` or `evaluate/local-transcript-skill-eval-report.zh-CN.md` change.

Review quarterly; review immediately if the backend default strategy, Chinese cleanup pipeline, or caching mechanism of `local-transcript` changes substantially.

## 10. Further Reading

- `skills/local-transcript/SKILL.md`
- `skills/local-transcript/references/quality-evaluation.md`
- `skills/local-transcript/scripts/local_transcript.py`
- `skills/local-transcript/scripts/zh_replacements.json`
- `skills/local-transcript/scripts/run_quality_eval.py`
- `skills/local-transcript/scripts/tests/test_local_transcript.py`
- `skills/local-transcript/scripts/tests/test_live_modes.py`
- `evaluate/local-transcript-skill-eval-report.md`
- `evaluate/local-transcript-skill-eval-report.zh-CN.md`
