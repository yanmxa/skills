# Repository Coding Contract

Follow [craft](skills/engineering/craft/SKILL.md) for all changes in this repository.

## Layout & Categories

- Published skills live at `skills/<category>/<skill-name>/` under five categories: `engineering`, `media`, `setup`, `mgmt`, `games`.
- Any category addition or rename must stay synchronized across `.claude-plugin/plugin.json`, `.gitignore`, and `README.md`.
- Each skill must remain self-contained for standalone installs (`npx skills add yanmxa/skills --skill <name>`). Do not introduce cross-skill file dependencies unless explicitly documented as a paired install (e.g., `simplify` + `review`).

## Skill Directory Contract

Every skill uses a standard, flat structure — create subdirectories only when needed:

| Path | Responsibility |
| --- | --- |
| `SKILL.md` | Entry instructions (<500 lines). Frontmatter `name` must match the directory name (lowercase kebab-case, no category prefix stuttering such as `setup-foo` under `setup/`). |
| `scripts/` | Executable scripts and sourced libraries only (`.sh`, `.py`, `.mjs`). Name by action/role (`setup.sh`, `render.sh`, `jira-lib.sh`); avoid arbitrary numeric prefixes and redundant skill-name prefixes. |
| `assets/` | Static configs, templates, starter files, and data files (`*.template`, `field-mapping.json`, `starter/`). Never place static configs or templates in `scripts/`. |
| `references/` | One-level-deep Markdown guides loaded on demand. Use distinct, intent-revealing filenames (no near-synonym pairs). |
| `evals/` | Optional evaluation fixtures (`evals.json`). |

## Conventions

- Resolve bundled resources relative to `SKILL_DIR` (the parent directory of `SKILL.md`), never the caller's working directory.
- Keep shell scripts `set -euo pipefail`, pass `bash -n`, and avoid editing comments or noisy narration comments.
- Keep `README.md` skill lists sorted alphabetically with clickable Markdown links for every skill.
- Never commit `.env`, credentials, or unrelated local workspaces.

## Verification

Before finishing changes to skills or scripts:

1. Run `bash -n` on modified shell scripts and `python3 -m py_compile` (plus `unittest` where present) on Python files.
2. Verify all relative links in modified `SKILL.md` and `README.md` resolve to existing paths.
3. Grep for any renamed skill, script, asset, or reference to confirm zero stale references remain.
