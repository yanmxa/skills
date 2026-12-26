# {{TITLE}} Home Repo

Start cross-repo work here. Keep shared knowledge, skills, and repo pointers here; leave code, deployment settings, and repo-specific rules in their own repositories.

## Find and load knowledge

- For a Wiki lookup, read the root [index.md](index.md) first. Use titles and descriptions to choose the relevant category index or page. Follow only links needed for the task; don't preload all pages, references, raw sources, or history. Open cited sources when you need to verify a claim.
- Keep every knowledge page reachable from the root through index links. Use one short line per entry: a descriptive linked title and what it covers or when to read it. Keep answers and evidence in the page, not the index.

## Work across repos

- Verify implementation in the owning repo, business rules in the relevant spec, and live status in the source system.
- Find checkouts in [repos.md](repos.md). Reuse an existing checkout after checking its remote; clone only when needed. Read the target repo's rules and README before editing, and change only repos in scope.
- Share only what the audience may access. Keep restricted pointers in an authorized space or the ignored `repos.local.md`. Leave originals at their source; approved local originals can go in ignored `raw/`. Do not edit or delete originals or store secrets in the wiki.

## Maintain the wiki

- **Query:** default to read-only. Cite sources and distinguish verified, historical, and unverified claims. Do not copy live status into the wiki.
- **Update:** when sources change, claims conflict, or a review is due, verify against the authoritative source and update the canonical page instead of adding a second answer. Cite shareable evidence in [references.md](references.md); for time-sensitive claims, note the source version or last verification and when to check again. Mark claims you cannot verify as needing review.
- **Retire:** merge duplicates and remove confirmed obsolete claims from current guidance; age alone is not proof. Keep historical context only if it explains a decision or still applies to an older version. Label it and link to its replacement. Ask before deleting whole knowledge pages and repair backlinks, indexes, and references.
- **Keep indexes small:** when editing or reviewing, fix broken or misleading entries, merge duplicates, and remove entries that no longer lead to useful knowledge. More than 50 page links in one index is a prompt to review, not a hard limit. If it is still hard to scan after cleanup, split by topic into `docs/…/index.md` pages, link those from the parent index, and move the detailed entries out of the parent. Do not scaffold categories in advance.
- **Change history:** prefer Git history. If readers need a short `log.md`, link it from the index and record only significant changes and their reasons under `## [YYYY-MM-DD] lint | Title` (or `ingest` for new evidence). Keep the newest 50 entries that are no more than 90 days old, unless local retention rules say otherwise. Before pruning, preserve durable rationale on the relevant page and check backlinks; confirm before removing unrecoverable history. Remove an unused log and its links rather than keeping it empty. Do not create archives by default.
