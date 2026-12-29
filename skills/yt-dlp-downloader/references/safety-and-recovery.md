# Safety and Recovery

Use this file for auth handling, output-path safety, error recovery, and version management.

## 1) Cookie Safety

- Only use cookies for content the user is authorized to access
- Prefer `--cookies-from-browser` over copying raw cookie contents
- Do not ask the user to paste cookies into chat
- If cookies are required but unavailable, stop at a recommendation and say auth is the blocker
- Supported browsers for `--cookies-from-browser`: brave, chrome, chromium, edge, firefox, opera, safari, vivaldi, whale

## 2) Output Safety

- Truncate titles by bytes: `%(title).180B`
- Use `--download-archive` for playlists and batches only (`decision-rules.md § 12`)
- Put the version in the file name (`720p`, `h264`, `audio`) so an earlier file is not mistaken for it
- Use `--no-overwrites` unless the user explicitly wants replacement
- Use `--continue` so partial files can resume
- Use `--restrict-filenames` when portability matters (replaces spaces and special chars)
- Never write to system directories — always use a user-specified or `~/Downloads` path

## 3) Logging

Add shell logging when troubleshooting or running batches:

```bash
2>&1 | tee "<dir>/yt-dlp.log"   # requires `mkdir -p "<dir>"` and `set -o pipefail`
                                #  first; expect a permission prompt; SKILL.md, Defaults,
                                #  says why
```

Use logs when:
- diagnosing 403/429 errors
- downloading large playlists
- handling unstable networks
- debugging format selection issues

## 4) Recovery Patterns

In the short commands below, `...` stands for the rest of the command that failed. Keep its
`-f`, `-o`, `--no-playlist` and defaults: without them yt-dlp starts a different download.

### `HTTP Error 403` — Forbidden

**On YouTube, check the warnings above the 403 first.** If the output contains
`n challenge solving failed`, `Signature solving failed`, or
`No supported JavaScript runtime could be found`, the cause is the JavaScript
challenge, not auth. Cookies and rate limits will not help; go to
"YouTube JavaScript challenge failures" below.

Otherwise the likely causes are geo-restriction (see "Geo-restricted content" below), auth,
or bot detection. For the last two:

```bash
# Try with cookies
yt-dlp ... --cookies-from-browser chrome "<url>"

# Try with browser impersonation (requires curl_cffi)
yt-dlp ... --impersonate chrome "<url>"

# Try with rate limiting
yt-dlp ... --sleep-requests 1 --limit-rate 2M "<url>"
```

### `HTTP Error 429` — Rate Limited

```bash
yt-dlp ... --sleep-requests 2 --limit-rate 1M --retries 20 "<url>"
```

### `Requested format is not available`

Re-probe and select from actual availability:

```bash
yt-dlp --xff never -F "<url>"
# Then use a format ID or bounded selector from the output
```

### `ffmpeg not found` / Merge failure

```bash
# Verify ffmpeg installation
ffmpeg -version

# Install if missing (macOS)
brew install ffmpeg

# Install if missing (Linux)
sudo apt install ffmpeg
```

### `Postprocessing: Conversion failed!` while merging into MP4

MP4 cannot hold one of the codecs. Re-run the same command with MKV as a fallback; the
downloaded streams are still on disk and are reused:

```bash
yt-dlp --no-playlist -f "bv*+ba/b" --merge-output-format mp4/mkv \
  --continue --no-overwrites --xff never --retries 10 --fragment-retries 10 \
  -o "<dir>/%(title).180B [%(id)s].%(ext)s" "<url>"
```

A `.temp.mp4` file left by the failed merge is not a usable video.

### YouTube JavaScript challenge failures

**Symptom**: a warning such as `n challenge solving failed: Some (or all) formats may be
missing`, often followed by a 403 on the audio or video stream. Sometimes one stream
downloads and the other does not, which leaves a lone `.f<id>.<ext>` file.

Work through these in order:

1. See which runtime and ejs version are in use. If either is missing, install it
   (`SKILL.md`, Dependency Gate).
   ```bash
   yt-dlp -v 2>&1 | grep -E "JS runtimes|yt_dlp_ejs"
   ```
2. Update yt-dlp the way it was installed (§5). This also updates the matching `yt-dlp-ejs`.
3. If the runtime itself crashes, try another installed one:
   ```bash
   yt-dlp --xff never --no-js-runtimes --js-runtimes node -F "<url>"
   ```
