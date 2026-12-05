#!/usr/bin/env python3
"""check_installed_skills.py — are the skills Claude Code loads the ones this repository ships?

go-verify-lead invokes other skills by name, and Claude Code loads them from
~/.claude/skills: copies that nothing keeps in step with the repository. On 2026-12-04,
17 of the 18 skills go-verify-lead routes to were older installed copies, so every fix made
in the repository was absent from real sessions — seen live as a generated test carrying a
rule unit-test had retired months earlier.

Usage: check_installed_skills.py [--repo-skills DIR] [--installed DIR] [--all | SKILL ...]
  default skills: every skill route.py can route to, plus go-verify-lead itself
  --all: every skill directory present in both places
Exit: 0 all identical · 1 at least one differs or is missing · 2 usage error, or the two
      directories are the same (comparing an installed copy with itself proves nothing)
"""
from __future__ import annotations

import argparse
import filecmp
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import route  # noqa: E402

IGNORED = {"__pycache__", ".pytest_cache", ".claude", ".DS_Store"}


def differences(a: Path, b: Path, rel: str = "") -> list[str]:
    """Relative paths that differ, exist on one side only, or differ in type."""
    out: list[str] = []
    names = ({p.name for p in a.iterdir()} | {p.name for p in b.iterdir()}) - IGNORED
    for name in sorted(names):
        pa, pb, r = a / name, b / name, f"{rel}{name}"
        if not pa.exists() or not pb.exists():
            out.append(f"{r} (only {'installed' if pb.exists() else 'repository'})")
        elif pa.is_dir() and pb.is_dir():
            out.extend(differences(pa, pb, r + "/"))
        elif pa.is_dir() != pb.is_dir() or not filecmp.cmp(pa, pb, shallow=False):
            out.append(r)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo-skills", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument("--installed", default=str(Path.home() / ".claude" / "skills"))
    ap.add_argument("--all", action="store_true")
    ap.add_argument("skills", nargs="*")
    args = ap.parse_args(argv)
    repo, inst = Path(args.repo_skills).resolve(), Path(args.installed).resolve()
    if not repo.is_dir():
        print(f"repository skills dir not found: {repo}", file=sys.stderr)
        return 2
    if repo == inst:
        print("the repository and installed dirs are the same place — run this from the repository "
              "copy, or pass --repo-skills", file=sys.stderr)
        return 2
    if args.all and args.skills:
        print("give --all or skill names, not both", file=sys.stderr)
        return 2
    if args.all:
        names = sorted(p.name for p in repo.iterdir() if (p / "SKILL.md").is_file() and (inst / p.name).is_dir())
    else:
        names = args.skills or sorted({r.skill for r in route.RULES} | {"go-verify-lead"})
    if not names:
        print("no skills to compare", file=sys.stderr)
        return 2

    bad = 0
    for name in names:
        src, dst = repo / name, inst / name
        if not (src / "SKILL.md").is_file():
            print(f"UNKNOWN  {name}: not a skill in {repo}")
            bad += 1
        elif not dst.is_dir():
            print(f"MISSING  {name}")
            bad += 1
        else:
            diff = differences(src, dst)
            if diff:
                bad += 1
                shown = ", ".join(diff[:3]) + (f", … (+{len(diff) - 3})" if len(diff) > 3 else "")
                print(f"DIFFERS  {name}: {len(diff)} path(s): {shown}")
            else:
                print(f"OK       {name}")
    if bad:
        print(f"{bad} of {len(names)} differ or are missing. Sync one with:\n"
              f"  rsync -a --delete --exclude __pycache__ --exclude .pytest_cache --exclude .claude "
              f"\"{repo}/<skill>/\" \"{inst}/<skill>/\"")
        return 1
    print(f"all {len(names)} skills installed and identical")
    return 0


if __name__ == "__main__":
    sys.exit(main())
