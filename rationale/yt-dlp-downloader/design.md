---
title: yt-dlp-downloader skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# yt-dlp-downloader Skill Design Rationale

`yt-dlp-downloader` is a probe-first framework for generating and, when possible, executing yt-dlp download commands. Its core idea is: **the hard part of high-quality yt-dlp assistance is determining what the user is actually trying to download, what formats and subtitles are really available, whether a watch URL might accidentally trigger a full playlist, whether the current environment can safely execute the command, and ensuring that a recommended command is never presented as a successful download unless it actually ran.** That is why the skill turns Scope Classification, Dependency, Ambiguity Resolution, Probe, Auth Safety, Execution Mode, and Execution Integrity into one fixed seven-gate workflow. The gates run in strict order, and a gate that fails blocks every step after it. A finished command is not treated as proof either: yt-dlp also exits 0 when it skips a download, so the last gate checks the output and the file before it reports success.

## 1. Definition

`yt-dlp-downloader` is used for:

- generating and, when conditions permit, executing yt-dlp download commands,
- handling single videos, fixed resolution downloads, playlists, audio extraction, subtitles, authenticated content, live streams, and SponsorBlock use cases,
- making format and subtitle decisions from probes rather than guessed format IDs or language codes,
- applying safe defaults such as resume, no-overwrite, retries, titles truncated by bytes, and file names that state the version, with a download archive only for playlists and batches,
- choosing a fix from the error message when a download fails or stalls,
- and reporting execution status in a structured way so users know whether the command actually ran and what to do next.

Its output is not just the final command. It also includes:

- scenario,
- inputs,
- probe decision or probe-result summary,
- final command,
- execution status,
- output location,
- next step.

From a design perspective, it is closer to a download-command governance framework than to a quick yt-dlp parameter prompt.

## 2. Background and Problems

The skill is not solving "models do not know yt-dlp." It is solving the fact that default download advice tends to drift into several high-risk distortions:

- guessing format IDs, subtitle languages, or resolution selectors without probing,
- accidentally downloading a full playlist when the user only wanted one video,
- reporting or implying success even though no command was actually executed.

Without an explicit process, the most common failures cluster into ten categories:

| Problem | Typical consequence |
|---------|---------------------|
| No scenario classification first | playlist, subtitle, audio-extraction, and SponsorBlock rules get mixed together |
| No dependency check first | merge / extract / embed commands are recommended even when `ffmpeg` is unavailable |
| No ambiguity resolution | the assistant does not know whether the user wants the full playlist, one video, or which subtitle language |
| No probe step | format IDs, subtitle availability, and playlist scale are guessed |
| Limits are written as preferences | `-S "res:1080"` still downloads 1440p when nothing smaller exists |
| No auth-safety boundary | cookies drift into paywall / DRM / circumvention advice |
| No safe defaults | playlist re-runs download moved or renamed items again, and long titles overflow the path |
| Execution status is not stated honestly | users think the file was downloaded when only a command was recommended |
| Exit code 0 is taken as proof of a download | yt-dlp also exits 0 when it skips, so a second request for the same video, such as an MP3, can end with no new file |
| No structured report for complex requests | commands can be reused less safely because users cannot tell why the flags were chosen |

The design logic of `yt-dlp-downloader` is to answer "what scenario is this, what is still ambiguous, which formats and subtitles really exist, whether auth is required, whether the environment can execute, and how to degrade honestly if it cannot" before assembling the final command.

## 3. Comparison with Common Alternatives

It helps to compare it with a few common alternatives:

| Dimension | `yt-dlp-downloader` skill | Asking a model to "give me a yt-dlp command" | Writing a familiar command from memory |
|-----------|---------------------------|----------------------------------------------|---------------------------------------|
| Scenario classification | Strong | Weak | Weak |
| Probe discipline | Strong | Weak | Weak |
| Playlist safety guard | Strong | Weak | Weak |
| Safe defaults | Strong | Weak | Weak |
| Auth-safety boundary | Strong | Medium | Weak |
| Honest degradation | Strong | Weak | Weak |
| Structured execution report | Strong | Weak | Weak |
| Multi-scenario overlay handling | Strong | Medium | Weak |

