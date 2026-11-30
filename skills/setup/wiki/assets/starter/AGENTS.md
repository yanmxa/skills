# {{TITLE}} Home Repo

Start cross-repo work here. Keep shared knowledge, skills, and repo pointers here; leave code, deployment settings, and repo-specific rules in their own repositories.

## Work across repos

- Start knowledge lookups at [index.md](index.md). Verify implementation in the owning repo, business rules in the relevant spec, and live status in the source system.
- Find checkouts in [repos.md](repos.md). Reuse an existing checkout after checking its remote; clone only when needed. Read the target repo's rules and README before editing, and change only repos in scope.
- Share only what the audience may access. Keep restricted pointers in an authorized space or the ignored `repos.local.md`. Leave originals at their source; approved local originals can go in ignored `raw/`. Do not edit or delete originals or store secrets in the wiki.

## Maintain the wiki

- **Query:** default to read-only. Cite sources and distinguish verified, historical, and unverified claims. Do not copy live status into the wiki.
- **Add or update:** capture reusable conclusions, preferably in an existing page. Record shareable evidence in [references.md](references.md), note scope and conflicts, and update affected pages. Create `docs/topics/` or `docs/guides/` only when needed.
- **Retire or delete:** label useful history and link to the current page. Merge duplicates first. Ask before deleting a page and repair its backlinks.
- **Check:** look for stale claims, conflicts, broken links, and unindexed pages. Flag uncertainty rather than guessing.

Update [index.md](index.md) when pages or their purpose change. Append meaningful changes and their rationale to [log.md](log.md); skip routine lookups.
