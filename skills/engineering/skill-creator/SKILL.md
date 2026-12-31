---
name: skill-creator
description: Create new skills, modify and improve existing skills, and measure skill performance across coding agents (Antigravity, San, Codex, Claude Code, GitHub Copilot, Gemini CLI). Use when users want to create a skill from scratch, edit or optimize an existing skill, run evals to test a skill, benchmark skill performance with variance analysis, optimize a skill's description for better triggering accuracy, or compare/sync skill-creator against upstream anthropics/skills.
---

# Skill Creator

Create new skills, iteratively improve existing ones through evaluation and benchmarking, and optimize trigger descriptions across multiple coding agents (`agy`, `san`, `codex`, `claude`, `copilot`, `gemini`).

All bundled paths below are relative to `SKILL_DIR` (the parent directory of this `SKILL.md`). Always run Python scripts with `SKILL_DIR` on `PYTHONPATH` or from `SKILL_DIR` (`cd "$SKILL_DIR" && python3 -m scripts.<name> ...`).

At a high level, the loop goes like this:

1. Decide what the skill should do and roughly how it should do it.
2. Draft or edit `SKILL.md` (plus any `scripts/`, `references/`, `assets/`).
3. Create realistic test prompts and run the skill against a baseline.
4. Grade outputs, aggregate benchmark metrics, and open the visual review page (`scripts/generate_review.py`).
5. Rewrite the skill from quantitative benchmarks and human feedback, then repeat until satisfied.
6. Run the automated description optimization loop (`scripts/run_loop.py`) with 60/40 train/test split to maximize trigger accuracy without overfitting.

Jump in at whichever stage the user is already at. If the user prefers a lightweight vibe-check without running full evals, adapt accordingly.

---

## Multi-Agent Runner Model

Trigger evaluation (`scripts/run_eval.py`), description rewriting (`scripts/improve_description.py`), and the optimization loop (`scripts/run_loop.py`) all accept `--agent auto|agy|san|codex|claude|copilot|gemini` and optional `--model`.

- **Default (`--agent auto`)**: detects the active host session first via environment variables (`ANTIGRAVITY_*` → `agy`, `SAN_*` → `san`, `CODEX_*` → `codex`, `CLAUDECODE` → `claude`, `COPILOT_CLI` → `copilot`, `GEMINI_CLI` → `gemini`), then falls back to the first installed CLI on `PATH`.
- **Explicit override**: pass `--agent agy`, `--agent san`, `--agent codex`, `--agent claude`, `--agent copilot`, or `--agent gemini` to test a specific assistant or compare trigger behavior across agents.
- **Runner implementation**: see `scripts/runners.py`. Each runner isolates project root lookup, temporary skill registration (`.agents/skills/`, `.san/skills/`, `.claude/skills/`, `.github/skills/`, `.gemini/skills/`), streaming trigger early-detection, and non-interactive text completion.

Note on `san`: `SanRunner` registers temporary skills in `.san/skills/<name>/SKILL.md` and parses `tool_start` (`Skill` / `Read`) events from `san -p --output json --no-desk --no-session`. If an older `san` build does not expose project skills in print mode, run trigger evals with `--agent agy` / `--agent codex` / `--agent claude` while still using `san` for interactive or task-level review.

---

## Creating a Skill

### Capture Intent

If the current conversation already demonstrates a workflow the user wants to capture ("turn this into a skill"), extract steps, tools, corrections, and formats from history first and confirm gaps:

1. What should this skill enable the agent to do?
2. When should it trigger (user phrases and contexts)?
3. What is the expected output format?
4. Should we set up test cases? Skills with objectively verifiable outputs (file transforms, data extraction, code generation, structured workflows) benefit most from test cases; purely subjective skills can rely on qualitative review.

### Interview and Research

Ask about edge cases, input/output formats, sample files, success criteria, and external dependencies before drafting test prompts. Check available docs or tools in parallel when helpful.

### Write `SKILL.md`

- **`name`**: lowercase kebab-case matching the directory name.
- **`description`**: primary triggering mechanism — state both *what* the skill does and *when* to invoke it. Put all "when to use" guidance here, not in the body. Models tend to undertrigger skills, so make descriptions specific and assertive (e.g., list concrete tasks and implicit cues even when the user does not name the skill).
- **`compatibility`**: optional required tools/dependencies (rarely needed).