Its value is not only that the command looks more complete. Its value is that download advice becomes safer, more auditable, and more reusable under real-world conditions.

## 4. Core Design Rationale

### 4.1 Scope Classification Comes First

The first step in `yt-dlp-downloader` is not command generation. It is mapping the request into one primary scenario:

- Single video,
- Fixed resolution,
- Playlist,
- Audio extraction,
- Subtitles,
- Authenticated,
- Live stream,
- SponsorBlock.

If the request is composite, the skill requires selecting a primary scenario first, then overlaying secondary flags, and documenting the composition in the Output Contract's Scenario field.

This is critical because many yt-dlp mistakes are not caused by a single wrong flag. They come from mixing multiple scenarios without choosing a stable base template. A request like "playlist + 720p + SponsorBlock + Chinese subtitles" is not just four independent wishes. It needs a Playlist base template first, then resolution, SponsorBlock, and subtitle logic layered on top. The most complex case in the March 2026 evaluation showed exactly this: the skill's advantage was not basic syntax, but combination discipline.

### 4.2 The Dependency Gate Must Be Up Front

Before execution, the skill requires checking:

- `yt-dlp --version`,
- `ffmpeg -version`.

It also explicitly states that `ffmpeg` is required for:

- merging video + audio,
- embedding subtitles,
- extracting audio,
- and embedding thumbnails.

`--merge-output-format` alone does not need it. It only names the container for a merge and does nothing with a format that already contains video and audio.

It further adds the `yt-dlp-ejs + JS runtime` requirement for full YouTube support, which explains a major class of extraction failures. Each yt-dlp release needs a matching `yt-dlp-ejs`, so the skill asks for the two to be installed together rather than adding `yt-dlp-ejs` on its own, and it gives a command that shows which runtime and version are actually in use.

This is mature design because many failures that look like "command problems" are really environment problems. Without this gate, it is easy for an assistant to misdiagnose the issue as a bad URL or bad format choice instead of first checking the dependency chain.

### 4.3 The Ambiguity Resolution Gate Asks About Intent, Not About Vague Quality Wording

`yt-dlp-downloader` explicitly stops to ask when:

- no URL is provided,
- the output directory is missing and matters for batch/playlist downloads,
- a stated constraint, such as a storage cap or a target device, needs a number that the user has not given,
- a playlist URL is given but full-playlist vs single-video intent is unclear,
- subtitles are requested without a language,
- multiple URLs are given without clear batching intent.

This matters because download tasks often look simpler than they are. One missing clarification can completely change the correct command. The canonical example is a YouTube URL with `list=`: a request for one video can silently turn into a full-playlist download. For a watch URL, the skill settles this with a default, `--no-playlist` (see 4.5). For a playlist URL whose scope is unclear, it asks.

Vague quality wording is deliberately left out of the list. "Good quality", "high quality", and "best" all resolve to the default selector, and the skill states that assumption in the Inputs field of its report. Correcting one line of a delivered command costs the user far less than answering a question they did not think they had to answer. SponsorBlock requests are handled the same way: "skip sponsors" removes only `sponsor,selfpromo,interaction`, and `all` is used only when the user clearly asks for everything, because it also removes intros, outros, and filler.

### 4.4 The Probe Gate Is the Core of the Skill

The Probe Gate is the skill's most distinctive design choice. It explicitly requires:

- `yt-dlp -F` for specific resolution / codec / format requests, and for sites that often change their formats,
- `yt-dlp --list-subs` when subtitle availability matters,
- `--flat-playlist` when playlist scale is unclear or large,
- `--simulate --skip-download` when auth or redirects may matter.

And it only permits probe skipping in the simple case of a public single video where the user already accepts default best quality.

This is the methodological core of the skill. In the evaluation, Probe decision compliance was one of the clearest skill-only deltas: with-skill was `3/3`, without-skill was `0/3`. That shows the real increment is not "knowing more yt-dlp flags." It is knowing when experience-based guessing is not acceptable.

