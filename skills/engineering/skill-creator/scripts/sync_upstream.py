#!/usr/bin/env python3
"""Compare and sync this skill against upstream anthropics/skills/skills/skill-creator.

Usage:
    python3 scripts/sync_upstream.py diff [--upstream-dir PATH] [--show-patch]
    python3 scripts/sync_upstream.py sync [--upstream-dir PATH] [--bump-ref]
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
MANIFEST_PATH = SKILL_DIR / "assets" / "upstream.json"


def load_manifest(path: Path = MANIFEST_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_git(repo_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
    )


def clone_upstream(repo_url: str, target_dir: Path) -> None:
    res = subprocess.run(
        ["git", "clone", "--depth", "50", repo_url, str(target_dir)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed to clone {repo_url}: {res.stderr.strip()}")


def get_upstream_changes(
    repo_dir: Path, base_commit: str, subdir: str
) -> tuple[str, list[str], set[str]]:
    head_res = run_git(repo_dir, "rev-parse", "HEAD")
    head_sha = head_res.stdout.strip() if head_res.returncode == 0 else "unknown"

    if not base_commit or head_sha == base_commit:
        return head_sha, [], set()

    check = run_git(repo_dir, "cat-file", "-e", f"{base_commit}^{{commit}}")
    if check.returncode != 0:
        run_git(repo_dir, "fetch", "--unshallow")

    log_res = run_git(
        repo_dir, "log", "--oneline", f"{base_commit}..HEAD", "--", subdir
    )
    commits = [line for line in log_res.stdout.splitlines() if line.strip()]

    diff_res = run_git(
        repo_dir, "diff", "--name-only", f"{base_commit}..HEAD", "--", subdir
    )
    prefix = subdir.rstrip("/") + "/"
    changed_rel: set[str] = set()
    for line in diff_res.stdout.splitlines():
        line = line.strip()
        if line.startswith(prefix):
            changed_rel.add(line[len(prefix):])

    return head_sha, commits, changed_rel


def compare_trees(
    skill_dir: Path,
    upstream_skill_dir: Path,
    manifest: dict,
    upstream_changed: set[str] | None = None,
) -> dict:
    changed_set = upstream_changed or set()
    mapped_upstream: set[str] = set()
    verbatim_updates: list[dict] = []
    verbatim_in_sync: list[str] = []
    patched_merge_needed: list[dict] = []
    patched_upstream_clean: list[dict] = []
    missing_upstream: list[str] = []

    for entry in manifest["files"]:
        mode = entry["mode"]
        local_rel = entry["local"]
        upstream_rel = entry.get("upstream")
        if mode == "local" or not upstream_rel:
            continue

        mapped_upstream.add(upstream_rel)
        local_path = skill_dir / local_rel
        upstream_path = upstream_skill_dir / upstream_rel

        if not upstream_path.exists():
            missing_upstream.append(upstream_rel)
            continue

        same = local_path.exists() and sha256_file(local_path) == sha256_file(upstream_path)
        if mode == "verbatim":
            if same:
                verbatim_in_sync.append(local_rel)
            else:
                verbatim_updates.append(entry)
        elif mode == "patched":
            if upstream_rel in changed_set:
                patched_merge_needed.append(entry)
            else:
                patched_upstream_clean.append({**entry, "same_as_upstream": same})

    actual_upstream_files = {
        str(p.relative_to(upstream_skill_dir))
        for p in upstream_skill_dir.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    untracked_upstream = sorted(actual_upstream_files - mapped_upstream)

    return {
        "verbatim_in_sync": verbatim_in_sync,
        "verbatim_updates": verbatim_updates,
        "patched_merge_needed": patched_merge_needed,
        "patched_upstream_clean": patched_upstream_clean,
        "missing_upstream": missing_upstream,
        "untracked_upstream": untracked_upstream,
    }


def unified_diff_text(local_path: Path, upstream_path: Path, label_local: str, label_upstream: str) -> str:
    local_lines = local_path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True) if local_path.exists() else []
    upstream_lines = upstream_path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True) if upstream_path.exists() else []
    return "".join(
        difflib.unified_diff(
            local_lines,
            upstream_lines,
            fromfile=f"local/{label_local}",
            tofile=f"upstream/{label_upstream}",
        )
    )


def resolve_upstream_repo(manifest: dict, upstream_dir: Path | None) -> tuple[Path, Path | None]:
    if upstream_dir:
        return upstream_dir.resolve(), None
    tmp = Path(tempfile.mkdtemp(prefix="skill-creator-upstream-"))
    clone_upstream(manifest["repo"], tmp)
    return tmp, tmp


def cmd_diff(args: argparse.Namespace) -> int:
    manifest = load_manifest()
    repo_dir, tmp_dir = resolve_upstream_repo(manifest, args.upstream_dir)
    try:
        upstream_skill_dir = repo_dir / manifest["subdir"]
        if not upstream_skill_dir.is_dir():
            print(f"Error: {upstream_skill_dir} not found", file=sys.stderr)
            return 1

        base_commit = manifest.get("commit", "")
        head_sha, commits, changed_rel = get_upstream_changes(
            repo_dir, base_commit, manifest["subdir"]
        )
        report = compare_trees(SKILL_DIR, upstream_skill_dir, manifest, changed_rel)

        print(f"Upstream repo:   {manifest['repo']} ({manifest['subdir']})")
        print(f"Baseline commit: {base_commit[:12]}")
        print(f"Upstream HEAD:   {head_sha[:12]}")

        print("\n[1] Upstream commits touching skill-creator since baseline:")
        if commits:
            for c in commits:
                print(f"  - {c}")
        else:
            print("  (up to date — no upstream commits since baseline)")

        print("\n[2] Local vs Upstream file status:")
        print(f"  verbatim in sync:      {len(report['verbatim_in_sync'])}")
        print(f"  verbatim to sync:      {len(report['verbatim_updates'])}")
        for e in report["verbatim_updates"]:
            print(f"    [SYNC]  {e['local']} <- {e['upstream']}")

        print(f"  patched merge needed:  {len(report['patched_merge_needed'])}")
        for e in report["patched_merge_needed"]:
            print(f"    [MERGE] {e['local']} <- {e['upstream']} ({e.get('note', '')})")

        print(f"  patched upstream clean:{len(report['patched_upstream_clean'])}")
        for e in report["patched_upstream_clean"]:
            print(f"    [LOCAL PATCH] {e['local']} ({e.get('note', '')})")

        if report["untracked_upstream"]:
            print("  new upstream files:")
            for rel in report["untracked_upstream"]:
                print(f"    [NEW]   {rel}")

        if report["missing_upstream"]:
            print("  removed upstream files:")
            for rel in report["missing_upstream"]:
                print(f"    [GONE]  {rel}")

        if args.show_patch:
            targets = report["verbatim_updates"] + report["patched_merge_needed"]
            if args.include_local_patches:
                targets += report["patched_upstream_clean"]
            for e in targets:
                diff = unified_diff_text(
                    SKILL_DIR / e["local"],
                    upstream_skill_dir / e["upstream"],
                    e["local"],
                    e["upstream"],
                )
                if diff:
                    print(f"\n--- Diff: {e['local']} vs upstream/{e['upstream']} ---")
                    print(diff)
        return 0
    finally:
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def cmd_sync(args: argparse.Namespace) -> int:
    manifest = load_manifest()
    repo_dir, tmp_dir = resolve_upstream_repo(manifest, args.upstream_dir)
    try:
        upstream_skill_dir = repo_dir / manifest["subdir"]
        if not upstream_skill_dir.is_dir():
            print(f"Error: {upstream_skill_dir} not found", file=sys.stderr)
            return 1

        head_sha, _, changed_rel = get_upstream_changes(
            repo_dir, manifest.get("commit", ""), manifest["subdir"]
        )
        report = compare_trees(SKILL_DIR, upstream_skill_dir, manifest, changed_rel)

        synced = 0
        for e in report["verbatim_updates"]:
            src = upstream_skill_dir / e["upstream"]
            dst = SKILL_DIR / e["local"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            print(f"Synced verbatim: {e['local']} <- {e['upstream']}")
            synced += 1

        if synced == 0:
            print("All verbatim files are already in sync.")

        if report["patched_merge_needed"]:
            print("\nPatched files with upstream changes (review & merge manually):")
            for e in report["patched_merge_needed"]:
                print(f"  - {e['local']} <- {e['upstream']}")

        if args.bump_ref and head_sha != "unknown":
            manifest["commit"] = head_sha
            manifest["synced_at"] = date.today().isoformat()
            MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            print(f"\nUpdated baseline commit in assets/upstream.json -> {head_sha[:12]}")

        return 0
    finally:
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare and sync skill-creator against upstream anthropics/skills"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_diff = sub.add_parser("diff", help="Show upstream delta and local divergence")
    p_diff.add_argument("--upstream-dir", type=Path, default=None, help="Existing local clone of anthropics/skills")
    p_diff.add_argument("--show-patch", action="store_true", help="Print unified diffs for changed files")
    p_diff.add_argument("--include-local-patches", action="store_true", help="With --show-patch, also print local diffs of patched files")
    p_diff.set_defaults(func=cmd_diff)

    p_sync = sub.add_parser("sync", help="Sync verbatim files from upstream without touching patched/local files")
    p_sync.add_argument("--upstream-dir", type=Path, default=None, help="Existing local clone of anthropics/skills")
    p_sync.add_argument("--bump-ref", action="store_true", help="Update baseline commit SHA in assets/upstream.json")
    p_sync.set_defaults(func=cmd_sync)

    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
