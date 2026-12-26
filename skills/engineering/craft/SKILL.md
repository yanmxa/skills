---
name: craft
description: Establish or enforce a repository coding contract for cohesive file layout, consistent domain naming, explicit module boundaries, restrained abstraction, and minimal comments. Use when bootstrapping coding standards into AGENTS.md or rules, designing new modules or directory layouts, renaming or reorganizing files, or when explicitly invoked as an authoring contract. Not for read-only bug/security reviews (use `review`) or report-first cleanup audits (use `simplify`).
---

# Craft: Coding Contract

## Precedence

When rules conflict, apply in order:

1. **External contracts** — wire/JSON/DB/API/CLI/config/exported package names and schemas. Never rename them as incidental cleanup without explicit migration or mapping.
2. **Canonical repo conventions** — follow the repository's current, intentional patterns; do not copy legacy anti-patterns when a modern pattern already exists.
3. **Language & framework idioms** — e.g., Go `Enabled`/`User` vs. JS/Java `isEnabled`, TS/Python top-level export disambiguation (`createOrder` vs. Go `order.Create`).
4. **Contract defaults below.**

## 1. Domain Vocabulary & Consistency

- Inspect the directory tree, sibling modules, and existing glossary before creating any file or symbol.
- One domain concept gets one name across directories, files, types, functions, configs, APIs, and tests. Do not drift between synonyms (`user`/`account`/`member`, `fetch`/`load`/`get`) for the same semantic role.
- When refactoring internal names, update every caller, test, config, and doc reference in one pass. Do not leave unrequested internal backward-compatibility aliases or dual-path fallbacks.

## 2. File & Directory Layout

- **Organize by domain and responsibility**, not unowned grab-bag folders (`utils/`, `helpers/`, `misc/`). Keep domain-specific helpers next to their owner; use cross-domain packages only for stable concepts shared by multiple domains.
- **Avoid both monoliths and micro-file sprawl.** Co-locate a cohesive concept with its tightly coupled types, errors, and private helpers. Do not explode a small feature into artificial `types.*` / `constants.*` / `helpers.*` / `mapper.*` micro-files; split only when distinct change reasons emerge.
- **Distinguish public entrypoints from barrel bloat.** Explicit module/package entrypoints (`index.ts`, `__init__.py`, `lib.rs`) that define a minimal public API are good; internal `export *` re-export chains that hide ownership or cause cycles are not.
- **Keep file naming uniform.** Match file names to their primary role/export and use one casing convention per language and layer; never mix casing styles inside the same directory.
- **Align tests with repo layout.** Follow existing test placement (co-located vs. `tests/`), naming, and shared fixtures. Test public module contracts rather than mocking internal private helpers.

## 3. Deliberate Naming

- **Eliminate redundant stuttering** where enclosing context already qualifies the symbol (`auth/token.go`, `user.email`, Go `order.Create`), while keeping top-level exports unambiguous where flat imports are idiomatic (e.g., TS/Python `createOrder`).
- **Name intent and contract, not mechanics:** prefer domain meaning (`retryAfter`, `activeSessions`, `parseConfig`) over storage or implementation details (`sleepMs`, `sessionMap`, `doJsonLoad`).
- **Keep verb and predicate semantics uniform within a codebase:**
  - Queries: pick one repo convention and stick to it (e.g., separate expected lookup from optional lookup consistently, respecting language idioms like `dict.get()` / `Map.get()`).
  - Booleans: positive phrasing (`isEnabled` / `enabled`, never `isNotDisabled`).
  - Mutations & conversions: explicit action verbs (`create`, `update`, `delete`, `apply`, `emit`, `sync`) and clear boundary conversions (`parse*`, `format*`/`encode*`, `to*`/`from*`).
- **Reject empty filler names:** avoid `data`, `info`, `obj`, `val`, `temp`, `flag`, `helper`, `util`, and unqualified generic roles like `DataManager` or `BaseProcessor` unless the domain or framework defines that exact term.

## 4. Boundaries, Cohesion & Coupling

- **Minimal public surface:** export only the intentional module contract; keep internal helpers, representations, and wire adapters private.
- **Unidirectional, acyclic dependencies:** dependencies point toward core domain logic. Entry points, frameworks, and I/O adapters depend on domain contracts — never the reverse. Never import another module's private internals.
- **Narrow interfaces, edges own side effects:** pass only the fields or minimal interface a caller needs — no god-objects or implicit globals. Keep core domain logic pure and push I/O, network, clock, and framework glue to boundaries.
- **Validate at trust boundaries; trust internal invariants:** validate untrusted input once at entry points with actionable errors, and make illegal states unrepresentable in types. Inside trusted code, fail loudly on violated invariants instead of adding silent fallbacks (`?? default`), redundant null guards, or broad `catch` blocks that swallow errors.
- **Single source of truth:** define each business rule, schema, enum, and default once; never duplicate rules across layers.

## 5. Zero Redundancy & Restrained Abstraction

- **Reuse first:** check existing repo primitives, standard libraries, and installed dependencies before writing new helpers.
- **No speculative generality:** avoid single-implementation interfaces, unused config flags, generic factories, or thin pass-through wrappers unless a real boundary (I/O seam, plugin contract, multiple concrete implementations) requires them.
- **Safe deletion of dead code:** remove unused internal symbols, unreachable branches, and commented-out code (Git is history) — but always verify callers, public exports, and dynamic/config/string references before deleting.
- **Semantic cohesion over blind DRY:** extract shared logic only when call sites share domain meaning and change reasons; small local duplication beats coupling unrelated flows with boolean flags. Do not shred a simple linear flow into trivial one-use private helpers.

## 6. Minimal, High-Signal Comments

- **Default to no comments.** If code needs a comment to explain *what* it does, improve the naming or structure instead.
- **Comment only *why*, invariants, or constraints:**
  - Non-obvious invariants, ordering requirements, or concurrency/locking rules.
  - External API quirks, protocol caveats, or bug workarounds (link spec/issue when available).
  - Intentional trade-offs or bounded shortcuts (state the assumption and threshold).
  - Public API docstrings only when repo/language conventions require them or when units, ownership, concurrency, or error semantics are not obvious from the signature.
- **Never write:** code restatements (`// increment count`), edit-narration comments (`// Added validation`, `// Fix for timeout`), mechanical type-repeating docstrings, section banners (`// === Helpers ===`), author/date remarks, commented-out code, or context-free `TODO`s.

## 7. Execution Workflow

### Mode A: Authoring / Refactoring

1. **Pre-flight:** inspect sibling files (structure and casing), grep for existing repo helpers and glossary terms, locate sibling tests, and decide public exports vs. internals before editing.
2. **Scope discipline:** enforce this contract on new and touched code only. Do not opportunistically rename unrelated files, reformat untouched functions, or reorder untouched imports.
3. **Pre-finish diff audit:** inspect `git diff` for synonym drift, accidental external/wire renames, leftover internal compatibility shims, drive-by churn, dead code, and narration comments.

### Mode B: Bootstrap a Repo Contract

When asked to codify coding standards for a repository, inspect its actual languages, directory layout, casing, test conventions, and linters, then write a concise, repo-calibrated contract into `AGENTS.md`, `CLAUDE.md`, or `.cursor/rules/` (merging with existing rules rather than overwriting).