### 4.5 `--no-playlist` Is a Safety Rule While `--yes-playlist` Is an Explicit-Intent Rule

The skill constrains playlist behavior at two different levels:

- single-video watch URLs default to `--no-playlist`, which is explicitly written into the skill's Safety Rules,
- full playlist intent should be made explicit with `--yes-playlist`, which serves as the corresponding explicit-intent decision rule.

This matters because it addresses one of the highest-risk baseline gaps found in the evaluation. YouTube watch URLs frequently carry `&list=` parameters, and omitting `--no-playlist` can trigger large accidental downloads with major time, bandwidth, and storage costs.

That is why `--no-playlist` is not treated as a cosmetic recommendation. It is a safety rule. `--yes-playlist` matters for the opposite reason: when the user truly wants the full playlist, the command should say so explicitly instead of relying on ambiguous default behavior.

### 4.6 Safe Defaults Are Fixed as a Default Contract

The skill's defaults are not a loose grab bag. They are a stable set:

- `--continue`,
- `--no-overwrites`,
- `--xff never` (see 4.7),
- `--retries 10 --fragment-retries 10`,
- `-o "<dir>/%(title).180B [%(id)s].%(ext)s"`, with the version added to the name when it is not the default (`720p`, `h264`, `audio`),
- `--download-archive` for playlists and batches only.

yt-dlp creates the target directory itself, so a normal download needs no other tool. For batches, troubleshooting, or unstable networks, the skill also recommends `tee`-based logging. That command causes a permission prompt, because `mkdir` and `tee` are left out of `allowed-tools`: `tee` can write to any file. Two steps come before it: create the target directory and run `set -o pipefail`. Without the directory, `tee` cannot open the log, and a good download is reported as failed. Without `pipefail`, the shell reports the exit status of `tee`, and a failed download looks like a success.

This is mature design because many yt-dlp problems are not failures to run the command at all. They are failures of repeatability and resilience:

- a playlist re-run checks every item again and downloads anything that was moved or renamed,
- an interrupted download starts over because the re-run uses another format or file name,
- long titles overflow the path,
- large runs fail without useful logs.

In the March 2026 evaluation, all three runs with the skill included an archive, retries, and a truncated title, while no run without it included an archive or a truncated title. That shows the base model leaves these protections out. It says nothing about reliability, because every run only recommended a command without executing it. It also describes an earlier set of defaults: the archive rule and the truncation rule have both changed since.

**Why the archive left the single-video defaults (2026-12-22).** The archive records only the video ID, and `--no-overwrites` compares only the file name. Together they skipped any second request for the same video, such as an MP3, a 720p copy, or an H.264 copy, with exit code 0. Moving the version into the file name fixes this without tracking what was downloaded before, and a plain re-run still keeps the existing file. A separate archive for audio under an unchanged file name was rejected: on sites that only offer combined files, yt-dlp then converts and deletes the video that is already there. A playlist wanted in a second version uses both, a separate archive file and a suffix in the file name.

**Why subtitles are the exception.** The subtitle template keeps the plain file name on purpose: if the video is already there, yt-dlp keeps it and embeds the subtitles into it.

**Why truncation counts bytes.** Linux limits file names to 255 bytes in most file systems. `.200s` counts characters, so 200 Chinese characters take 600 bytes. The limit of 180 leaves room for the ID, the version suffix, and temporary endings such as `.f616.mp4.part`.

### 4.7 The Auth Safety Gate Separates "Can" from "Should"

The skill supports cookies and browser-session extraction, but it also sets very clear boundaries:

- cookies are only for content the user is authorized to access,
- `--cookies-from-browser` is preferred,
- users must never paste raw cookies into chat,
- cookies must never be described as a way to bypass paywalls, DRM, or geographic restrictions,
- cookies are not recommended unless auth is plausibly required,
- when auth is required but unavailable, the skill stops at a recommended command.

