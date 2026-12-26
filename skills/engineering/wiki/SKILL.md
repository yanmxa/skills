---
name: wiki
description: Set up, migrate, or maintain a Markdown knowledge base as an LLM Wiki and multi-repo Home Repo. Use for wiki layout, integrating new evidence, reviewing stale knowledge, or cleaning up a wiki change log. Not for routine lookups or live project status.
---

# Home Repo Wiki

Use a Home Repo to route work across repositories. Use an LLM Wiki to maintain sourced, linked conclusions without copying raw material or live status.

## Layout

| Path | Purpose |
| --- | --- |
| `AGENTS.md` | Local rules for cross-repo work, index-first loading, source authority, and maintenance. |
| `index.md` | Root entry point; use short descriptions to find relevant pages or category indexes. |
| `repos.md` | Verified repo roles, checkout paths, and clone sources. |
| `references.md` | Shareable sources, external references, and evidence limits. |
| `docs/topics/`, `docs/guides/` | Synthesis and reusable procedures. Create on demand. |
| `log.md` | Optional short-term record for readers who cannot use Git history. |
| `raw/`, `repos.local.md` | Optional local originals and restricted pointers; keep out of Git. Git ignore is not access control. |

Keep code and repo-specific rules in their own repos. Preserve existing skill loading conventions; if the host only reads `CLAUDE.md`, point it to `AGENTS.md` rather than duplicating rules.

## Workflow

1. **Scope.** Confirm the target, audience, and whether to plan or apply. For an existing wiki, read its `AGENTS.md` and root `index.md` first and open only the relevant pages and authorized sources. Do not open secrets or unauthorized originals. For plan-only requests, write nothing.
2. **Initialize an empty target.** Create the named directory if needed, then run the command below. A target containing only `.git` is allowed. Without Python 3, copy the [starter files](assets/starter/AGENTS.md), including `.gitignore`, and replace `{{TITLE}}`. Do not invent sources or repos, create empty content directories, initialize Git, clone siblings, commit, or push.
3. **Migrate an existing wiki.** Map affected pages to their destinations, backlinks, and sharing scope. Merge rules and content instead of overwriting them. Preserve evidence, contradictions, originals, and unrelated changes. Preserve log history unless cleanup is in scope. Keep restricted pointers out of shared files and reports. If private content is already tracked, pause that part and ask how to handle it.
4. **Finish.** Update affected links, index entries, references, and any maintenance rules changed by the work. Check the layout and diff, verify that local-only paths are ignored and untracked, then report changes and open decisions. Leave a compliant wiki unchanged.

```sh
python3 "<skill-dir>/scripts/wiki_layout.py" init "<target>" --title "<wiki title>"
python3 "<skill-dir>/scripts/wiki_layout.py" check "<target>"
```

Use the skill's installed path for `<skill-dir>`. `check` is a read-only maintenance tool, not a lookup step. It verifies local inline links and page discovery through the root index and linked `docs/…/index.md` pages. It reports large indexes and dated log entries due for review using the starter defaults; it does not certify permissions or verify source claims.

## Keep policies in the target wiki

Follow the target's `AGENTS.md`. Use the [starter `AGENTS.md`](assets/starter/AGENTS.md) for default policies on index-first lookup, index size, knowledge review and retirement, and optional log retention. When maintaining or migrating an existing wiki, merge missing policies into its `AGENTS.md` when in scope; respect existing local decisions.

Keep `references.md` as the entry point for sources; split by evidence domain only when needed and cite authoritative documents or versions from the claims they support.

Based on [Karpathy's LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) and [The Home Repo Pattern](https://www.aihero.dev/the-home-repo-pattern).
