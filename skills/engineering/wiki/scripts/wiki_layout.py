#!/usr/bin/env python3
"""Create or check a Markdown Home Repo Wiki. No Git or network writes."""

import argparse
from datetime import date
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit


STARTER = Path(__file__).resolve().parents[1] / "assets" / "starter"
CORE = ("AGENTS.md", "index.md", "repos.md", "references.md")
INDEX_MAX_ENTRIES = 50
LOG_MAX_AGE = 90  # days
LOG_MAX_ENTRIES = 50
LOG_ENTRY = re.compile(r"^ {0,3}##[ \t]+\[(\d{4}-\d{2}-\d{2})\](?:[ \t]|$)")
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
        name: (STARTER / name).read_text(encoding="utf-8").replace("{{TITLE}}", title)
        for name in names
    }
    for name, text in contents.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8") as out:
            out.write(text)
        print(f"Created: {name}")
    return 0


def unfenced_lines(text):
    fence = None
    for line in text.splitlines():
        match = FENCE.match(line)
        if match:
            mark = match.group(1)
            if fence is None:
                fence = mark
            elif mark[0] == fence[0] and len(mark) >= len(fence) and not line[match.end():].strip():
                fence = None
        elif fence is None:
            yield line


def inline_links(text):
    for line in unfenced_lines(text):
        for link in LINK.finditer(INLINE_CODE.sub("", line)):
            yield link.group(1) or link.group(2)


def log_retention_notice(text, today):
    expired = recent = 0
    for line in unfenced_lines(text):
        entry = LOG_ENTRY.match(line)
        if not entry:
            continue
        try:
            logged_on = date.fromisoformat(entry[1])
        except ValueError:
            continue
        if (today - logged_on).days > LOG_MAX_AGE:
            expired += 1
        else:
            recent += 1
    if expired or recent > LOG_MAX_ENTRIES:
        return (
            f"log.md: dated entries older than {LOG_MAX_AGE} days: {expired}; "
            f"{recent} remaining (recommended maximum: {LOG_MAX_ENTRIES}). Review for cleanup."
        )
    return None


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

    log = root / "log.md"
    if log.is_file():
        pages.add(log)

    page_paths = {page: page.resolve() for page in (core - missing) | pages}
    wiki_paths = set(page_paths.values())
    index_links = {}
    for page, resolved in sorted(page_paths.items()):
        if inside(resolved, root) is None:
            errors.append(f"Page outside target: {page.relative_to(root)}")
            continue
        targets = index_links.setdefault(resolved, set()) if page.name == "index.md" else None
        text = page.read_text(encoding="utf-8")
        if page == log:
            notice = log_retention_notice(text, date.today())
            if notice:
                notices.add(notice)
        for link in inline_links(text):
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
            elif targets is not None and dest in wiki_paths and dest != resolved:
                targets.add(dest)
        if targets is not None and len(targets) > INDEX_MAX_ENTRIES:
            notices.add(
                f"{page.relative_to(root)}: {len(targets)} page links "
                f"(recommended maximum: {INDEX_MAX_ENTRIES}). Review or split the index."
            )

    if root / "index.md" not in missing:
        pending = [page_paths[root / "index.md"]]
        reachable = set(pending)
        while pending:
            added = index_links.get(pending.pop(), set()) - reachable
            pending.extend(added & index_links.keys())
            reachable.update(added)
        for page, resolved in sorted(page_paths.items()):
            if resolved not in reachable:
                errors.append(f"Not reachable from index.md through index links: {page.relative_to(root)}")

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
    verify = sub.add_parser("check", help="check index coverage, links, and index and log size")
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