The rule on geographic restrictions also needs a flag, because yt-dlp works around them by default. For some sites it sends a forged `X-Forwarded-For` header from the start, and for others it tries again with one after the site refuses the video. Probes do this too. Every documented command that names a URL therefore carries `--xff never`, and a test fails if one lacks it.

This is important because yt-dlp guidance naturally risks drifting into technically possible but inappropriate assistance. `yt-dlp-downloader` preserves legitimate authenticated-access workflows while blocking abusive framing at the rule level.

### 4.8 Execution Mode and Honest Degradation Are Separate Layers

`yt-dlp-downloader` auto-selects among:

- Full,
- Degraded,
- Blocked.

And it explicitly defines them as:

- Full: the dependencies that the command needs are present and the command actually ran, so success / skip / failure details can be reported,
- Degraded: only a recommended command and assumptions may be given; no success, file size, or format availability claims,
- Blocked: `yt-dlp` is missing, `ffmpeg` is missing although the command needs it, or the request involves DRM / unauthorized access, so the blocker must be stated directly.

A missing `ffmpeg` counts as a blocker because yt-dlp itself does not stop there: the default command exits 0 and leaves the video and the audio as two separate files. Commands that do not need `ffmpeg`, such as probes, still run.

This is especially important because download assistance easily creates a false sense of execution: the command looks complete, so the user assumes the job is done. The skill forces a clean boundary between "command recommendation" and "command execution."

### 4.9 The Execution Integrity Gate Is the Final Honesty Constraint

The skill explicitly requires:

- if the command ran, report destination, success/failure, and relevant stderr/stdout summary,
- if it did not run, say `Not run in this environment`.

A command that ran is still not enough to report success, because yt-dlp also exits 0 when it skips a download. The skill therefore reads the output and confirms that the expected file exists:

- `has already been recorded in the archive` means that nothing was downloaded, and the file may not even exist,
- `has already been downloaded`, when it names the final file, means that an existing file was kept, whatever its quality,
- if only `.part` or `.f<id>.<ext>` files are left, a stream or the merge failed.

The first two are reported as skipped, the last as failed.

This is critical because assistants often produce language that sounds like successful execution even when no shell execution happened. In the evaluation, the degraded-mode declaration was checked only in the single-video scenario: without-skill missed it, while with-skill made "not run" part of the contract itself. This lets users distinguish between:

- whether the command looks reasonable,
- whether the command actually executed,
- whether the executed command produced the file.

### 4.10 Output Contract as a Second Major Design Axis

`yt-dlp-downloader` requires every response to include seven fields:

1. Scenario
2. Inputs
3. Probe
4. Final command
5. Execution status
6. Output location
7. Next step

Execution status takes one of four values: ran successfully, skipped, failed, or not run.

The value of this is not just tidiness. It makes a complex download command auditable:

- which scenario template was chosen,
- which inputs were user-provided versus assumed,
- whether probing was skipped or performed and why,
- what to change next if the command fails.

In the evaluation, Output Contract compliance was a clear skill-only difference: with-skill `3/3`, without-skill `0/3`.

### 4.11 Multi-Scenario Overlay Handling Is So Valuable

Real yt-dlp requests are often combinations such as:

- playlist + resolution cap,
- subtitles + embedding,
- audio extraction + subtitle saving,
- SponsorBlock + MP4 output.

`yt-dlp-downloader` does not flatten these into an arbitrary pile of flags. It insists on:

- choosing a base scenario template first,
- overlaying secondary scenario rules second,
- combining the file-name suffixes too, for example `%(height)sp h264`,
- documenting the composite relationship in the report.

That gives complex requests a stable structure instead of relying on last-step flag improvisation.

### 4.12 The Real Increment Is Workflow Governance vs. Basic Syntax

The evaluation already shows that the baseline model knew a fair amount of basic yt-dlp syntax, including:

- `bestvideo+bestaudio/best`,
- `--audio-format mp3`,
- `[height<=720]`,
- `--sponsorblock-remove`,
- `--embed-subs`.

