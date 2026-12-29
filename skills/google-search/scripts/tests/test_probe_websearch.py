"""Offline tests for probe_websearch.py.

`probe/*.jsonl` are real `WebSearch` results recorded on 2026-12-23 (Claude Code 2.1.356), with the
tool's prose summary removed. They are the measurement behind the table in SKILL.md, so judging
them must reproduce it. `--run` itself needs a logged-in CLI and is only exercised with a fake one.
"""
import importlib.util
import json
import os
import pathlib
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1]
RECORDED = pathlib.Path(__file__).resolve().parent / "probe"


def _load():
    spec = importlib.util.spec_from_file_location("gs_probe", SCRIPTS / "probe_websearch.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


P = _load()
SKILL = P.LINT.SKILL_MD.read_text(encoding="utf-8")
ROWS, UNREACHABLE = P.documented(SKILL)


def recorded(pid):
    return (RECORDED / f"{pid}.jsonl").read_text(encoding="utf-8")


def stream(call, text, is_error=False):
    use = {"type": "tool_use", "id": "t", "name": "WebSearch", "input": call}
    result = {"type": "tool_result", "tool_use_id": "t", "is_error": is_error, "content": text}
    return "\n".join(json.dumps({"message": {"content": [b]}}, ensure_ascii=False) for b in (use, result))


def links(*urls):
    return "Links: " + json.dumps([{"title": "x", "url": u} for u in urls]) + "\n\nsummary [1]"


def test_every_documented_row_has_a_probe_and_every_probe_a_row():
    assert set(ROWS) == {cell for cell, _, _ in P.PROBES.values()}
    assert set(ROWS.values()) == set(P.EFFECTS)


def test_the_recording_reproduces_the_documented_table(capsys):
    assert P.main(["--judge", str(RECORDED)]) == 0
    assert "7 match, 0 differ, 0 not measured" in capsys.readouterr().out


@pytest.mark.parametrize("pid,url", [
    ("site", "https://dev.mysql.com/doc/x"), ("minus-site", "https://go.dev/tour"),
    ("filetype", "https://platform9.com/media/x.pdf"), ("before", "https://go.dev/doc/go1.19"),
])
def test_results_that_all_fit_do_not_make_an_operator_a_filter(pid, url, capsys):
    """This used to read as "observed enforced", which is how the 2026-09-24 table came to call the
    operators filters. On 2026-12-29 all 9 results of a `site:go.dev` query were on the site, and a
    `-site:postgresql.org` query still returned a page from postgresql.org."""
    streams = {p: recorded(p) for p in P.PROBES}
    streams[pid] = stream(P.call_for(pid, UNREACHABLE), links(url))
    assert P.report(streams, SKILL) == 3
    out = capsys.readouterr().out
    assert "6 match, 0 differ, 1 not measured" in out and "ranking alone" in out


@pytest.mark.parametrize("pid,url", [
    ("allowed", "https://notgo.dev/x"), ("blocked", "https://blog.csdn.net/a"),
])
def test_a_parameter_that_stops_working_is_reported(pid, url):
    observed, _ = P.judge(pid, stream(P.call_for(pid, UNREACHABLE), links(url)), UNREACHABLE)
    assert observed == "not a filter" != ROWS[P.PROBES[pid][0]]


def refusal(hosts):
    return f"API Error: 400 The following domains are not accessible to our user agent: {hosts}. Read more"


def test_a_change_in_the_unreachable_list_names_the_hosts():
    hosts = [h for h in UNREACHABLE if h != "reuters.com"] + ["go.dev"]
    raw = stream(P.call_for("unreachable", UNREACHABLE), refusal(hosts), True)
    observed, evidence = P.judge("unreachable", raw, UNREACHABLE)
    assert observed == "changed"
    assert "newly refused: ['go.dev']" in evidence and "reachable now: ['reuters.com']" in evidence


@pytest.mark.parametrize("raw", [
    "", "HARNESS ERROR: no such file", '{"type":"result","result":"Not logged in"}',
    stream({"query": "something else"}, links("https://go.dev/x")),
    stream(P.call_for("allowed", UNREACHABLE), "Links: []"),
    stream(P.call_for("allowed", UNREACHABLE), "API Error: 529 overloaded", True),
], ids=["empty", "harness", "login", "other-call", "no-results", "server-error"])
def test_a_probe_that_measured_nothing_is_not_a_match(raw):
    """`all()` over an empty result list is true, so no results would otherwise read as enforced."""
    assert P.judge("allowed", raw, UNREACHABLE)[0] is None
    assert P.report({p: raw for p in P.PROBES}, SKILL) == 3


def test_run_makes_the_documented_calls_and_judges_the_streams(tmp_path, monkeypatch, capsys):
    """A fake `claude` answers each prompt with the recording of the call it was asked to make."""
    fake = tmp_path / "claude"
    fake.write_text(
        f"#!{sys.executable}\n"
        "import json, pathlib, sys\n"
        "assert '--allowedTools' in sys.argv and '--strict-mcp-config' in sys.argv\n"
        "want = json.loads(next(l for l in sys.stdin if l.startswith('{')))\n"
        f"for f in pathlib.Path({str(RECORDED)!r}).glob('*.jsonl'):\n"
        "    raw = f.read_text(encoding='utf-8')\n"
        "    got = json.loads(raw.splitlines()[0])['message']['content'][0]['input']\n"
        "    if {**want, 'mode': 'standard'} == got:\n"
        "        sys.stdout.write(raw)\n", encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    out = tmp_path / "out"
    assert P.main(["--run", "--out", str(out)]) == 0, capsys.readouterr().out
    assert sorted(f.stem for f in out.glob("*.jsonl")) == sorted(P.PROBES)
