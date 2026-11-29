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

Add `project` to the install command to scope the bundle to the current project. Use `/skill` to find or enable a skill. The bundled chess command is `/skills:chess <red-model> vs <black-model>`.

To install only `chess`, clone this repository and copy `skills/games/chess/` (including its scripts and assets) to `~/.san/skills/chess/`, or to `<project>/.san/skills/chess/` for project scope. Review any existing local copy before replacing it. Then run `/chess <red-model> vs <black-model>` in San. This skill also needs Python 3.8+, tmux, [Ego Lite](https://lite.ego.app/) (`ego-browser` on `PATH`), and two connected model selections in San.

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
| [Setup](skills/setup/) | `setup-ghostty`, [`setup-hysteria2`](skills/setup/setup-hysteria2/SKILL.md), `setup-tmux`, `setup-zsh` |
| [Management](skills/mgmt/) | [`jira`](skills/mgmt/jira/SKILL.md): issues and sprints |
| [Games](skills/games/) | [`chess`](skills/games/chess/SKILL.md): run a two-model Xiangqi match in San |

Install `review` alongside `simplify` in the same agent and scope.

License: MIT.