The real gaps were elsewhere:

- missing `--no-playlist`,
- missing `--download-archive` for the playlist,
- missing title truncation,
- no Probe framework,
- no Output Contract,
- no honest degraded-mode declaration.

That means the core value of `yt-dlp-downloader` is not teaching yt-dlp from zero. It is making real download assistance safer, more explicit, and more reproducible.

These results have limits. The evaluation ran three scenarios, once with the skill and once without it, on a setup where yt-dlp was not installed. It therefore judged recommended commands, not downloads. It contained no authenticated or live-stream request. It measured the version of 2026-03-12 and was not re-run, so its scores say nothing about later rules such as version-carrying file names and skip detection. Repeat requests for the same video are now run offline by the tests instead (see 4.16).

### 4.13 Hard Limits Go into `-f`, Preferences into `-S`

The default is `-f "bv*+ba/b" --merge-output-format mp4`. It picks the best streams by quality, not by codec, so the resulting MP4 may contain VP9 or AV1 video and Opus audio. When the user asks for something more specific, the skill separates limits from preferences:

- A limit, such as "at most 1080p" or "must be H.264", becomes a bracket filter in `-f`, or an exact format ID if the probe of that video has listed one that fits. If no format matches, yt-dlp reports `Requested format is not available`, and the skill says so instead of silently delivering another format.
- A preference, such as "H.264 if possible", goes into `-S`, which only ranks what `-f` leaves. On its own, `-S "res:1080"` still downloads 1440p when nothing smaller exists.

The skill's own guide once confused the two: it called a command a hard filter although its `-f` did not limit the resolution at all. The tests now require every passage that shows a resolution as a sort value to say that it is a preference and not a limit.

The skill also settles three cases that a simple selector gets wrong:

- **Compatibility.** A file that must play on older TVs, editors, or phones has its own template. `[ext=mp4]` alone does not guarantee a codec, so that template filters the video and audio codecs in both branches.
- **Portrait video.** For Shorts, Reels, and TikTok, "1080p" means 1080 pixels wide, so the cap goes on `width`. A height cap would skip 1080x1920 and pick 608x1080. The probe shows which case applies.
- **Codecs that MP4 cannot hold.** The merge then fails, and the retry allows MKV. `mp4/mkv` is not the default, because common VP9 and Opus downloads would then become MKV.

### 4.14 Recovery Starts from the Error Message

`references/safety-and-recovery.md` maps error messages and symptoms to fixes, for example:

- **403 on YouTube.** The skill first reads the warnings above the error. If they report a failed JavaScript challenge, the cause is not auth, and cookies or rate limits will not help.
- **Throttling near the end of a large download.** The skill re-runs the same command with `--continue`, a rate limit, and one fragment at a time. The format and the file name must stay the same, because otherwise yt-dlp does not find the `.part` file and starts over.
- **Unexpected extraction failures.** The skill updates yt-dlp before it debugs further, because sites change their anti-bot measures and an old version is a common cause. The update has to match the way yt-dlp was installed: `yt-dlp -U` works only for the standalone binary, and pip or Homebrew installs refuse it. An update changes the user's system, so the skill first says which command it is about to run.
- **Region restrictions.** yt-dlp's own error message suggests a VPN or `--proxy`. The skill does not pass that on. It reports the restriction, stops, and offers to look for a source that is officially available where the user is.

### 4.15 References Are Loaded Only When the Request Needs Them

A simple public single-video request needs no reference file. `SKILL.md` already contains the whole command, and loading more would cost context and gain nothing. Other requests load only the files that match them:

| File | Loaded for |
|------|------------|
| `scenario-templates.md` | every scenario other than a simple public single video |
| `golden-examples.md` | composite scenarios, or when the shape of the report is unclear |
| `decision-rules.md` | a choice between format selectors, playlist modes, or subtitle strategies, or a second version of a video that was already downloaded |
| `format-selection-guide.md` | a specific quality, codec, HDR, AV1, or resolution |
| `safety-and-recovery.md` | errors, throttling, cookies, or private content |
| `anti-examples.md` | reviewing or self-checking a generated command |

