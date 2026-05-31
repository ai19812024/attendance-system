---
name: project-dashboard
description: Generate a single-file HTML dashboard showing development phases, milestones achieved, milestones remaining, and the end-point definition for any project. Includes a Push-to-GitHub button wired to a safe local helper script. Use when the user says "show progress", "dev dashboard", "project status", "where are we", "milestones", "what's left", or asks for a status report on the project under development.
---

# project-dashboard

Reusable skill — produces a self-contained `dashboard.html` plus a `push-to-github.sh` helper for any project, not just this one.

## When to invoke

User says any of:

- "give me a dashboard / status page"
- "where are we on the project"
- "what milestones are done / left"
- "show progress"
- "/project-dashboard"

## What it produces

1. `<project>/.dashboard/dashboard.html` — open in browser, no build step.
2. `<project>/.dashboard/push-to-github.sh` — safe push helper invoked from the dashboard button.

Both live under `.dashboard/` so they don't pollute the project root, and so the user can `.gitignore` them if they want.

## Decision flow

Run these steps every time the user invokes the skill. **Do not skip the scan.** Stale dashboards are worse than no dashboard.

### 1. Detect project root

- If user is in a Cowork session with a mounted folder, use that folder.
- Else, walk up from `cwd` until a `.git` or `package.json` or `pyproject.toml` is found.
- Refuse if none of the above exist — ask the user which folder.

### 2. Gather status data

In this order, stop when you have enough:

1. **Task tracker** — read `IMPLEMENTATION_CHECKLIST.md`, `TODO.md`, `ROADMAP.md`, `PROGRESS.md`, or the Cowork task list. Count completed vs. open.
2. **Git telemetry**:
   ```bash
   git log -1 --format="%h|%s|%cd" --date=short
   git status --porcelain | wc -l         # uncommitted file count
   git rev-list --left-right --count origin/$(git branch --show-current)...HEAD
   git config --get remote.origin.url
   ```
3. **Source-of-truth scan** — count modules (`*.py`, `*.ts`, `*.tsx`, `*.go`, …) and total LOC. Use `wc -l` once, not per-file.
4. **Phase detection** — parse markdown headings like `## Phase N` or `### vX.Y` from checklist files.

If no checklist exists, **ask the user** for the milestone list before generating — guessing produces a useless dashboard.

### 3. Classify each phase

- `done`   — every sub-task ticked.
- `active` — at least one sub-task ticked, at least one open.
- `todo`   — none ticked.

The most recently completed `done` phase ranks above the first `active` phase in the timeline.

### 4. Pick the "end point"

Use this priority:

1. Explicit "v1.0 / production / launch" section in the checklist.
2. The last phase listed in the roadmap.
3. Ask the user: *"What does 'shipped' look like for this project?"*

Write the end-point card in concrete terms (deploy target, who uses it, what KPIs).

### 5. Write the files

Copy the template at `assets/dashboard.template.html` (see this skill folder), substitute the data, write to `<project>/.dashboard/dashboard.html`.

Also write `push-to-github.sh` (see template below). `chmod +x` it.

Template substitutions:

| Placeholder           | Replace with                                  |
|----------------------|-----------------------------------------------|
| `{{PROJECT_NAME}}`    | repo name or folder name                      |
| `{{REPO_URL}}`        | from `git config --get remote.origin.url`    |
| `{{BRANCH}}`          | `git branch --show-current`                   |
| `{{KPI_DONE}}`        | completed task count                          |
| `{{KPI_TOTAL}}`       | total task count                              |
| `{{KPI_UNCOMMIT}}`    | `git status --porcelain | wc -l`              |
| `{{KPI_MODULES}}`     | source file count                             |
| `{{KPI_LOC}}`         | total LOC                                     |
| `{{PHASES_JSON}}`     | JSON array `[{v, t, state}, …]`               |
| `{{DONE_JSON}}`       | JSON array of strings                         |
| `{{TODO_JSON}}`       | JSON array of strings                         |
| `{{ENDPOINT_HTML}}`   | the end-point card body                       |

### 6. Show the user

Output one link only:

```
[Open dashboard](computer:///path/to/project/.dashboard/dashboard.html)
```

Mention they can re-run the skill any time to refresh the snapshot.

## GitHub push button — security

The button does **not** push directly from the browser. It opens a modal showing the exact command:

```
bash .dashboard/push-to-github.sh "Dashboard snapshot"
```

This is on purpose. A browser-driven push would need either:

- An MCP shell tool (not assumed available), or
- A local web server with a `/push` endpoint (extra surface, extra auth).

The shell helper:

- Refuses if working tree is clean (no empty commits).
- Refuses to commit anything matching `.env`, `*.pem`, `*.key`, `credentials.json`, `secrets.json` — operator must unstage explicitly.
- Never uses `--no-verify` or `--no-gpg-sign`.
- Never `--force` pushes unless `PUSH_FORCE=1` is set explicitly, and only with `--force-with-lease`.
- Pushes the **current** branch only — refuses on detached HEAD.

If the user wants one-click push, they can wire an OS-level hotkey to the script. Document this; don't build it.

## Template — push-to-github.sh

```bash
#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"
[ -d .git ] || { echo "not a git repo"; exit 2; }
BRANCH="$(git branch --show-current)"
[ -n "$BRANCH" ] || { echo "detached HEAD"; exit 2; }
if git diff --quiet && git diff --cached --quiet && \
   [ -z "$(git ls-files --others --exclude-standard)" ]; then
  echo "Nothing to commit." ; exit 0
fi
git add --all --
if git diff --cached --name-only | \
   grep -E '(^|/)(\.env|\.env\.[^/]+|.*\.pem|.*\.key|credentials\.json|secrets\.json)$' \
   >/dev/null; then
  echo "secret-shaped file staged — refusing"; exit 3
fi
git commit -m "${1:-Dashboard snapshot $(date -u +%Y-%m-%dT%H:%M:%SZ)}"
if [ "${PUSH_FORCE:-0}" = "1" ]; then
  git push --force-with-lease origin "$BRANCH"
else
  git push origin "$BRANCH"
fi
```

## When NOT to use

- One-off "list of open todos" questions → just answer in chat.
- The user wants a chart or burndown — different deliverable, use chart skill.
- No git, no checklist, no roadmap — ask for one before generating.

## Refresh cadence

The dashboard is a **snapshot**, not live. Re-run the skill (or `/project-dashboard`) after each milestone, or wire it to a scheduled task: `every monday at 9am: regenerate the project dashboard`.

## Done criteria for the skill

A successful run leaves the user with:

1. A working `dashboard.html` that opens in a browser without errors.
2. A working `push-to-github.sh` that exits 0 on a clean tree and pushes on a dirty tree.
3. A one-line message in chat pointing at the dashboard file.
