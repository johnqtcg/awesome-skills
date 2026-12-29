# yt-dlp Anti-Examples (Extended)

Read this file when reviewing or generating yt-dlp commands. Each example shows a common mistake and the correct alternative.

For the four most critical mistakes — 1 (guessing formats), 3 (missing `--no-playlist`), 5 (claiming success without execution), and 9 (restarting from scratch after throttling) — see SKILL.md directly.

## 2. Using `--cookies` to bypass content the user is not authorized to access

Cookies are for authenticated access, not circumvention. Never describe cookies as a way to bypass paywalls, DRM, or geographic restrictions on copyrighted content.

## 4. Hardcoding format IDs across different videos

Format IDs are video-specific, not universal constants. A format ID that works for one video may not exist for another.

```
BAD:  yt-dlp -f 137+140 "<url1>" && yt-dlp -f 137+140 "<url2>"
GOOD: yt-dlp --xff never -F "<url>"  →  pick the correct ID per video
```

## 6. Skipping `ffmpeg` dependency check before merge/extract operations

Merging two streams (`-f "bv*+ba/b"`) and `-x` need ffmpeg; without it you get separate streams or an unconverted file. Always verify `ffmpeg -version` before commands that require it.

## 7. Recommending `--write-subs` without checking subtitle availability

Probe with `--list-subs` first to avoid empty output.

```
BAD:  yt-dlp --write-subs --sub-langs ja "<url>"  (hoping Japanese subs exist)
GOOD: yt-dlp --xff never --list-subs "<url>"  →  confirm "ja" exists  →  then add --write-subs
```

## 8. Using `--download-archive` in the wrong place

Playlists and batches need it: without it, a re-run has to check every item again and
downloads anything that was moved or renamed. Single videos must not use it: the archive
stores only the video ID, so a later request for another version is skipped with exit code 0.

```
BAD:  yt-dlp --no-playlist --download-archive a.txt "<url>"
      yt-dlp --no-playlist --download-archive a.txt -x --audio-format mp3 "<url>"   → skipped, no MP3
GOOD: yt-dlp --xff never --no-playlist -x --audio-format mp3 -o "%(title).180B [%(id)s] audio.%(ext)s" "<url>"
```