The four most critical anti-examples are written into `SKILL.md` itself.

### 4.16 Documented Commands Are Run, Not Only Read

The skill mainly produces commands, and a text-level test cannot tell a working command from a plausible-looking one. A past accident showed this: a repository-wide replace corrupted `--merge-output-format` in every template that merges audio and video, and the text-level tests stayed green because their assertion had been corrupted too. The tests now check the commands in three ways:

- **Parsing.** `scripts/extract_commands.py` takes every line that starts with `yt-dlp` out of the bash blocks, removes the URL, and passes the rest to the installed yt-dlp, whose option parser checks the flags, their values, and the `-f` expression without network access. Most selectors and sort values in `format-selection-guide.md` are shown without a full command, so `scripts/tests/test_format_expressions.py` checks them: a small grammar needs no yt-dlp and therefore also runs in CI, and where yt-dlp is installed, every expression must also select a format from a sample list.
- **Option names.** Every long option must match a complete option name in `yt-dlp --help`. An abbreviation that works today is rejected, because it breaks as soon as another option shares the prefix.
- **Behavior.** The single-video, resolution, audio, subtitle, playlist, merge-retry, and logging commands run on small media files generated locally, including a second request for the same video. For live streams, only the file names are checked. A small local extractor that refuses a video by country shows that yt-dlp forges the header without `--xff never` and not with it.

When yt-dlp or ffmpeg is missing, `scripts/run_regression.sh` does not claim a full pass: it exits 3 and says that command verification did not run. A full pass also has limits. It does not show that a command works on a live site or behaves the same on a newer yt-dlp, and the local runs do not cover SponsorBlock, cookies, or recording a live stream. For facts that change between releases, such as the minimum JS runtime versions and the sites that support `--live-from-start`, the docs name the place to re-check them, because both had already gone out of date once.

## 5. Problems This Design Solves

Combining the current `SKILL.md`, key references, and the evaluation report, the skill solves the following problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| Wrong base template for mixed requests | Scope Classification | Command structure becomes more stable |
| Commands fail because dependencies are missing | Dependency Gate | Failure diagnosis improves |
| User intent is under-specified | Ambiguity Resolution Gate | Fewer misdownloads |
| Formats or subtitles are guessed | Probe Gate | Parameter choice becomes more reliable |
| A limit is written as a preference | Limits in `-f`, preferences in `-S` | When nothing fits the limit, yt-dlp reports an error instead of downloading another format |
| Single-video intent triggers full-playlist download | `--no-playlist` / `--yes-playlist` rules | Safety improves sharply |
| Repeat runs, interrupted transfers, or path issues | Safe defaults | Execution resilience improves |
| The same video requested again in another version | Version in the file name; archive for playlists and batches only; skip messages checked in Execution Integrity | The second request produces its own file, and a skip is not reported as a download |
| Cookie advice drifts out of bounds | Auth Safety Gate | Safety boundaries stay clear |
| Recommended commands look like completed downloads | Execution Integrity + Honest Degradation | Reporting stays honest |
| The wrong fix is applied to an error | Recovery by error message | The cause is checked before cookies or rate limits are tried |
| Documented commands break without anyone noticing | Tests that parse and run the commands | A wrong flag, a broken selector, or a skipped second request fails the tests |

## 6. Key Highlights

### 6.1 Probe-First Is the Skill's Most Distinctive Design Choice

It turns "inspect available formats and subtitles first" into a hard workflow rather than an optional best practice.

### 6.2 The Playlist Safety Guard Is Exceptionally Practical

`--no-playlist` / `--yes-playlist` blocks one of the most common and expensive yt-dlp mistakes before execution.

### 6.3 Safe Defaults Are Core Reliability Infrastructure, Not Decoration

Resume, retries, version-carrying file names, title truncation, and an archive for playlists directly address repeatability, resilience, and filesystem safety.

### 6.4 Honest Degradation Rigidly Separates Recommendation from Execution