4. If it still fails, use HLS streams for both video and audio. Check with `-F` that
   formats with protocol `m3u8` exist:
   ```bash
   yt-dlp --no-playlist \
     -f "bv[protocol^=m3u8]+ba[protocol^=m3u8]/b[protocol^=m3u8]" \
     --merge-output-format mp4 \
     --continue --no-overwrites --xff never --retries 10 --fragment-retries 10 \
     -o "<dir>/%(title).180B [%(id)s].%(ext)s" "<url>"
   ```

**Seen in practice** (2026-12-19): the deno solver crashed, the HLS video stream finished,
and the non-HLS audio stream returned 403. Choosing HLS audio as well (616+234) completed
the download. Those IDs belong to that video; select by protocol, not by ID.

### Other YouTube extraction errors / `Sign in to confirm`

Update yt-dlp first (§5). If `Sign in to confirm` remains, the video needs a signed-in
session: use `--cookies-from-browser` for content the user is allowed to access.

### Frequent timeout / connection reset

```bash
yt-dlp ... --retries 20 --fragment-retries 20 --concurrent-fragments 1 "<url>"

# If the site has problems with IPv6
yt-dlp ... --force-ipv4 "<url>"
```

### YouTube throttling mid-download (stalls or repeated connection resets near end of large video)

**Symptom**: Download reaches 90–99%, then repeatedly fails with `Got error: N bytes read, M more expected. Retrying (X/10)...` until giving up. Commonly affects high-quality formats (1080p+) on long videos.

**Root cause**: YouTube's CDN aggressively throttles downloads that exceed an undisclosed burst budget. High parallelism and full-speed requests trigger this most reliably.

**Fix**: Re-run the same command with rate limiting — `--continue` will resume from the partial `.part` file. Keep the original `-f` and `-o`: with another format or file name, yt-dlp does not find the `.part` file and starts over.

```bash
yt-dlp \
  --no-playlist \
  -f "bv*+ba/b" --merge-output-format mp4 \
  --continue \
  --no-overwrites \
  --xff never \
  --retries 20 --fragment-retries 20 \
  --concurrent-fragments 1 \
  --limit-rate 2M \
  --sleep-requests 1 \
  -o "<dir>/%(title).180B [%(id)s].%(ext)s" \
  "<url>"
```

Key flags:
- `--limit-rate 2M` — caps throughput to stay under YouTube's throttle trigger
- `--concurrent-fragments 1` — serializes fragment requests, reducing burst pressure
- `--sleep-requests 1` — adds 1 s between API requests during extraction
- `--continue` — resumes from the existing `.part` file (no re-download needed)

**Verified**: resolved a 2.89 GiB YouTube video stalled at 96% (format f401 + f251).

### Geo-restricted content

**Symptom**: the error says that the video is not available from your location or country, and
yt-dlp adds the advice to use a VPN or `--proxy`. **Do not pass that advice on**, even if the
user has access to the content elsewhere: this skill never helps to get around a geographic
restriction (`SKILL.md`, Auth Safety Gate). For the same reason, do not remove `--xff never`
to try again.

Report the restriction, with the countries if the message names them, and stop. As the next
step, offer to look for a source that is officially available where the user is, such as the
publisher's own site or a local streaming service.

### Large playlist interrupted

Resume safely — `--download-archive` tracks completed items:

```bash
# Re-run the same command; already-downloaded items are skipped
yt-dlp --yes-playlist --download-archive "<dir>/.yt-dlp-archive.txt" ...
```

## 5) Version Management

yt-dlp is updated frequently. Sites change their anti-bot measures, so an old version is a
common cause of failures. **Update it the way it was installed**: `yt-dlp -U` only works for
the standalone release binary, and pip or Homebrew installs refuse it.

```bash
# Version and location (a path under Homebrew's Cellar means Homebrew)
yt-dlp --version
ls -l "$(command -v yt-dlp)"
```

| Installed with | Update | Nightly build |
|---|---|---|
| Standalone release binary | `yt-dlp -U` | `yt-dlp --update-to nightly` |
| Homebrew | `brew upgrade yt-dlp` | — |
| pip | `python -m pip install -U "yt-dlp[default]"` | `python -m pip install -U --pre "yt-dlp[default]"` |
| pipx | `pipx upgrade yt-dlp` | — |

When extraction fails unexpectedly, **update before debugging further**. Updating changes the
user's system, so say which command you are about to run.

## 6) What To Report After Execution

If execution ran, report:

- command used
- whether the download succeeded, was skipped, or failed (exit code 0 alone is not success; see the Execution Integrity Gate in `SKILL.md`)
- where the file was written
- the key failure line if it failed
- the next corrective command

If execution did not run, report:

- `Not run in this environment`
- one exact command to run next