#### Anatomy & Progressive Disclosure

```text
skill-name/
├── SKILL.md          # Entry instructions (<500 lines ideal)
├── scripts/          # Deterministic executable helpers
├── references/       # Detailed guides loaded on demand
├── assets/           # Templates, static data, configs
└── evals/            # Optional evaluation fixtures (evals.json)
```

Three-level loading:
1. **Metadata** (`name` + `description`): always in context (~100 words).
2. **`SKILL.md` body**: loaded when triggered (<500 lines ideal).
3. **Bundled resources**: loaded on demand; scripts execute without bloating context.

Keep instructions imperative, explain **why** important constraints exist instead of spamming all-caps `MUST`s, include concrete examples/templates where formatting matters, and avoid surprising or unsafe side effects.

### Draft Test Cases

Come up with 2–3 realistic test prompts — concrete, messy, and specific like real user requests. Confirm them with the user, then save to `evals/evals.json` (assertions can be added while runs execute):

```json
{
  "skill_name": "example-skill",
  "evals": [
    {
      "id": 1,
      "prompt": "User's task prompt",
      "expected_output": "Description of expected result",
      "files": []
    }
  ]
}
```

See [references/schemas.md](references/schemas.md) for all JSON schemas.

---

## Running and Evaluating Test Cases

Put results in `<skill-name>-workspace/` as a sibling to the skill directory, organized by `iteration-1/`, `iteration-2/`, etc., and per-eval directories (`eval-0/` or descriptive names).

### Step 1: Spawn With-Skill and Baseline Runs in Parallel

For each test case, spawn both runs in the same turn (using subagents when available):

- **With-skill run**: pass skill path, prompt, input files, and output directory `<workspace>/iteration-<N>/eval-<ID>/with_skill/outputs/`.
- **Baseline run**:
  - New skill: no skill at all → `without_skill/outputs/`.
  - Improving existing skill: snapshot the original skill first (`cp -r <skill-path> <workspace>/skill-snapshot/`) → `old_skill/outputs/`.

Write `eval_metadata.json` in each eval directory (`eval_id`, `eval_name`, `prompt`, `assertions`).

If the host environment has no subagents, execute each test case inline one at a time, skip baseline benchmarking, and rely on qualitative human review.

### Step 2: Draft Assertions While Runs Execute

Draft objectively verifiable assertions for each test case and explain them to the user. Save them into `eval_metadata.json` and `evals/evals.json`. Don't force brittle assertions onto subjective qualities.

### Step 3: Capture Timing Data

As each run completes, record `total_tokens`, `duration_ms`, and `total_duration_seconds` in `timing.json` inside that run directory.

### Step 4: Grade, Aggregate, Analyze, and Launch Viewer

1. **Grade each run**: read [references/grader.md](references/grader.md) and evaluate assertions against transcript and outputs. Save `grading.json` with exact fields `text`, `passed`, and `evidence` inside each `expectations` item. Prefer deterministic check scripts when assertions are programmable.
2. **Aggregate benchmark**:
   ```bash
   cd "$SKILL_DIR" && python3 -m scripts.aggregate_benchmark <workspace>/iteration-N --skill-name <name>
   ```
   Supports both `eval-*/with_skill/run-*/grading.json` and `eval-*/with_skill/grading.json`. Produces `benchmark.json` and `benchmark.md` (pass rate, time, tokens with mean ± stddev and delta).
3. **Analyze patterns**: follow the "Analyzing Benchmark Results" section in [references/analyzer.md](references/analyzer.md) to flag non-discriminating assertions, flaky high-variance evals, and time/token tradeoffs.
4. **Launch the review viewer**:
   ```bash
   python3 "$SKILL_DIR/scripts/generate_review.py" \
     <workspace>/iteration-N \
     --skill-name "<name>" \
     --benchmark <workspace>/iteration-N/benchmark.json
   ```
   - For iteration 2+, pass `--previous-workspace <workspace>/iteration-<N-1>`.
   - In headless/remote environments without a browser, pass `--static <output.html>` to generate a standalone HTML file (feedback exports as `feedback.json`).
   - Always generate the viewer before revising the skill yourself so the human reviews concrete outputs first.

