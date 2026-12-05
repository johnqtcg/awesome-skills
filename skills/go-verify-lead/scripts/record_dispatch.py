#!/usr/bin/env python3
"""record_dispatch.py — PostToolUse hook: record every Agent and Skill call in the run directory.

go-verify-lead declares this hook in its own frontmatter. A skill's hooks stay active for
the rest of the session once the skill is invoked, so this runs for every Agent and Skill
call made after go-verify-lead starts — including the reviewer agents that go-review-lead
dispatches. The record is written by the harness, not by the model; that is what lets
run_check.py and verdict.py tell a review that ran from a summary written instead of one.

What a record proves: this agent was dispatched (or this skill invoked) while the Go
sources had this fingerprint. What it cannot prove: that the model waited for the agent
and read its report. Under `claude -p` agents run in the background and PostToolUse fires
when the agent is launched, not when it finishes.

Reads the hook's JSON event on stdin. Writes `dispatches.jsonl` in the run directory, and
only when route.py has created that directory. Always exits 0 and prints nothing: a hook
that fails would surface an error on every tool call of the session.
"""
from __future__ import annotations

import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _state  # noqa: E402

AGENT_TOOLS = ("Agent", "Task")  # Task is the tool's earlier name


def main() -> int:
    try:
        event = json.load(sys.stdin)
        tool, inp = event.get("tool_name"), event.get("tool_input") or {}
        if tool in AGENT_TOOLS:
            kind, name = "agent", inp.get("subagent_type") or "general-purpose"
        elif tool == "Skill":
            kind, name = "skill", inp.get("skill")
        else:
            return 0
        if not isinstance(name, str) or not name:
            return 0
        repo = _state.repo_root(Path(event.get("cwd") or "."))
        run_dir = _state.default_run_dir(repo)
        base = _state.read_base(run_dir)["base"]
        record = {
            "schema_version": _state.SCHEMA_VERSION, "kind": kind, "name": name,
            "tool_use_id": event.get("tool_use_id"),
            "recorded_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "fingerprint": _state.fingerprint(repo, base),
        }
        with (run_dir / _state.DISPATCH_FILE).open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
    except (_state.StateError, OSError, ValueError, AttributeError):
        # Not a repo, no route run yet, unreadable event: nothing to record, and nothing
        # worth interrupting the session for.
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
