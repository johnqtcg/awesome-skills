#!/usr/bin/env bash
# Reference model command for the opt-in forward eval: reads a prompt on stdin, prints the answer.
#
#   GO_BENCHMARK_EVAL_CMD="$PWD/scripts/eval_live.sh" python3 scripts/eval_ab.py --out <dir>
#
# The isolation flags are the ones security-review's eval_live.sh worked out (see that file for
# how each leak was found); the short version:
#   - empty working directory outside any repo, so no CLAUDE.md is discovered;
#   - --setting-sources local, so the user-level CLAUDE.md and plugin hooks do not reach either arm;
#   - no MCP servers;
#   - every tool denied by name, so the reply is one message — and the model cannot read the
#     fixture files (which state the expected answer) instead of answering.
#
# Auth: under a sandboxed parent `claude` reports "Not logged in" because the sandbox hides its
# credentials. Run this outside the sandbox, or set ANTHROPIC_API_KEY and add --bare in CI.
set -euo pipefail

MODEL="${GO_BENCHMARK_EVAL_MODEL:-claude-opus-5-5}"
ISOLATED="${GO_BENCHMARK_EVAL_CWD:-${TMPDIR:-/tmp}/go-benchmark-eval-cwd}"
mkdir -p "${ISOLATED}"

if find "${ISOLATED}" -maxdepth 1 -name 'CLAUDE.md' | grep -q .; then
  echo "eval_live.sh: ${ISOLATED} contains CLAUDE.md; the run would not be isolated" >&2
  exit 1
fi

cd "${ISOLATED}"
exec claude -p \
  --model "${MODEL}" \
  --setting-sources local \
  --strict-mcp-config \
  --mcp-config '{"mcpServers":{}}' \
  --disallowed-tools Bash,Read,Write,Edit,Grep,Glob,WebFetch,WebSearch,Task,NotebookEdit,AskUserQuestion,TodoWrite,Skill \
  --disable-slash-commands
