#!/usr/bin/env bash
# check_installed_agents.sh — are the reviewer agents Claude Code loads the ones this
# repository ships?
#
# go-review-lead dispatches eight go-*-reviewer agents by name, and Claude Code loads
# them from ~/.claude/agents: a copy nothing keeps in step with the repository. On
# 2026-12-04 all eight installed copies were older than the repository's and lacked the
# "Findings JSON block" instruction the lead parses, so every consolidation silently fell
# back to reading prose.
#
# Usage: check_installed_agents.sh [SOURCE_DIR] [INSTALLED_DIR]
#   SOURCE_DIR     default: <repo>/outputexample/go-review-lead/agents
#   INSTALLED_DIR  default: ~/.claude/agents
# An empty argument is an error, not "use the default".
#
# Exit: 0  every agent is installed and byte-identical
#       1  at least one is missing or different (each named on stdout, plus the
#          command that reinstalls them)
#       2  usage error, source dir missing, or no *-reviewer.md in it — nothing to
#          compare is not a pass
set -u

[ $# -le 2 ] || { echo "usage: $0 [SOURCE_DIR] [INSTALLED_DIR]" >&2; exit 2; }
here="$(cd "$(dirname "$0")" && pwd)"
src="${1-$here/../../../outputexample/go-review-lead/agents}"
dst="${2-$HOME/.claude/agents}"
[ -n "$src" ] && [ -d "$src" ] || { echo "source dir not found: '$src'" >&2; exit 2; }
[ -n "$dst" ] || { echo "installed dir is empty" >&2; exit 2; }

n=0
bad=0
for f in "$src"/*-reviewer.md; do
  [ -e "$f" ] || continue
  n=$((n + 1))
  name=$(basename "$f")
  if [ ! -f "$dst/$name" ]; then
    echo "MISSING  $name"
    bad=1
  elif ! cmp -s "$f" "$dst/$name"; then
    echo "DIFFERS  $name"
    bad=1
  else
    echo "OK       $name"
  fi
done

[ "$n" -gt 0 ] || { echo "no *-reviewer.md agent definitions in '$src'" >&2; exit 2; }
if [ "$bad" -ne 0 ]; then
  echo "reinstall: cp \"$src\"/*-reviewer.md \"$dst\"/"
  exit 1
fi
echo "all $n agents installed and identical"
