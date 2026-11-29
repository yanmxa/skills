#!/usr/bin/env python3
"""Cut a long translated topic into a series of short parts (one topic dir each).

Usage: /usr/bin/python3 tools/split_series.py <topic-dir>

Reads <topic>/series.json: [{"cues": [[0, 6], [10, 41]]}, ...] -- inclusive
ranges of clean-cue indices per part; a gap between ranges is footage dropped
from that part. A range runs from its first cue's start to the next cue's start
(the source end for the last cue). For part N it writes downloads/<id>-pN.mp4
and <topic>-N/ holding source.clean.en.srt, zh.json, transcript.txt and a
metadata.json whose source_id is "<id>?t=<start>" -- unique per part so
publish_channels' duplicate check and list lookup work, and the description's
https://youtu.be/<id>?t=<start> link lands on the part's spot in the original.
Validate a part with: tools/validate.py <topic>-N --source downloads/<id>-pN.mp4
"""
import json, os, subprocess, sys
from verticalize import parse_srt


def ts(t):
    ms = round(t * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def plan(cues, dur, ranges):
    """-> [(src_start, src_end)], [(cue_index, new_start, new_end)]"""
    spans, out, off = [], [], 0.0
    for a, b in ranges:
        s0 = cues[a][0]
        s1 = cues[b + 1][0] if b + 1 < len(cues) else dur
        spans.append((s0, s1))
        for i in range(a, b + 1):
            out.append((i, cues[i][0] - s0 + off, min(cues[i][1], s1) - s0 + off))
        off += s1 - s0
    return spans, out


def main():
    topic = sys.argv[1].rstrip("/")
    meta = json.load(open(os.path.join(topic, "metadata.json")))
    zh = json.load(open(os.path.join(topic, "zh.json"), encoding="utf-8"))
    sid = meta["source_id"]
    src = os.path.join("downloads", sid + ".mp4")
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                         "-of", "default=nw=1:nk=1", src]))
    cues = parse_srt(os.path.join(topic, "source.clean.en.srt"))
    parts = json.load(open(os.path.join(topic, "series.json")))
    for n, part in enumerate(parts, 1):
        spans, out = plan(cues, dur, part["cues"])
        d = f"{topic}-{n}"
        os.makedirs(d, exist_ok=True)
        start = int(spans[0][0])
        m = {k: v for k, v in meta.items() if k.startswith("source_")}
        m.update(source_id=f"{sid}?t={start}", source_url=f"https://youtu.be/{sid}?t={start}",
                 series_part=n, series_total=len(parts), series_spans=spans)
        old = os.path.join(d, "metadata.json")
        if os.path.exists(old):  # keep hand-written fields (short_title, description)
            m = {**json.load(open(old, encoding="utf-8")), **m}
        json.dump(m, open(old, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        with open(os.path.join(d, "source.clean.en.srt"), "w", encoding="utf-8") as f:
            for k, (i, s, e) in enumerate(out):
                f.write(f"{k + 1}\n{ts(s)} --> {ts(e)}\n{cues[i][2]}\n\n")
        json.dump({str(k): zh[str(i)] for k, (i, _, _) in enumerate(out)},
                  open(os.path.join(d, "zh.json"), "w", encoding="utf-8"), ensure_ascii=False)
        with open(os.path.join(d, "transcript.txt"), "w", encoding="utf-8") as f:
            for k, (i, s, _) in enumerate(out):
                f.write(f"{k} {ts(s)[:8]} {cues[i][2]}\n")
        clip = os.path.join("downloads", f"{sid}-p{n}.mp4")
        if not os.path.exists(clip):
            fc = "".join(f"[0:v]trim={a}:{b},setpts=PTS-STARTPTS[v{j}];[0:a]atrim={a}:{b},asetpts=PTS-STARTPTS[a{j}];"
                         for j, (a, b) in enumerate(spans))
            fc += "".join(f"[v{j}][a{j}]" for j in range(len(spans))) + f"concat=n={len(spans)}:v=1:a=1[v][a]"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-filter_complex", fc, "-map", "[v]",
                            "-map", "[a]", "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-c:a", "aac",
                            "-b:a", "192k", clip], check=True)
        print(f"{d}: {len(out)} cues, {sum(b - a for a, b in spans) / 60:.1f} min -> {clip}")


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        cues = [(0, 5, "a"), (5, 9, "b"), (10, 20, "c"), (20, 30, "d")]
        spans, out = plan(cues, 33, [[0, 0], [2, 3]])
        assert spans == [(0, 5), (10, 33)], spans
        assert out == [(0, 0, 5), (2, 5, 15), (3, 15, 25)], out
        print("self-test ok")
    else:
        main()
