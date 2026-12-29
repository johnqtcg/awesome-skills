# Decision Rules

Use this file when choosing the final command. State the choice and why.

## 1) `best` vs Explicit Format

Use the default selector when the user only wants "best quality" or "best MP4":

- `-f "bv*+ba/b" --merge-output-format mp4`

Probe with `-F` first when:

- the user wants a specific resolution, codec, HDR profile, or format ID
- the site frequently changes available formats
- the user reports `Requested format is not available`

## 2) Format ID vs Bounded Selector vs Format Sorting

**Use a format ID** when:
- the user already chose an exact row from `yt-dlp -F`
- the site exposes unusual mappings where a bounded selector is unreliable

**Use a bounded selector** (`-f "bv*[height<=1080]"`) when:
- the user wants "up to 1080p" or similar hard constraints
- portability matters more than a single exact stream ID

**Use format sorting** (`-S "res:1080,vcodec:h264"`) when:
- the user expresses a preference rather than a hard constraint
- multiple quality/codec preferences need to be balanced
- ordering what is left after an `-f` filter has set the hard limit

`-S "res:1080"` is not a limit: with nothing at or below 1080p it downloads a larger format.

See `references/format-selection-guide.md` for detailed `-S` usage.

## 3) Probe First

Probe first when:

- URL authenticity is uncertain
- playlist scope is unclear
- auth may be required
- subtitle availability matters
- specific format/resolution requested

Skip the probe only for simple, public, single-video downloads where the user already accepted default best quality.

## 4) Playlist Behavior

Use `--no-playlist` by default for a single watch URL unless the user explicitly wants the whole playlist.

Use `--yes-playlist` when:

- the user says playlist, channel batch, or course series
- the URL is clearly a playlist and the user wants all entries

Use `--flat-playlist` first when the playlist may be very large or the user wants to inspect titles before downloading.

## 5) Subtitles

Use `--list-subs` before finalizing subtitle flags when availability is unknown.

**Embed subtitles** (`--embed-subs`) when:
- the user wants a single self-contained media file
- the container supports it (mp4, mkv)

`--embed-subs` downloads the subtitles itself and leaves no separate file.

**Keep subtitles separate** (`--write-subs` without `--embed-subs`) when:
- editing or external subtitle workflows are likely
- the container or player compatibility is uncertain

Use both flags when the user wants the subtitles in the video and as files.

**Auto-generated subtitles**: Use `--write-auto-subs` when the user wants YouTube's auto-generated captions. Note these are lower quality than human-created subtitles. Without this flag, `--embed-subs` ignores them. With it, yt-dlp takes only automatic captions, even where human-made subtitles exist; add `--write-subs` as well to prefer the human-made ones and use automatic captions only for the languages that lack them.

## 6) Audio Extraction

Use `-x --audio-format mp3 --audio-quality 0` when the user clearly wants an audio deliverable.

**Preset alias alternative**: `--preset-alias mp3` expands to `-f 'ba[acodec^=mp3]/ba/b' -x --audio-format mp3` and
nothing else — add `--audio-quality 0 --embed-thumbnail --embed-metadata` yourself if
you want them.

Do not extract audio when the user only wants to preserve the original media and may later need video.

## 7) Cookies

Use `--cookies-from-browser <browser>` when:
- the user is on the same machine with an authenticated browser session
- the site requires login or age verification
- supported browsers: brave, chrome, chromium, edge, firefox, opera, safari, vivaldi, whale

Use `--cookies /path/to/cookies.txt` when:
- the user already has a cookie file
- browser extraction is unavailable

Do not recommend cookies unless auth is plausibly required.

## 8) Output Template

Use a flat template for one-off downloads:

- `%(title).180B [%(id)s].%(ext)s`

Use a nested template for playlists:

- `%(playlist_title).120B/%(playlist_index)05d - %(title).180B [%(id)s].%(ext)s`

Truncate with `B` (bytes), not `s` (characters): Linux file names are usually limited to
255 bytes, and one Chinese character takes three. 180 leaves room for the ID, the version
suffix, and temporary endings such as `.f616.mp4.part`.

Add `--restrict-filenames` when the target filesystem is strict or cross-platform portability matters.

## 9) SponsorBlock

Use `--sponsorblock-remove` when the user wants segments physically removed from the file.

Use `--sponsorblock-mark` when the user wants non-destructive chapter markers instead.

**Category selection by user intent:**

- "skip sponsors" / "remove sponsors" → `sponsor,selfpromo,interaction` (conservative — keeps intros, outros, filler)
- "skip ALL sponsor segments" / "remove everything" / "no ads at all" → `all` (aggressive — also removes intro, outro, filler, preview, hook, music_offtopic)

Default to the conservative set unless the user's phrasing clearly implies removing all categories.

## 10) Live Streams

Use `--live-from-start` for ongoing live streams when the user wants the complete recording from the beginning. This is experimental and works on a few sites only; `scenario-templates.md § 7` lists them.

Default behavior (without `--live-from-start`) records from the current position. The two need different file names; see the same section.

Use `--wait-for-video 30` for scheduled premieres/streams that haven't started yet.

## 11) Browser Impersonation

Use `--impersonate chrome` when a site blocks yt-dlp's default User-Agent or uses TLS fingerprinting. Requires `curl_cffi` package.

Do not use impersonation by default — only when downloads fail with 403 or the site is known to require it.

## 12) Archive File and Repeat Downloads

`--download-archive` records **only the video ID**. It does not know the quality, the
codec, whether it was audio, or whether the file still exists. `--no-overwrites`
compares **only the file name**. Both skip silently with exit code 0.

| Request | Archive | File name |
|---|---|---|
| Single video | No | Plain for default quality; otherwise add what differs (`720p`, `h264`, `audio`) |
| Playlist or list of URLs | Yes: skips finished items on a re-run | Nested playlist template |
| Same playlist, another quality or audio only | Yes, but a **separate file** such as `.yt-dlp-archive-720p.txt` | Add the same suffix |
| "Download it again, replace the old one" | No | Same name as before, with `--force-overwrites` instead of `--no-overwrites` |

If an earlier run or the user's own yt-dlp config already uses an archive and a single
video is skipped because of it, add `--no-download-archive`. Do not edit or delete the
archive file.