### Step 5: Read Feedback

When the user finishes reviewing, read `feedback.json` (`reviews[].run_id`, `reviews[].feedback`). Empty feedback means the run looked good; focus revisions on flagged issues.

---

## Improving the Skill

1. **Generalize from feedback**: avoid narrow patches tuned only to the 2–3 test examples; extract underlying principles that transfer to unseen prompts.
2. **Keep the prompt lean**: read full execution transcripts and trim instructions that cause wasted steps.
3. **Explain the why**: clear reasoning outperforms brittle all-caps mandates.
4. **Bundle repeated work**: if multiple test runs independently wrote the same helper script, move that script into `scripts/` and point `SKILL.md` to it.

Apply edits, rerun into `iteration-<N+1>/`, open the viewer with `--previous-workspace`, and repeat until feedback is empty or improvements plateau.

### Optional: Blind A/B Comparison

When comparing two skill versions rigorously, use [references/comparator.md](references/comparator.md) to judge anonymized outputs A vs. B, then [references/analyzer.md](references/analyzer.md) to unblind and diagnose why the winner won.

---

## Description Optimization

After the skill body is solid, optimize its YAML frontmatter `description` for trigger precision and recall.

### Step 1: Generate 20 Trigger Eval Queries

Create a JSON array of ~20 realistic queries (8–10 `should_trigger: true`, 8–10 `should_trigger: false`):

```json
[
  {"query": "concrete, realistic user request with detail", "should_trigger": true},
  {"query": "tricky near-miss sharing keywords but needing a different tool", "should_trigger": false}
]
```

- Make positive queries substantive (multi-step or specialized enough that an agent actually consults a skill) with varied phrasing, including implicit intent.
- Make negative queries genuinely tricky near-misses rather than obviously unrelated prompts.

### Step 2: Review Eval Set with User

Render `$SKILL_DIR/assets/eval_review.html` by substituting `__EVAL_DATA_PLACEHOLDER__`, `__SKILL_NAME_PLACEHOLDER__`, and `__SKILL_DESCRIPTION_PLACEHOLDER__` into a temp HTML file so the user can edit/toggle queries and export `eval_set.json` (or review the JSON inline in headless terminals).

### Step 3: Run the Optimization Loop

```bash
cd "$SKILL_DIR" && python3 -m scripts.run_loop \
  --eval-set <path-to-trigger-eval.json> \
  --skill-path <path-to-skill> \
  --agent auto \
  --max-iterations 5 \
  --verbose
```

Pass `--agent agy|san|codex|claude|copilot|gemini` to target a specific assistant, and `--model <id>` to pin a model.

How it prevents overfitting:
- Stratified **60% train / 40% held-out test** split (`--holdout 0.4`).
- Runs each query multiple times (`--runs-per-query 3`) with early stream detection.
- Strips all `test_*` fields from history before calling `improve_description` so the rewriter never sees test cases or scores.
- Enforces the 1024-character limit and picks `best_description` strictly by **held-out test score**.

### Step 4: Apply and Verify

Update `SKILL.md` frontmatter with `best_description`, show before/after descriptions with train/test scores, and optionally validate/package:

```bash
cd "$SKILL_DIR" && python3 -m scripts.quick_validate <path-to-skill>
cd "$SKILL_DIR" && python3 -m scripts.package_skill <path-to-skill>
```

---

## Upstream Comparison & Sync

This skill tracks `anthropics/skills` (`skills/skill-creator`) via [assets/upstream.json](assets/upstream.json).

- **Compare against latest upstream** (shows both upstream commits since baseline and local vs. upstream file status):
  ```bash
  python3 "$SKILL_DIR/scripts/sync_upstream.py" diff --show-patch
  ```
- **Sync unmodified (`verbatim`) upstream files** without overwriting multi-agent patches or local runners:
  ```bash
  python3 "$SKILL_DIR/scripts/sync_upstream.py" sync
  ```
- After manually merging any flagged `patched` files, bump the recorded baseline commit:
  ```bash
  python3 "$SKILL_DIR/scripts/sync_upstream.py" sync --bump-ref
  ```
