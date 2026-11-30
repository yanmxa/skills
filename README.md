# skills

Reusable [Agent Skills](https://agentskills.io/) for development, media, environment setup, management, and games.

## Install

```bash
npx skills@latest add yanmxa/skills
npx skills@latest add yanmxa/skills --skill review --agent codex
```

The first command opens a picker; the second installs one skill. Use `--list` to browse, `-g` for user-level installation, or `.` instead of `yanmxa/skills` from a local checkout.

<details>
<summary>Native install options</summary>

**[San](https://github.com/genai-io/san)**

In San, run these slash commands to install this repository's skill bundle:

```text
/plugin marketplace add yanmxa/skills yanmxa
/plugin install skills@yanmxa
/reload-plugins
```

For project-local installation with `npx skills`, use `--agent universal` from the project root; San reads `.agents/skills/`.

**Claude Code**

```bash
claude plugin marketplace add yanmxa/skills
claude plugin install skills@yanmxa
```

**Codex**

```bash
codex plugin marketplace add yanmxa/skills
codex plugin add skills@yanmxa
```

**GitHub Copilot**

```bash
copilot plugin marketplace add yanmxa/skills
copilot plugin install skills@yanmxa
```

**Gemini CLI** — replace `dev` with the category you want.

```bash
gemini skills install https://github.com/yanmxa/skills.git --path skills/dev
```

</details>

## Skills

| Category | Skills |
| --- | --- |
| [Dev](skills/dev/) | `auto-dev`, `auto-research`, `find-skill`, `git`, `review`, `simplify` |
| [Media](skills/media/) | [`animate`](skills/media/animate/SKILL.md), [`post`](skills/media/post/SKILL.md), [`repost`](skills/media/repost/SKILL.md) |
| [Setup](skills/setup/) | `setup-ghostty`, [`setup-hysteria2`](skills/setup/setup-hysteria2/SKILL.md), `setup-tmux`, `setup-zsh`, [`wiki`](skills/setup/wiki/SKILL.md) |
| [Management](skills/mgmt/) | [`jira`](skills/mgmt/jira/SKILL.md) |
| [Games](skills/games/) | [`chess`](skills/games/chess/SKILL.md) |

Install `review` alongside `simplify` in the same agent and scope.

License: MIT.
