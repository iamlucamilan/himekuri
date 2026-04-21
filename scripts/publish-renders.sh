#!/usr/bin/env bash
# Render a whole year of PNGs and force-push them to the gh-pages branch.
# GitHub Pages serves them at https://<user>.github.io/<repo>/himekuri/YYYY-MM-DD.png
# which is what main.py fetches in MODE = "http".

set -euo pipefail

YEAR="${1:-$(date +%Y)}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP_RENDER="$(mktemp -d)"
WORKTREE="$(mktemp -d)/himekuri-pages"

cleanup() {
    rm -rf "$TMP_RENDER"
    git -C "$REPO_ROOT" worktree remove --force "$WORKTREE" 2>/dev/null || true
    rm -rf "$(dirname "$WORKTREE")"
}
trap cleanup EXIT

echo "render  year=$YEAR  → $TMP_RENDER"
python3 "$REPO_ROOT/render_himekuri.py" \
    --year "$YEAR" \
    --out-dir "$TMP_RENDER/himekuri" \
    --format png > /dev/null
echo "render  done ($(ls "$TMP_RENDER/himekuri" | wc -l | tr -d ' ') files, $(du -sh "$TMP_RENDER/himekuri" | cut -f1))"

echo "branch  prepare gh-pages worktree at $WORKTREE"
cd "$REPO_ROOT"
if git show-ref --verify --quiet refs/heads/gh-pages \
   || git ls-remote --exit-code --heads origin gh-pages >/dev/null 2>&1; then
    git fetch origin gh-pages:gh-pages 2>/dev/null || true
    git worktree add "$WORKTREE" gh-pages
else
    git worktree add --orphan -b gh-pages "$WORKTREE"
    # Clear the inherited index/tree but preserve the .git pointer file.
    (cd "$WORKTREE" && git rm -rf . >/dev/null 2>&1 || true)
fi

echo "sync    rsync renders into worktree"
mkdir -p "$WORKTREE/himekuri"
rsync -a --delete "$TMP_RENDER/himekuri/" "$WORKTREE/himekuri/"

# drop a .nojekyll so GH Pages serves dot-prefixed and bracketed files raw
touch "$WORKTREE/.nojekyll"

cd "$WORKTREE"
git add -A
if git diff --cached --quiet; then
    echo "nothing to publish — gh-pages already up to date"
    exit 0
fi
git commit -m "renders: $YEAR"
git push -f origin gh-pages
echo "pushed  origin/gh-pages"
echo "url     https://iamlucamilan.github.io/himekuri/himekuri/YYYY-MM-DD.png"
