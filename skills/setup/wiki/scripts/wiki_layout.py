#!/usr/bin/env python3
"""Create or check a Markdown Home Repo Wiki. No Git or network writes."""

import argparse
from datetime import date
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit


STARTER = Path(__file__).resolve().parents[1] / "assets" / "starter"
CORE = ("AGENTS.md", "index.md", "log.md", "repos.md", "references.md")
LINK = re.compile(r"\]\(\s*(?:<([^>\n]+)>|([^\s)]+))")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
INLINE_CODE = re.compile(r"(`+).*?\1")


def inside(path, root):
    try:
        return path.relative_to(root)
    except ValueError:
        return None


def initialize(root, title):
    if any(item.name != ".git" for item in root.iterdir()):
        raise ValueError("Target is not empty; use the migration workflow. Nothing was written.")
    title = title.strip()
    if not title or any(char in title for char in "\r\n"):
        raise ValueError("Provide a nonempty, single-line title.")
    names = (*CORE, ".gitignore")
    contents = {
        name: (STARTER / name).read_text(encoding="utf-8")
        .replace("{{TITLE}}", title)
        .replace("{{DATE}}", date.today().isoformat())
        for name in names
    }
    for name, text in contents.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8") as out:
            out.write(text)
        print(f"Created: {name}")
    return 0


def inline_links(text):
    fence = None
    for line in text.splitlines():
        match = FENCE.match(line)
        if match:
            mark = match.group(1)
            if fence is None:
                fence = mark
            elif mark[0] == fence[0] and len(mark) >= len(fence) and not line[match.end():].strip():
                fence = None
            continue
        if fence is not None:
            continue
        for link in LINK.finditer(INLINE_CODE.sub("", line)):
            yield link.group(1) or link.group(2)


def check(root):
    core = {root / name for name in CORE}
    content_dir = root / "docs"
    errors = []
    notices = set()
    pages = set()
    missing = {page for page in core if not page.is_file()}
    for page in sorted(missing):
        errors.append(f"Missing core file: {page.relative_to(root)}")
    if content_dir.is_dir() and inside(content_dir.resolve(), root) is not None:
        pages = {page for page in content_dir.rglob("*.md") if page.is_file()}

    index_links = set()
    for page in sorted((core - missing) | pages):
        if inside(page.resolve(), root) is None:
            errors.append(f"Page outside target: {page.relative_to(root)}")
            continue
        for link in inline_links(page.read_text(encoding="utf-8")):
            url = urlsplit(link)
            if url.scheme or url.netloc or not url.path:
                continue
            dest = (page.parent / unquote(url.path)).resolve()
            rel = inside(dest, root)
            if rel is None:
                errors.append(f"{page.relative_to(root)}: relative link leaves target ({link})")
            elif not dest.exists():
                if rel.parts[:1] == ("raw",):
                    notices.add("Some local raw archive targets are absent; verify with the archive owner.")
                else:
                    errors.append(f"{page.relative_to(root)}: missing local target ({link})")
            elif page == root / "index.md":
                index_links.add(dest)
    if root / "index.md" not in missing:
        for page in sorted(((core - missing) | pages) - {root / "index.md"}):
            if page.resolve() not in index_links:
                errors.append(f"Not listed in index.md: {page.relative_to(root)}")

    for notice in sorted(notices):
        print(f"Notice: {notice}")
    for error in errors:
        print(f"Error: {error}", file=sys.stderr)
    if errors:
        return 1
    print(f"Layout OK: {len(core | pages)} Markdown files; index and local links checked.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    init = sub.add_parser("init", help="create starter files in an empty existing directory")
    init.add_argument("root", type=Path)
    init.add_argument("--title", default="Knowledge Base")
    verify = sub.add_parser("check", help="check core files, index entries, and relative links")
    verify.add_argument("root", type=Path)
    args = parser.parse_args()
    try:
        root = args.root.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Target must be a directory.")
        if args.operation == "init":
            return initialize(root, args.title)
        return check(root)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
