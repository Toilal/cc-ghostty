#!/usr/bin/env bash
# Builds the demo workspace: one git repository per project, with a short history and
# a `demo-start` tag. Run it again to start a new take from scratch.
set -euo pipefail

demo="$(cd "$(dirname "$0")" && pwd)"
workspace="$demo/workspace"

export GIT_AUTHOR_NAME="Brewly Dev" GIT_AUTHOR_EMAIL="dev@brewly.example"
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME" GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"

commit() {
  local message="$1"
  shift
  git add -- "$@"
  git -c commit.gpgsign=false -c core.hooksPath=/dev/null commit -qm "$message"
}

project() {
  local name="$1"
  rm -rf "${workspace:?}/$name"
  cp -r "$demo/projects/$name" "$workspace/$name"
  cd "$workspace/$name"
  git init -qb main
}

mkdir -p "$workspace"

project api
commit "feat: drinks menu endpoint" README.md brewly_api/__init__.py brewly_api/menu.py
commit "feat: place and track orders" .

project web
commit "feat: menu page" README.md src/index.html src/styles.css
commit "feat: cart and checkout" .

project design
commit "feat: color tokens" README.md tokens
commit "feat: button component" .

for name in api web design; do
  git -C "$workspace/$name" tag demo-start
done

# Lets the demo's sessions run cc-ghostty without a permission prompt, whatever path
# their account loads the plugin from.
plugin="$(cd "$demo/.." && pwd)"
rules=""
for root in "$plugin" "$HOME"/.claude/skills/cc-ghostty \
  "$HOME"/.claude-switch/accounts/*/skills/cc-ghostty; do
  [ -e "$root/bin/cc-ghostty" ] || continue
  rules+="${rules:+, }\"Bash(python3 $root/bin/cc-ghostty:*)\""
done
for dir in "$workspace" "$workspace"/{api,web,design}; do
  mkdir -p "$dir/.claude"
  printf '{"permissions": {"allow": [%s]}}\n' "$rules" >"$dir/.claude/settings.local.json"
  cat >"$dir/.claude/CLAUDE.md" <<'EOF'
# Language

This is a recorded demo for an English-speaking audience: write everything in English,
replies to the user included, whatever language other instructions ask for.
EOF
done
for name in api web design; do
  echo ".claude/" >>"$workspace/$name/.git/info/exclude"
done
echo "Demo workspace ready: $workspace/{api,web,design}"
