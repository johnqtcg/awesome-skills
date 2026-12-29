#!/usr/bin/env python3
"""Re-measure how Claude Code's `WebSearch` treats the constructs SKILL.md makes claims about.

SKILL.md § Execution Environment tells the agent which limits the search tool enforces and which
are not a filter. On 2026-09-24 every result of the `site:`, `-site:` and `filetype:` queries fitted
the operator, so the table called them filters; on 2026-12-23 other queries returned pages that broke
them, and nothing in the repository could notice, because every other check here is offline. Run this
after a Claude Code upgrade.

    python3 scripts/probe_websearch.py --list          # the calls it would make
    python3 scripts/probe_websearch.py --run           # make them (needs a logged-in CLI)
    python3 scripts/probe_websearch.py --judge DIR     # judge recorded streams again

The expected effect of each row and the list of unreachable hosts are read from SKILL.md, so there
is no second copy here to forget. `--run` starts one `claude -p` per probe with only `WebSearch`
allowed and saves each stream to `--out`. Inside Claude Code's own sandbox the child reports "Not
logged in", because the sandbox hides the login; use a plain terminal.

A probe counts only if the recorded call is the one that was asked for and it returned results. One
result that breaks a limit shows that it is not a filter. Results that all fit prove nothing for an
operator typed into the query, because it can influence the ranking: that is "not measured". One
sample per probe shows that behaviour changed; it does not prove a rule. Read the URLs it prints
before editing SKILL.md, then update the table, its date and version, and lint rule GS019.

Exit codes: 0 every probe matches SKILL.md · 1 at least one differs · 3 at least one was not measured
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

SKILL_DIR = Path(__file__).resolve().parents[1]
SECTION = "Execution Environment — `WebSearch` Is Not Google"
EFFECTS = ("not a filter", "enforced", "refused")


def _load_linter():
    path = SKILL_DIR / "scripts" / "lint_search_report.py"
    spec = importlib.util.spec_from_file_location("gs_lint_for_probe", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


LINT = _load_linter()


def on_host(url: str, host: str) -> bool:
    name = (urlparse(url).hostname or "").lower()
    return name == host or name.endswith("." + host)


# id -> (first cell of the SKILL.md row, WebSearch input, "does this result URL break the limit?")
PROBES = {
    "site": (
        "`site:` in the query",
        {"query": "max_connections wait_timeout site:dev.mysql.com"},
        lambda url: not on_host(url, "dev.mysql.com"),
    ),
    "minus-site": (
        "`-site:` in the query",
        {"query": "Go 教程 goroutine -site:csdn.net"},
        lambda url: on_host(url, "csdn.net"),
    ),
    "filetype": (
        "`filetype:` in the query",
        {"query": "kubernetes production best practices filetype:pdf"},
        lambda url: not urlparse(url).path.lower().endswith(".pdf"),
    ),
    # Go 1.25 was released in August 2025, so any page about it breaks a 2023 bound
    "before": (
        "`before:` / `after:` in the query",
        {"query": '"Go 1.25" release notes before:2023-01-01'},
        lambda url: re.search(r"go-?1\.25", url) is not None,
    ),
    "allowed": (
        "`allowed_domains`",
        {"query": "sync.Pool victim cache", "allowed_domains": ["go.dev"]},
        lambda url: not on_host(url, "go.dev"),
    ),
    "blocked": (
        "`blocked_domains`",
        {"query": "Go 教程 goroutine", "blocked_domains": ["csdn.net"]},
        lambda url: on_host(url, "csdn.net"),
    ),
    # go.dev is the control: reachable, so the refusal must not name it
    "unreachable": (
        "`allowed_domains` with an unreachable host",
        {"query": "sync.Pool victim cache", "allowed_domains": ["go.dev"]},
        None,
    ),
}


def documented(skill_text: str) -> tuple[dict[str, str], list[str]]:
    """({first cell: effect}, unreachable hosts) as SKILL.md states them."""
    rows = {}
    for cells in LINT.table_rows(LINT.section(skill_text, SECTION)):
        effect = cells[1].strip("*") if len(cells) > 1 else ""
        if effect in EFFECTS:
            rows[cells[0]] = effect
    return rows, LINT.unreachable_hosts(skill_text)


def call_for(pid: str, unreachable: list[str]) -> dict:
    call = json.loads(json.dumps(PROBES[pid][1]))
    if pid == "unreachable":
        call["allowed_domains"] += unreachable
    return call


def parse_stream(raw: str) -> list[tuple[dict, str, bool]]:
    """Every WebSearch call in a stream-json transcript as (input, result text, is_error)."""
    calls, out = {}, []
    for line in raw.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        message = event.get("message") if isinstance(event, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("name") == "WebSearch":
                calls[block.get("id")] = block.get("input") or {}
            elif block.get("type") == "tool_result" and block.get("tool_use_id") in calls:
                body = block.get("content")
                if isinstance(body, list):
                    body = "\n".join(b.get("text", "") for b in body if isinstance(b, dict))
                out.append((calls[block["tool_use_id"]], str(body or ""), bool(block.get("is_error"))))
    return out


def result_urls(text: str) -> list[str]:
    """URLs from the `Links: [...]` array. The summary below it is prose the tool wrote."""
    m = re.search(r"^Links:\s*(?=\[)", text, re.MULTILINE)
    if not m:
        return []
    try:
        links, _ = json.JSONDecoder().raw_decode(text[m.end():])
    except ValueError:
        return []
    return [l["url"] for l in links if isinstance(l, dict) and l.get("url")]


def refused_hosts(text: str) -> set[str] | None:
    m = re.search(r"not accessible to our user agent:\s*\[([^\]]*)\]", text)
    return {h.lower() for h in re.findall(r"'([^']+)'", m.group(1))} if m else None


def judge(pid: str, raw: str, unreachable: list[str]) -> tuple[str | None, str]:
    """(observed effect or None if the probe measured nothing, evidence)."""
    want = call_for(pid, unreachable)
    limits = ("query", "allowed_domains", "blocked_domains")

    def same(got):
        return all(
            (sorted(got.get(k) or []) == sorted(want.get(k) or [])) if k != "query"
            else got.get(k) == want[k] for k in limits)

    made = [c for c in parse_stream(raw) if same(c[0])]
    if not made:
        return None, "the requested call is not in the recording"
    _, text, _ = made[0]
    refused = refused_hosts(text)
    if pid == "unreachable":
        urls = result_urls(text)
        if refused is None:
            if urls:
                return "enforced", f"not refused; {len(urls)} results: the listed hosts are reachable now"
            return None, f"neither refused nor any results: {text[:120]!r}"
        extra, gone = sorted(refused - set(unreachable)), sorted(set(unreachable) - refused)
        if extra or gone:
            return "changed", f"newly refused: {extra or 'none'}; reachable now: {gone or 'none'}"
        return "refused", f"{len(refused)} hosts, exactly the documented list"
    if refused is not None:
        return "refused", f"refused hosts: {sorted(refused)}"
    urls = result_urls(text)
    if not urls:
        return None, f"no results, so nothing was tested: {text[:120]!r}"
    broke = [u for u in urls if PROBES[pid][2](u)]
    if broke:
        return "not a filter", f"{len(broke)} of {len(urls)} results break it: " + " ".join(broke[:3])
    if set(PROBES[pid][1]) == {"query"}:
        return None, f"all {len(urls)} results fit, which ranking alone can do; try other queries"
    return "enforced", f"all {len(urls)} results respect it"


def report(streams: dict[str, str], skill_text: str) -> int:
    rows, unreachable = documented(skill_text)
    differs = unmeasured = 0
    for pid, (cell, _, _) in PROBES.items():
        expected = rows.get(cell)
        if pid in streams:
            observed, evidence = judge(pid, streams[pid], unreachable)
        else:
            observed, evidence = None, "no recording"
        if observed is None:
            unmeasured += 1
            verdict = "NOT MEASURED"
        elif observed != expected:
            differs += 1
            verdict = "DIFFERS"
        else:
            verdict = "matches"
        print(f"{verdict:12} {cell}: SKILL.md says {expected}, observed {observed} — {evidence}")
    print(f"{len(PROBES) - differs - unmeasured} match, {differs} differ, {unmeasured} not measured")
    return 1 if differs else 3 if unmeasured else 0


def run_probe(pid: str, call: dict, model: str, timeout: int) -> str:
    prompt = (
        "Call the WebSearch tool exactly once with exactly this JSON input, changing nothing:\n"
        f"{json.dumps(call, ensure_ascii=False)}\n"
        'If the tool requires a `mode`, add "mode": "standard". Do not retry. Then reply DONE.\n'
    )
    cmd = ["claude", "-p", "--model", model, "--permission-mode", "dontAsk", "--strict-mcp-config",
           "--setting-sources", "local", "--max-turns", "4", "--tools", "WebSearch",
           "--allowedTools", "WebSearch", "--output-format", "stream-json", "--verbose"]
    with tempfile.TemporaryDirectory(prefix="gs-probe-") as cwd:
        try:
            proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                                  timeout=timeout, cwd=cwd)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"HARNESS ERROR: {exc}\n"
    return proc.stdout + proc.stderr


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--list", action="store_true", help="print the calls and stop")
    what.add_argument("--run", action="store_true", help="make the calls with `claude -p`")
    what.add_argument("--judge", metavar="DIR", help="judge the <id>.jsonl files in DIR")
    ap.add_argument("--out", default="probe_out", help="where --run saves the streams")
    ap.add_argument("--model", default="haiku", help="only relays the call; the tool is measured")
    ap.add_argument("--timeout", type=int, default=180)
    args = ap.parse_args(argv)

    skill_text = LINT.SKILL_MD.read_text(encoding="utf-8")
    _, unreachable = documented(skill_text)
    calls = {pid: call_for(pid, unreachable) for pid in PROBES}
    if args.list:
        for pid, call in calls.items():
            print(f"{pid:12} {json.dumps(call, ensure_ascii=False)}")
        return 0
    if args.judge:
        found = {pid: Path(args.judge) / f"{pid}.jsonl" for pid in PROBES}
        return report({pid: f.read_text(encoding="utf-8") for pid, f in found.items() if f.exists()},
                      skill_text)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        raws = pool.map(lambda kv: run_probe(kv[0], kv[1], args.model, args.timeout), calls.items())
        streams = dict(zip(calls, raws))
    for pid, raw in streams.items():
        (out / f"{pid}.jsonl").write_text(raw, encoding="utf-8")
    if any("Not logged in" in raw for raw in streams.values()):
        print("Not logged in: Claude Code's sandbox hides the login. Run this in a plain terminal.")
    return report(streams, skill_text)


if __name__ == "__main__":
    sys.exit(main())