That prevents users from mistaking a suggested command for a completed download.

### 6.5 The Output Contract Makes Complex Commands Reviewable

In multi-scenario requests especially, the Scenario / Probe / Next step fields greatly improve explainability.

### 6.6 Its Real Increment Is Safety and Process, Not Basic Syntax Knowledge

The March 2026 evaluation shows that the baseline's basic yt-dlp syntax was often reasonable. The real improvement came from probe discipline, safety defaults, playlist guards, structured reporting, and execution honesty. That means the core value of `yt-dlp-downloader` is command governance rather than parameter encyclopedism. The evaluation covers an earlier version of the skill, and 4.12 describes what it does not show.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Single videos, playlists, audio extraction, subtitle downloads | Very suitable | These are core use cases |
| Composite requests such as playlist + 720p + subtitles + SponsorBlock | Very suitable | The overlay model is strong here |
| Auth-required content the user is legitimately allowed to access | Suitable | Auth safety rules are explicit |
| Downloads that fail, stall, or get throttled | Suitable | Common errors are mapped to fixes |
| Live streams | Suitable, with limits | Recording from the start is experimental and works on a few sites only |
| Environments without shell access or without yt-dlp installed | Suitable | Degraded / Blocked modes exist |
| Requests to bypass DRM, paywalls, or unauthorized access restrictions | Not suitable | Explicitly blocked by safety rules |

## 8. Conclusion

The real strength of `yt-dlp-downloader` is not that it writes longer yt-dlp commands. It is that it systematizes the parts of download assistance that are most likely to go wrong: classify the scenario first, check dependencies, resolve ambiguities, probe actual format and subtitle availability, and then constrain the final command and report with safe defaults, playlist guards, auth safety, and honest degradation.

From a design perspective, the skill expresses a clear principle: **the key to high-quality yt-dlp assistance is not knowing more flags, but knowing when probing is mandatory, when the assistant must stop and ask, when the request crosses a safety boundary, and when an unexecuted command or a skipped download must never be presented as a completed result.** That is why it is especially well suited to real downloads, batch downloads, and complex composite download requests.

## 9. Document Maintenance

This document should be updated when:

- the seven gates, Defaults, Safety Rules, Honest Degradation, Output Contract, or selective-loading rules in `skills/yt-dlp-downloader/SKILL.md` change,
- key rules in `skills/yt-dlp-downloader/references/scenario-templates.md`, `decision-rules.md`, `format-selection-guide.md`, `safety-and-recovery.md`, `anti-examples.md`, or `golden-examples.md` change,
- the command checks in `skills/yt-dlp-downloader/scripts/extract_commands.py`, `skills/yt-dlp-downloader/scripts/run_regression.sh`, or `skills/yt-dlp-downloader/scripts/tests/` change,
- the core supporting results in `evaluate/yt-dlp-downloader-skill-eval-report.md` or `evaluate/yt-dlp-downloader-skill-eval-report.zh-CN.md` change.

Review quarterly; review immediately if the probe rules, safe defaults, playlist guards, or execution contract of `yt-dlp-downloader` change substantially.

## 10. Further Reading

- `skills/yt-dlp-downloader/SKILL.md`
- `skills/yt-dlp-downloader/references/scenario-templates.md`
- `skills/yt-dlp-downloader/references/decision-rules.md`
- `skills/yt-dlp-downloader/references/format-selection-guide.md`
- `skills/yt-dlp-downloader/references/safety-and-recovery.md`
- `skills/yt-dlp-downloader/references/anti-examples.md`
- `skills/yt-dlp-downloader/references/golden-examples.md`
- `skills/yt-dlp-downloader/scripts/extract_commands.py`
- `skills/yt-dlp-downloader/scripts/run_regression.sh`
- `skills/yt-dlp-downloader/scripts/tests/test_template_behavior.py`
- `evaluate/yt-dlp-downloader-skill-eval-report.md`
- `evaluate/yt-dlp-downloader-skill-eval-report.zh-CN.md`
