#!/usr/bin/env python3
"""Merge parallel translation parts into <topic>/zh.json and apply English fixes.

Usage: /usr/bin/python3 tools/merge_zh.py <topic-dir>

Reads <topic>/zh-part-*.json ({"<cue>": "中文"}) and optional en-fix-part-*.json
({"<cue>": "corrected English cue"}), writes zh.json, rewrites the text of fixed
cues in source.clean.en.srt, and deletes the part files. Exits 1 (keeping the
parts) if any cue of transcript.txt lacks a translation.
"""
import glob, json, os, sys

topic = sys.argv[1]
zh, fix = {}, {}
parts = sorted(glob.glob(os.path.join(topic, "zh-part-*.json")))
fixes = sorted(glob.glob(os.path.join(topic, "en-fix-part-*.json")))
for f in parts: zh.update(json.load(open(f, encoding="utf-8")))
for f in fixes: fix.update(json.load(open(f, encoding="utf-8")))
n = len(open(os.path.join(topic, "transcript.txt"), encoding="utf-8").read().strip().splitlines())
missing = [i for i in range(n) if not str(zh.get(str(i), "")).strip()]
if missing:
    sys.exit(f"missing translations for cues {missing[:20]}")
json.dump(zh, open(os.path.join(topic, "zh.json"), "w", encoding="utf-8"), ensure_ascii=False)
srt = os.path.join(topic, "source.clean.en.srt")
blocks = open(srt, encoding="utf-8").read().strip().split("\n\n")
for k, v in fix.items():
    lines = blocks[int(k)].split("\n")
    blocks[int(k)] = "\n".join(lines[:2] + [v])
open(srt, "w", encoding="utf-8").write("\n\n".join(blocks) + "\n\n")
for f in parts + fixes: os.remove(f)
print(f"zh.json: {len(zh)} cues, {len(fix)} English fixes applied")
