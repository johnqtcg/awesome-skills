#!/usr/bin/env bash
# stop_gate.sh — 编码代理宣布完成前，必须先通过项目的 `make check-fast`
#
# 一个文件承担两个 hook，标记文件的命名只在这里定义一次：
#   stop_gate.sh mark   PostToolUse(Write|Edit|MultiEdit)：本会话改过 .go 文件就留下标记
#   stop_gate.sh        Stop：有标记、且项目 Makefile 定义了 check-fast，就必须通过才能结束
#
# 按项目启用：Makefile 里没有 `check-fast:` 目标就直接放行，不影响非 Go 项目或未启用的项目。
# 只看本会话模型改过的 .go 文件，不看工作区：用户自己留着的未提交改动不触发检查。
#
# 自己计数，连续 3 次未通过后放行并提示用户。官方的连续 8 次上限在每次工具调用后清零
# （https://code.claude.com/docs/en/hooks § Stop input），模型一边修一边调用工具时永远到不了。
#
# 依赖 jq 和 make；缺 jq 时放行（宁可漏检，不能把每次结束都卡死）。

set -u
command -v jq >/dev/null 2>&1 || exit 0

input=$(cat)
sid=$(jq -r '.session_id // "unknown"' <<<"$input")
state="${TMPDIR:-/tmp}/claude-stop-gate"
mkdir -p "$state" 2>/dev/null || exit 0
marker="$state/$sid.go-edited"
count="$state/$sid.blocks"
max_blocks=3

if [ "${1:-}" = mark ]; then
  case "$(jq -r '.tool_input.file_path // ""' <<<"$input")" in
    *.go) : >"$marker" ;;
  esac
  exit 0
fi

[ -f "$marker" ] || exit 0                         # 本会话没改过 Go 代码
cd "${CLAUDE_PROJECT_DIR:-.}" 2>/dev/null || exit 0
if ! grep -qsE '^check-fast:' Makefile makefile GNUmakefile; then
  rm -f "$marker" "$count"                         # 项目未启用
  exit 0
fi

if out=$(make check-fast 2>&1); then
  rm -f "$marker" "$count"
  exit 0
fi

n=$(( $(cat "$count" 2>/dev/null || echo 0) + 1 ))
if [ "$n" -gt "$max_blocks" ]; then
  rm -f "$marker" "$count"
  jq -n --arg m "make check-fast 连续 $max_blocks 次未通过，已放行，需要人工处理。最后的输出：
$(tail -n 20 <<<"$out")" '{systemMessage: $m}'
  exit 0
fi
echo "$n" >"$count"
jq -n --arg r "make check-fast 未通过（第 $n/$max_blocks 次），修好再结束：
$(tail -n 40 <<<"$out")" '{decision: "block", reason: $r}'
exit 0
