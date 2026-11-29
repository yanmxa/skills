#!/usr/bin/env python3
"""Pre-publish checks for a topic dir -> validation/validation.json + frames.

Usage: /usr/bin/python3 tools/validate.py <topic-dir> [--source downloads/x.mp4]

Hard checks (exit 1 on failure):
  - every rendered *.mp4 in the dir lasts as long as the source (±0.5s);
    a mismatch means zoompan/fps stretched the picture out of sync
  - zh.json has a translation for every clean EN cue (keys = cue index)

Then it grabs source + output frames at two cues (~50% and ~90% through) and
prints them with the subtitle shown at that moment. Look at each output frame
and confirm the PICTURE matches what the subtitle says — EN-vs-ZH agreement
proves nothing, both come from the same track. Source defaults to
downloads/<source_id>.mp4 from metadata.json.
"""
import argparse
import glob
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
from verticalize import parse_srt  # noqa: E402


def duration(path):
    return float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", path], text=True))


def pick_cues(cues, total):
    """Index of the spoken cue nearest 50% and 90% of the runtime."""
    spoken = [i for i, (s, e, t) in enumerate(cues) if len(t) > 15]
    return [min(spoken, key=lambda i: abs((cues[i][0] + cues[i][1]) / 2 - total * f))
            for f in (0.5, 0.9)]


def frame(video, t, out):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", video,
                    "-frames:v", "1", "-vf", "scale=540:-2", out], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("topic")
    ap.add_argument("--source")
    a = ap.parse_args()
    meta = json.load(open(os.path.join(a.topic, "metadata.json")))
    source = a.source or os.path.join("downloads", meta["source_id"] + ".mp4")
    outputs = sorted(glob.glob(os.path.join(a.topic, "*.mp4")))
    if not outputs:
        sys.exit("no rendered *.mp4 in topic dir")

    errors = []
    src_dur = duration(source)
    durs = {os.path.basename(o): duration(o) for o in outputs}
    for name, d in durs.items():
        if abs(d - src_dur) > 0.5:
            errors.append(f"{name}: {d:.2f}s vs source {src_dur:.2f}s")

    cues = [c for c in parse_srt(os.path.join(a.topic, "source.clean.en.srt")) if c[2]]
    zh = json.load(open(os.path.join(a.topic, "zh.json"), encoding="utf-8"))
    missing = [i for i in range(len(cues)) if not str(zh.get(str(i), "")).strip()]
    if missing:
        errors.append(f"zh.json missing cues {missing[:10]}{'...' if len(missing) > 10 else ''}")

    vdir = os.path.join(a.topic, "validation")
    os.makedirs(vdir, exist_ok=True)
    frames = []
    for i in pick_cues(cues, src_dur):
        s, e, en = cues[i]
        t = (s + e) / 2
        item = {"time": round(t, 2), "cue": i, "en": en, "zh": zh.get(str(i)),
                "source_frame": os.path.join(vdir, f"source-{int(t)}.png")}
        frame(source, t, item["source_frame"])
        for o in outputs:
            p = os.path.join(vdir, f"{os.path.basename(o)[:-4]}-{int(t)}.png")
            frame(o, t, p)
            item.setdefault("output_frames", []).append(p)
        frames.append(item)

    report = {"source_duration": src_dur, "output_durations": durs,
              "cue_count": len(cues), "errors": errors, "frames": frames}
    json.dump(report, open(os.path.join(vdir, "validation.json"), "w"),
              ensure_ascii=False, indent=2)
    for f in frames:
        print(f"@{f['time']}s cue {f['cue']}: {f['en']}\n  {f['zh']}")
        for p in [f["source_frame"], *f["output_frames"]]:
            print("  ", p)
    if errors:
        sys.exit("FAIL:\n  " + "\n  ".join(errors))
    print("OK durations + zh coverage; now eyeball the frames above")


if __name__ == "__main__":
    main()
