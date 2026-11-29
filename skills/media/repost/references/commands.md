# Standalone media commands

Set `SKILL_DIR` to the installed repost folder, `topic` to the working topic directory, and `srt` to the original English captions (prefer `.en-orig.srt`). Run from the media workspace. Replace example input names with the actual source. These recipes use yt-dlp, FFmpeg/ffprobe and Python with Pillow. The bundled font defaults target macOS.

## 1. Search (yt-dlp, never a browser)

```sh
yt-dlp "ytsearch10:<keywords>" --flat-playlist \
  --print "%(id)s | %(duration_string)s | %(view_count)s | %(title)s"
```

Search several queries, dedup, rank by views, confirm dates + subtitle availability,
then present a Top-N table (播放/时长/频道/标题/链接) and let the user pick. Add
`--cookies-from-browser chrome` if you hit "Sign in to confirm you're not a bot";
pull metadata serially — concurrency trips bot detection.

## 2. Download

```sh
yt-dlp -f "bv*[ext=mp4]+ba[ext=m4a][format_note*=original]/bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]" \
  --write-subs --write-auto-subs --sub-langs "en-orig,en" --convert-subs srt \
  --write-thumbnail --convert-thumbnails jpg \
  -o "downloads/%(id)s.%(ext)s" "<URL>"
```

You need the `.en.srt` for step 3. Subs only: add `--skip-download`. See which subs
exist: `--list-subs`.

## 3. Edit — portrait, subtitles in the band, NEVER over the picture

**Default to `--layout portrait` for 视频号 — basically always, even for dense
dashboards / code / charts.** The video sits centered and the subtitles go in the
**top/bottom letterbox band (the empty margin), so they never cover the picture.** A
phone viewer sees the portrait video at full width anyway and can zoom for detail;
covering content with subtitles is the worse evil. Do NOT switch to landscape just
because content is dense.

`--layout landscape` is a rare exception (user asks, or it's useless unless it fills
16:9). **No subtitle background box/panel in ANY layout** — text sits on the video
with a heavy stroke (+ shadow); a box covers the picture. `verticalize.py` enforces
no-box everywhere.

Layouts: **portrait** (default) centers the video; title + subs sit on the dark band
(yellow heading + accent underline + a small gray `--kicker` English line). **bili**
= 16:9, video fills the frame, no burned title, bold yellow ZH over gray EN burned at
the bottom. **overlay** is auto-selected for 竖屏 sources (aspect ≥ 1.4): picture fills
the frame, small subs anchored low. Colors: ZH warm yellow `(255,231,150)` primary,
EN soft gray `(198,205,220)` secondary. Portrait bands default to `--bg auto` (samples
the video's bg; a light/whiteboard bg is auto-darkened). **Force `--bg 0x141414` for
mixed/warm-light screencasts** (light docs + dark terminal + webcam) — `auto` only
guards "too bright", not "warm but dim".

**Zoom is editorial, not an effect:** default is NO zoom. Only punch in for a specific
detail with `--zoom-at START-END[@LEVEL][:FX,FY]` (seconds; level default 1.25; FX,FY
0–1 focus) and ease back — never a constant breathing motion.

### The steps

1. **Clean the captions first.** YouTube auto-captions (EN and ZH) are rolling
   word-by-word — raw they can repeat text. Rebuild into whole sentences:

   ```sh
   DUR=$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 downloads/xxx.mp4)
   /usr/bin/python3 "$SKILL_DIR/scripts/clean_srt.py" \
     "$srt" "$topic/source.clean.en.srt" "$DUR"
   ```

   Read the clean transcript so the title and translation are right.

2. **Translate every clean EN cue to Chinese yourself** → `zh.json` =
   `{"<cue-index>": "中文", ...}` (0-based keys matching the cleaned srt, `ensure_ascii=false`,
   corner-bracket 「」 quotes). Do NOT use YouTube's machine zh — it drifts out of sync
   mid-video. For a long transcript, delegate the translation to a subagent and verify
   the cue count matches.

3. **Render:**

   ```sh
   /usr/bin/python3 "$SKILL_DIR/scripts/verticalize.py" \
     --video downloads/xxx.mp4 --en "$topic/source.clean.en.srt" --zh "$topic/zh.json" \
     --layout portrait --bg 0x141414 \
     --title "中文标题" --kicker "English title · Source" \
     --out "$topic/xxx-vertical.mp4"
   ```

   (Bilibili: `--layout bili`, no `--bg`.) Size: `bsk upload` caps at **512MB** per
   file; `verticalize.py` adapts bitrate toward ~500MB, but for a long video pass
   `--bitrate 1800k` (≈ 300MB for 20 min) to stay comfortable.

4. **Verify sync — check video-vs-subtitle, not just EN-vs-ZH** (both subs share a
   track, so matching each other proves nothing about the picture). Grab frames near
   the middle AND end, confirm the *on-screen content* matches the subtitle there, and
   that `ffprobe` output duration ≈ selected source duration (a mismatch = zoompan/fps stretched
   the video into slow-motion desync — `verticalize.py` hard-errors on this). Every
   check must pass before publishing.

## 4. Cover — always a designed cover, never a black frame

The vertical clip opens on a black intro, so the platform's auto-cover is a black
screen. **Never ship that.** Generate a 3:4 cover (a big yellow keyword + a Chinese
one-line subtitle + optional English tagline):

```sh
/usr/bin/python3 "$SKILL_DIR/scripts/make_cover.py" \
  --keyword "BM25" --subtitle "AI Agent 搜索的意外利器" \
  --kicker "AI ENGINEER · SEARCH" --english "The unreasonable effectiveness of BM25" \
  --out "$topic/cover.jpg"
```

Add `--landscape` for a 16:9 cover (Bilibili). The subtitle font auto-shrinks to fit
two lines, so keep it to one punchy idea — an over-long subtitle just shrinks tiny.
