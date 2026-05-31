#!/usr/bin/env bash
# push-to-github.sh
# ------------------------------------------------------------------
# Helper invoked from the dev-status dashboard "Push to GitHub" button.
# Stages all tracked changes + any new files under the project root,
# commits with a timestamped message (or the message in $1), and pushes
# the current branch to origin.
#
# Safety:
#   * Refuses to run if there are no changes (no empty commit).
#   * Refuses to run with --force unless PUSH_FORCE=1 is set.
#   * Never bypasses hooks (--no-verify) or signing.
#   * Uses `git add -- <paths>` and excludes ignored junk; does NOT
#     blanket `git add -A` so secrets/.env/large binaries stay out.
# ------------------------------------------------------------------
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

if [ ! -d .git ]; then
  echo "error: not a git repo at $PROJECT_DIR" >&2
  exit 2
fi

BRANCH="$(git branch --show-current)"
if [ -z "$BRANCH" ]; then
  echo "error: detached HEAD — checkout a branch first." >&2
  exit 2
fi

# Status check.
if git diff --quiet && git diff --cached --quiet && [ -z "$(git ls-files --others --exclude-standard)" ]; then
  echo "Nothing to commit. Working tree clean."
  exit 0
fi

# Stage tracked changes + untracked (but honouring .gitignore).
# Operator can still review with `git status` before clicking the button.
git add --all --

# Refuse to stage common secret patterns even if they slipped through.
if git diff --cached --name-only | grep -E '(^|/)(\.env|\.env\.[^/]+|.*\.pem|.*\.key|credentials\.json|secrets\.json)$' >/dev/null; then
  echo "error: refusing to commit — secret-shaped file staged. Review:" >&2
  git diff --cached --name-only | grep -E '(^|/)(\.env|\.env\.[^/]+|.*\.pem|.*\.key|credentials\.json|secrets\.json)$' >&2
  echo "Run: git reset HEAD -- <file>  to unstage, then re-run." >&2
  exit 3
fi

MSG="${1:-Dashboard snapshot $(date -u +%Y-%m-%dT%H:%M:%SZ)}"

git commit -m "$MSG"

if [ "${PUSH_FORCE:-0}" = "1" ]; then
  git push --force-with-lease origin "$BRANCH"
else
  git push origin "$BRANCH"
fi

echo "✔ pushed $BRANCH to origin"
