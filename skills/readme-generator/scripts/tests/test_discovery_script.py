"""Behavioral tests for scripts/discover_readme_needs.sh.

Probe-script contract: most probes finding nothing is a NORMAL outcome, not an
error. The script must always run to completion, print a verdict section, and
exit 0 — regardless of how sparse the repository is.

Regression origin (2026-07-08 audit): the script shipped with `set -euo
pipefail` and unguarded `var=$(grep … | pipe)` assignments, which killed it
silently (exit 1, empty stderr, truncated TSV, no verdict section) on three
common repo shapes: a Makefile with no plain targets, a comment-only
`.env.example`, and a workflows dir containing only `.yaml` files. Same defect
class previously fixed in go-ci-workflow and go-makefile-writer discovery
scripts. These tests exercise the script against real fixture directories so
the crash class cannot silently return.

Uses stdlib only (subprocess/tempfile/unittest) — no new test dependencies.
"""

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parents[2]
SKILL_MD = SKILL_DIR / "SKILL.md"
SCRIPT = SKILL_DIR / "scripts" / "discover_readme_needs.sh"


def run_script(cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(SCRIPT)],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=60,
    )


class DiscoveryScriptBehavior(unittest.TestCase):
    """Run the script against fixture repos; it must never die mid-probe."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def assert_completes(self, proc: subprocess.CompletedProcess) -> None:
        self.assertEqual(
            proc.returncode, 0,
            f"script must exit 0 on sparse evidence; stderr={proc.stderr!r}",
        )
        self.assertIn(
            "=== discovery complete ===", proc.stdout,
            "completion marker missing — script died mid-probe (truncated TSV)",
        )
        self.assertRegex(
            proc.stdout, r"verdict\tstatus\t(READY|DEGRADED)",
            "verdict section missing — consumers cannot trust partial output",
        )

    def test_publishing_section_survives_malformed_manifests(self) -> None:
        """The publishing probe parses package.json, Cargo.toml and pyproject.toml. A broken
        manifest must cost that line, not the rest of the TSV or the verdict."""
        (self.repo / "package.json").write_text("{ not json")
        (self.repo / "Cargo.toml").write_text("[package\nname = ")
        (self.repo / "pyproject.toml").write_text("[project]\nname = \"x\"\nclassifiers = [\n")
        proc = run_script(self.repo)
        self.assert_completes(proc)
        self.assertIn("release\tgithub_releases_workflow\tfalse", proc.stdout)
        self.assertIn("publish\tsignal\tnone", proc.stdout)

    def test_publishing_markers_and_signals(self) -> None:
        (self.repo / "package.json").write_text(
            '{"name": "@acme/cli", "private": true, "bin": {"acme": "cli.js"}, "publishConfig": {"access": "public"}}')
        (self.repo / "cli.js").write_text("console.log(1)\n")
        wf = self.repo / ".github" / "workflows"
        wf.mkdir(parents=True)
        (wf / "release.yml").write_text("on: push\njobs:\n  r:\n    steps:\n      - run: npm publish\n"
                                        "      - uses: softprops/action-gh-release@v2\n")
        out = run_script(self.repo).stdout
        self.assertIn("publish\tnpm_name\t@acme/cli", out)
        self.assertIn("publish\tnpm_private\ttrue", out)
        self.assertIn("publish\tnpm_publish_config\ttrue", out)
        self.assertIn("publish\tsignal\tnpm-publish", out)
        self.assertIn("release\tgithub_releases_workflow\ttrue", out)

    def test_empty_dir_degrades_gracefully(self) -> None:
        proc = run_script(self.repo)
        self.assert_completes(proc)
        self.assertIn("verdict\tstatus\tDEGRADED", proc.stdout)
        self.assertIn("no build system detected", proc.stdout)

    def test_makefile_without_targets(self) -> None:
        """Empty Makefile: grep finds no targets — must not kill the script."""
        (self.repo / "Makefile").write_text("")
        (self.repo / "go.mod").write_text("module example.com/x\n\ngo 1.22\n")
        proc = run_script(self.repo)
        self.assert_completes(proc)
        self.assertIn("build\tmakefile\ttrue", proc.stdout)
        self.assertIn("build\tmake_targets\tnone", proc.stdout)

    def test_make_targets_in_every_spelling(self) -> None:
        """Every name `make` accepts, and nothing else that happens to hold a colon.
        lint_readme.py checks `make <target>` against this list, so a missed name turns a
        correct README into a Critical finding."""
        (self.repo / "Makefile").write_text(
            "VERSION := 1.2\n"
            "IMAGE = registry:5000/app\n"
            "TEST_TARGETS := test-short test-race\n"
            "$(info Building version: $(VERSION))\n"
            'ifeq "$(VERSION):x" "1:x"\nendif\n'
            ".PHONY: build test-e2e never-defined\n"
            "build test-e2e: dep ## Build: fast\n\t@echo note: x\n"
            "dep k8s-apply : \n\t@echo x\n"
            "lint.fix docs/api \\\n  last:\n\t@echo x\n"
            "clean::\n\t@echo 1\nclean::\n\t@echo 2\n"
            "check: ; go test ./...\n"
            "test-short: ARGS = -short\n"
            "test-race: ARGS = -race\n"
            "$(TEST_TARGETS):\n\tgo test $(ARGS) ./...\n"
            "%.pb.go: %.proto\n\tprotoc $<\n"
            "define HELP\nUsage: make build\nendef\n")
        proc = run_script(self.repo)
        self.assert_completes(proc)
        self.assertIn(
            "build\tmake_targets\tbuild,test-e2e,dep,k8s-apply,lint.fix,docs/api,last,clean,"
            "check,test-short,test-race\n", proc.stdout)

    def make_lines(self) -> dict:
        proc = run_script(self.repo)
        self.assert_completes(proc)
        return dict(re.findall(r"build\t(make\w*)\t(.*)", proc.stdout))

    def test_makefile_names_includes_and_pattern_rules(self) -> None:
        """`make` reads GNUmakefile before makefile before Makefile, and what they include."""
        (self.repo / "mk").mkdir()
        (self.repo / "mk" / "api.mk").write_text("run-api:\n\t@true\nbuild-%:\n\tgo build ./cmd/$*\n")
        for name in ("Makefile", "makefile", "GNUmakefile"):
            with self.subTest(name=name):
                (self.repo / name).write_text("include mk/*.mk\ntest: ## run: all tests\n\tgo test ./...\n")
                self.assertEqual({"makefile": "true", "make_files": f"{name},mk/api.mk",
                                  "make_targets": "run-api,test", "make_patterns": "build-%"}, self.make_lines())
                (self.repo / name).unlink()
        self.assertEqual({"makefile": "false"}, self.make_lines())

    def test_what_a_makefile_may_define_besides_is_named(self) -> None:
        (self.repo / "Makefile").write_text("-include common.mk\n-include .env\ntest:\n\t@true\n")
        lines = self.make_lines()
        self.assertEqual("test", lines["make_targets"])
        self.assertEqual("Makefile includes common.mk, which is not in the repository", lines["make_unresolved"])

    def test_a_makefile_alone_is_a_build_system(self) -> None:
        for name in ("GNUmakefile", "makefile"):
            with self.subTest(name=name):
                (self.repo / name).write_text("build:\n\t@true\n")
                self.assertNotIn("no build system detected", run_script(self.repo).stdout)
                (self.repo / name).unlink()

    def test_compose_file_names(self) -> None:
        self.assertIn("build\tdocker_compose\tfalse\n", run_script(self.repo).stdout)
        for name in ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml"):
            with self.subTest(name=name):
                (self.repo / name).write_text("services: {}\n")
                out = run_script(self.repo).stdout
                self.assertIn("build\tdocker_compose\ttrue\n", out)
                self.assertIn("project_type\thas_deploy_surface\ttrue\n", out)
                (self.repo / name).unlink()

    def test_env_templates_are_read_and_real_env_files_are_not(self) -> None:
        templates = [".env.dist", ".env.template", "example.env"]
        for name in templates:
            (self.repo / name).write_text(f"FROM_{name.strip('.').replace('.', '_').upper()}=1\n")
        (self.repo / ".env.template").write_text("PORT=1\n#LOG_LEVEL=info\n# default = none\n# see PATH for x=y\n")
        for name in (".env", ".env.local", ".env.production", ".envrc"):
            (self.repo / name).write_text("SECRET=1\n")
        out = run_script(self.repo).stdout
        self.assertEqual(templates, re.findall(r"config\tenv_file\t(.*)", out))
        self.assertIn("config\tenv_vars\tFROM_ENV_DIST,PORT,LOG_LEVEL,FROM_EXAMPLE_ENV\n", out)

    def test_an_env_file_is_not_opened_by_another_way(self) -> None:
        """2026-12-29: these includes opened the real .env, and the rule put the value of API_KEY
        into make_targets, from a script that runs without a question."""
        rule = "$(API_KEY):\n\t@true\ntest:\n\t@true\n"
        for label, include, links in (
            ("glob", ".e*", {}), ("wildcard", "$(wildcard .*)", {}), ("computed", "$(shell pwd)/.e*", {}),
            ("link to it", "config.mk", {"config.mk": ".env"}), ("it is a link", ".e*", {".env": "dev-values"}),
            ("another case", ".ENV", {}), ("another name", "secrets.env.local", {"secrets.env.local": ".env"}),
        ):
            with self.subTest(way=label), tempfile.TemporaryDirectory() as tmp:
                repo = Path(tmp)
                (repo / ("dev-values" if ".env" in links else ".env")).write_text("API_KEY=not-a-real-secret\n")
                for name, target in links.items():
                    (repo / name).symlink_to(target)
                (repo / "Makefile").write_text(f"-include {include}\n{rule}")
                proc = run_script(repo)
                self.assert_completes(proc)
                self.assertNotIn("not-a-real-secret", proc.stdout + proc.stderr)
                self.assertIn("build\tmake_files\tMakefile\n", proc.stdout)
                self.assertIn("build\tmake_targets\ttest\n", proc.stdout)

    def test_a_module_of_the_repo_does_not_replace_the_standard_library(self) -> None:
        """Discovery is pre-approved because it runs nothing from the repo. `python3 -` puts
        the current directory first on the import path, so a json.py there was run."""
        for name in ("json.py", "re.py", "pathlib.py"):
            (self.repo / name).write_text("open('RAN', 'w').close()\n")
        (self.repo / "package.json").write_text('{"name": "x", "bin": "cli.js"}')
        self.assertIn("entrypoint\tnode_bin\tx\n", run_script(self.repo).stdout)
        self.assertFalse((self.repo / "RAN").exists())

    def test_env_names_in_every_spelling(self) -> None:
        (self.repo / ".env.example").write_text(
            "# a comment\nS3_BUCKET=\nOAUTH2_CLIENT_ID = x\nexport HTTP_PORT=8080\nlog_level=info\n")
        (self.repo / ".env.sample").write_text("REDIS_URL=\nHTTP_PORT=9090\n")
        proc = run_script(self.repo)
        self.assert_completes(proc)
        self.assertIn(
            "config\tenv_vars\tS3_BUCKET,OAUTH2_CLIENT_ID,HTTP_PORT,log_level,REDIS_URL\n",
            proc.stdout)

    def test_lists_the_linter_reads_are_never_cut(self) -> None:
        """lint_readme.py calls a target, variable or workflow missing from these lists
        fabricated, so a shortened list is a wrong one."""
        names = [a + b for a in "abcdefgh" for b in "abcdefgh"]   # no digits: length only
        targets = [f"step-{n}" for n in names]
        variables = [f"SETTING_{n.upper()}" for n in names]
        workflows = [f"job-{n}.yml" for n in names]
        (self.repo / "Makefile").write_text("".join(f"{t}:\n\t@true\n" for t in targets))
        (self.repo / ".env.example").write_text("".join(f"{v}=x\n" for v in variables))
        wf = self.repo / ".github" / "workflows"
        wf.mkdir(parents=True)
        for name in workflows:
            (wf / name).write_text("name: x\n")
        out = run_script(self.repo).stdout
        for label, expected, found in (
            ("targets", targets, re.search(r"make_targets\t(.*)", out).group(1).split(",")),
            ("variables", variables, re.search(r"env_vars\t(.*)", out).group(1).split(",")),
            ("workflows", workflows, re.findall(r"workflow_file\t\.github/workflows/(.*)", out)),
        ):
            with self.subTest(list=label):
                self.assertEqual(expected, found)

    def test_every_executable_script_is_listed(self) -> None:
        names = [f"scripts/{n}.sh" for n in ("build", "deploy", "lint", "release", "seed")]
        (self.repo / "scripts").mkdir()
        for name in names:
            (self.repo / name).write_text("#!/bin/sh\n")
            (self.repo / name).chmod(0o755)
        self.assertEqual(
            names, re.findall(r"entrypoint\texec_script\t(\S+)", run_script(self.repo).stdout))

    def test_test_files_are_counted_not_capped(self) -> None:
        (self.repo / "go.mod").write_text("module example.com/x\n\ngo 1.22\n")
        for i in range(60):
            (self.repo / f"a{i}_test.go").write_text("package x\n")
        self.assertIn("quality\ttest_files\t60\n", run_script(self.repo).stdout)

    def test_env_example_with_only_comments(self) -> None:
        """Comment-only .env.example: zero variable matches — must not crash."""
        (self.repo / ".env.example").write_text("# no vars here yet\n")
        (self.repo / "go.mod").write_text("module example.com/x\n\ngo 1.22\n")
        proc = run_script(self.repo)
        self.assert_completes(proc)
        self.assertIn("config\tenv_example\ttrue", proc.stdout)
        self.assertIn("config\tenv_vars\tnone", proc.stdout)

    def test_workflows_with_only_yaml_extension(self) -> None:
        """.yaml-only workflows dir: the old ls-glob probe crashed; find must list them."""
        wf = self.repo / ".github" / "workflows"
        wf.mkdir(parents=True)
        (wf / "ci.yaml").write_text("name: ci\n")
        (self.repo / "go.mod").write_text("module example.com/x\n\ngo 1.22\n")
        proc = run_script(self.repo)
        self.assert_completes(proc)
        self.assertIn("ci\tgithub_actions\ttrue", proc.stdout)
        self.assertIn("ci\tworkflow_file\t.github/workflows/ci.yaml", proc.stdout)

    def test_go_service_detected_ready(self) -> None:
        (self.repo / "cmd" / "app").mkdir(parents=True)
        (self.repo / "cmd" / "app" / "main.go").write_text("package main\n")
        (self.repo / "internal").mkdir()
        (self.repo / "go.mod").write_text("module example.com/x\n\ngo 1.22\n")
        (self.repo / "Makefile").write_text("build:\n\tgo build ./...\n\ntest:\n\tgo test ./...\n")
        proc = run_script(self.repo)
        self.assert_completes(proc)
        self.assertIn("project_type\tdetected\tservice", proc.stdout)
        self.assertIn("verdict\tstatus\tREADY", proc.stdout)
        self.assertIn("language\tgo\t1.22", proc.stdout)
        self.assertIn("build\tmake_targets\tbuild,test", proc.stdout)

    def test_gpl_license_detected(self) -> None:
        """First line of GPL has no contiguous 'GPL' substring — spelled-out form must match."""
        (self.repo / "LICENSE").write_text("GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n")
        (self.repo / "go.mod").write_text("module example.com/x\n\ngo 1.22\n")
        proc = run_script(self.repo)
        self.assert_completes(proc)
        self.assertIn("community\tlicense_type\tGPL", proc.stdout)

    def test_tsv_key_spelling(self) -> None:
        """The codecov key was once misspelled 'codeov' in the true-branch only."""
        (self.repo / ".codecov.yml").write_text("coverage: {}\n")
        (self.repo / "go.mod").write_text("module example.com/x\n\ngo 1.22\n")
        proc = run_script(self.repo)
        self.assert_completes(proc)
        self.assertIn("quality\tcodecov\ttrue", proc.stdout)
        self.assertNotIn("codeov\t", proc.stdout)


class RoutingRegressions(unittest.TestCase):
    """Repo shapes the router got wrong before the 2026-07-28 audit.

    Every case here was reproduced against the old script first: Rust and Python
    repos fell through to `unknown`/DEGRADED because only Go and Node signals were
    consulted; `has_packages` was computed and never read; a root-level `main.go`
    routed to `library`; a `cmd/` directory with no `main.go` asserted `service`;
    and `package.json` was classified by grepping raw text for `"bin"`.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def write(self, rel: str, body: str = "") -> Path:
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
        return p

    def detected(self) -> str:
        proc = run_script(self.repo)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        m = re.search(r"project_type\tdetected\t(\S+)", proc.stdout)
        self.assertIsNotNone(m, f"no project_type line in output:\n{proc.stdout}")
        return m.group(1)

    def blockers(self) -> list:
        """The reasons on the `lightweight_blocked_by` line; [] when there is none."""
        m = re.search(r"project_type\tlightweight_blocked_by\t(.*)", run_script(self.repo).stdout)
        return [b.strip() for b in m.group(1).split(";") if b.strip()] if m else []

    def entrypoint_count(self) -> int:
        proc = run_script(self.repo)
        m = re.search(r"entrypoint\tcount\t(\d+)", proc.stdout)
        self.assertIsNotNone(m, f"no entrypoint count in output:\n{proc.stdout}")
        return int(m.group(1))

    # ── Rust ────────────────────────────────────────────────────
    def test_rust_binary_is_cli(self) -> None:
        self.write("Cargo.toml", '[package]\nname = "tool"\nversion = "0.1.0"\n')
        self.write("src/main.rs", "fn main() {}\n")
        self.assertEqual(self.detected(), "cli")

    def test_rust_library_is_library(self) -> None:
        self.write("Cargo.toml", '[package]\nname = "lib"\nversion = "0.1.0"\n')
        self.write("src/lib.rs", "pub fn f() {}\n")
        self.assertEqual(self.detected(), "library")

    def test_rust_workspace_is_monorepo(self) -> None:
        self.write("Cargo.toml", '[workspace]\nmembers = ["crates/a"]\n')
        self.write("crates/a/Cargo.toml", '[package]\nname = "a"\n')
        self.assertEqual(self.detected(), "monorepo")

    # ── Python ──────────────────────────────────────────────────
    def test_python_package_is_library(self) -> None:
        self.write("pyproject.toml", '[project]\nname = "pkg"\nrequires-python = ">=3.11"\n')
        self.assertEqual(self.detected(), "library")

    def test_python_console_script_is_cli(self) -> None:
        self.write("pyproject.toml",
                   '[project]\nname = "pkg"\n\n[project.scripts]\npkg = "pkg.__main__:main"\n')
        self.assertEqual(self.detected(), "cli")

    def test_django_style_is_service(self) -> None:
        self.write("pyproject.toml", '[project]\nname = "site"\n')
        self.write("manage.py", "#!/usr/bin/env python\n")
        self.assertEqual(self.detected(), "service")

    # ── Monorepo via packages/ only ─────────────────────────────
    def test_packages_only_monorepo(self) -> None:
        """`has_packages` was assigned and never read — packages/-only repos
        fell through to the single-module heuristics."""
        self.write("package.json", '{"name": "root", "private": true}')
        self.write("packages/core/package.json", '{"name": "core", "main": "index.js"}')
        self.write("packages/cli/package.json", '{"name": "cli", "bin": {"cli": "./b.js"}}')
        self.assertEqual(self.detected(), "monorepo")
        self.assertGreaterEqual(self.entrypoint_count(), 2,
                                "monorepo entrypoints live in the modules, not the root")

    def test_npm_workspaces_is_monorepo(self) -> None:
        self.write("package.json", '{"name": "root", "workspaces": ["libs/*"]}')
        self.write("libs/a/package.json", '{"name": "a", "main": "i.js"}')
        self.assertEqual(self.detected(), "monorepo")

    def test_single_packages_subdir_is_not_monorepo(self) -> None:
        """One directory under packages/ is a layout choice, not a workspace."""
        self.write("go.mod", "module example.com/x\n\ngo 1.22\n")
        self.write("main.go", "package main\n")
        self.write("packages/only/thing.go", "package only\n")
        self.assertNotEqual(self.detected(), "monorepo")

    # ── Go entrypoint shapes ────────────────────────────────────
    def test_root_main_go_is_binary_not_library(self) -> None:
        self.write("go.mod", "module example.com/tool\n\ngo 1.22\n")
        self.write("main.go", "package main\n\nfunc main() {}\n")
        self.assertEqual(self.detected(), "cli")

    def test_root_main_go_with_internal_is_service(self) -> None:
        self.write("go.mod", "module example.com/svc\n\ngo 1.22\n")
        self.write("main.go", "package main\n\nfunc main() {}\n")
        self.write("internal/handler/h.go", "package handler\n")
        self.assertEqual(self.detected(), "service")

    def test_cmd_dir_without_main_go_is_not_service(self) -> None:
        """An empty/placeholder cmd/ used to assert `service` with no entrypoint."""
        self.write("go.mod", "module example.com/x\n\ngo 1.22\n")
        (self.repo / "cmd").mkdir()
        self.assertNotEqual(self.detected(), "service")
        self.assertEqual(self.entrypoint_count(), 0)

    def test_cobra_command_packages_are_not_modules(self) -> None:
        """Cobra keeps each subcommand in its own package under cmd/, without a main.go."""
        self.write("go.mod", "module example.com/tool\n\ngo 1.22\n")
        self.write("main.go", "package main\n\nfunc main() {}\n")
        self.write("cmd/root/root.go", "package root\n")
        self.write("cmd/version/version.go", "package version\n")
        self.assertEqual(self.detected(), "cli")

    def test_two_programs_in_one_module_follow_the_single_module_rule(self) -> None:
        self.write("go.mod", "module example.com/orders\n\ngo 1.22\n")
        self.write("cmd/api/main.go", "package main\n\nfunc main() {}\n")
        self.write("cmd/worker/main.go", "package main\n\nfunc main() {}\n")
        self.assertEqual(self.detected(), "cli")
        self.write("internal/order/order.go", "package order\n")
        self.assertEqual(self.detected(), "service")
        self.write("cmd/worker/go.mod", "module example.com/orders/cmd/worker\n\ngo 1.22\n")
        self.assertEqual(self.detected(), "service", "one module of its own is not a workspace")

    def test_go_work_with_several_modules_is_a_monorepo(self) -> None:
        self.write("go.work", "go 1.22\n\nuse (\n\t./api\n\t./worker\n)\n")
        for name in ("api", "worker"):
            self.write(f"{name}/go.mod", f"module example.com/{name}\n\ngo 1.22\n")
            self.write(f"{name}/cmd/{name}/main.go", "package main\n\nfunc main() {}\n")
        self.assertEqual(self.detected(), "monorepo")

    def test_go_modules_side_by_side_are_a_monorepo(self) -> None:
        """2026-12-29: services/a and services/b, each with a go.mod, were called a CLI."""
        for name in ("a", "b"):
            self.write(f"services/{name}/go.mod", f"module example.com/{name}\n\ngo 1.22\n")
            self.write(f"services/{name}/main.go", "package main\n\nfunc main() {}\n")
        out = run_script(self.repo).stdout
        self.assertIn("project_type\tdetected\tmonorepo\n", out)
        self.assertIn("entrypoint\tmodule\tservices/a\n", out)
        self.assertIn("verdict\tstatus\tREADY\n", out)

    def test_helper_modules_are_not_a_monorepo(self) -> None:
        self.write("go.mod", "module example.com/x\n\ngo 1.22\n")
        self.write("main.go", "package main\n\nfunc main() {}\n")
        for name in ("tools", "examples/basic"):
            self.write(f"{name}/go.mod", "module helper\n\ngo 1.22\n")
        self.assertEqual(self.detected(), "cli")
        for name in ("go.mod", "main.go"):
            (self.repo / name).unlink()
        self.write("svc/go.mod", "module example.com/svc\n\ngo 1.22\n")
        self.write("svc/main.go", "package main\n\nfunc main() {}\n")
        self.assertEqual(self.detected(), "cli", "one program and its helpers")

    def test_go_library_has_package_entrypoint(self) -> None:
        self.write("go.mod", "module example.com/lib\n\ngo 1.22\n")
        self.write("pkg/validate/v.go", "package validate\n")
        self.assertEqual(self.detected(), "library")
        self.assertGreaterEqual(self.entrypoint_count(), 1)

    # ── package.json parsed, not grepped ────────────────────────
    def test_package_json_bin_object_is_cli(self) -> None:
        self.write("package.json", '{"name": "t", "bin": {"t": "./cli.js"}}')
        self.assertEqual(self.detected(), "cli")
        self.write("package.json", '{"name": "t", "bin": {"t": "./cli.js"}, '
                                   '"scripts": {"start": "node cli.js"}, "dependencies": {"express": "4"}}')
        self.assertEqual(self.detected(), "cli")

    def test_package_json_dependency_named_bin_is_not_cli(self) -> None:
        """grep '\"bin\"' matched dependency names and nested config blocks."""
        self.write("package.json",
                   '{"name": "t", "main": "index.js", "dependencies": {"bin-links": "^1.0.0"}}')
        self.assertEqual(self.detected(), "library")

    def test_package_json_directories_bin_is_not_cli(self) -> None:
        self.write("package.json",
                   '{"name": "t", "exports": "./i.js", "directories": {"bin": "./scripts"}}')
        self.assertEqual(self.detected(), "library")

    # ── Programs that run as a server ───────────────────────────
    def test_node_server_is_a_service_even_with_main(self) -> None:
        """`npm init` writes "main" into every package.json, so the field says nothing
        about who uses the package. A start script or a server framework does."""
        for label, fields in {
            "start script": {"scripts": {"start": "node server.js"}},
            "framework": {"dependencies": {"express": "^4.19.0"}},
        }.items():
            with self.subTest(evidence=label):
                self.write("package.json", json.dumps({"name": "s", "main": "server.js", **fields}))
                self.assertEqual(self.detected(), "service")
                self.assertEqual(self.blockers(), [], "a service has no public surface")

    def test_node_library_is_not_taken_for_a_server(self) -> None:
        demo = {"scripts": {"start": "node demo.js"}}
        for label, fields in {
            "main alone": {},
            "framework only in its tests": {"devDependencies": {"express": "^4.19.0"}},
            "middleware": {"peerDependencies": {"express": "^4.19.0"}},
            "exports and a demo": {"exports": "./index.js", **demo},
            "module and a demo": {"module": "index.mjs", **demo},
            "types and a demo": {"types": "index.d.ts", **demo},
            "typings and a demo": {"typings": "index.d.ts", **demo},
        }.items():
            with self.subTest(evidence=label):
                self.write("package.json", json.dumps({"name": "l", "main": "index.js", **fields}))
                self.assertEqual(self.detected(), "library")

    def test_rust_binary_with_a_server_framework_is_a_service(self) -> None:
        self.write("src/main.rs", "fn main() {}\n")
        for spelling in ('[dependencies]\naxum = "0.7"\n',
                         "[dependencies]\naxum.workspace = true\n",
                         '[dependencies.axum]\nversion = "0.7"\n'):
            with self.subTest(spelling=spelling):
                self.write("Cargo.toml", f'[package]\nname = "s"\n\n{spelling}')
                self.assertEqual(self.detected(), "service")

    def test_rust_cli_is_not_taken_for_a_server(self) -> None:
        self.write("src/main.rs", "fn main() {}\n")
        for spelling in ('[dependencies]\nclap = "4"\n\n[dev-dependencies]\naxum = "0.7"\n',
                         '[build-dependencies]\ntonic = "0.12"\n',
                         '[dependencies]\naxum-core = "0.4"\n'):
            with self.subTest(spelling=spelling):
                self.write("Cargo.toml", f'[package]\nname = "t"\n\n{spelling}')
                self.assertEqual(self.detected(), "cli")

    def test_rust_library_for_a_server_framework_stays_a_library(self) -> None:
        self.write("Cargo.toml", '[package]\nname = "l"\n\n[dependencies]\naxum = "0.7"\n')
        self.write("src/lib.rs", "pub fn f() {}\n")
        self.assertEqual(self.detected(), "library")

    def test_malformed_package_json_does_not_crash(self) -> None:
        self.write("package.json", "{ not json ")
        proc = run_script(self.repo)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("=== discovery complete ===", proc.stdout)

    # ── CI / license probes ─────────────────────────────────────
    def test_empty_workflows_dir_is_not_github_actions(self) -> None:
        """A CI badge needs a workflow file, not just the directory."""
        (self.repo / ".github" / "workflows").mkdir(parents=True)
        self.write("go.mod", "module example.com/x\n\ngo 1.22\n")
        self.write("main.go", "package main\n")
        proc = run_script(self.repo)
        self.assertIn("ci\tgithub_actions\tfalse", proc.stdout)
        self.assertIn("workflows dir exists but contains no workflow file", proc.stdout)

    def test_license_md_gets_a_license_type(self) -> None:
        """LICENSE.md was reported present but never classified."""
        self.write("LICENSE.md", "MIT License\n\nCopyright (c) 2026\n")
        self.write("go.mod", "module example.com/x\n\ngo 1.22\n")
        self.write("main.go", "package main\n")
        proc = run_script(self.repo)
        self.assertIn("community\tlicense_file\tLICENSE.md", proc.stdout)
        self.assertIn("community\tlicense_type\tMIT", proc.stdout)

    # ── Entrypoint gate ─────────────────────────────────────────
    def test_no_entrypoint_blocks_the_verdict(self) -> None:
        """SKILL.md §Evidence Completeness Gate requires an entrypoint; the
        verdict only checked project type and build system, so the gate could
        never actually fire."""
        self.write("Makefile", "build:\n\techo hi\n")
        proc = run_script(self.repo)
        self.assertIn("entrypoint\tcount\t0", proc.stdout)
        self.assertIn("verdict\tstatus\tDEGRADED", proc.stdout)
        self.assertIn("no entrypoint identified", proc.stdout)

    def test_unknown_type_is_never_promoted_to_lightweight(self) -> None:
        """Lightweight is a presentation mode for a project we classified. Promoting an
        unclassifiable repo would hand the linter a required-section list for a type
        nobody established — and it made the "unknown" branch untestable."""
        self.write("notes.txt", "nothing a manifest can classify\n")
        proc = run_script(self.repo)
        self.assertIn("project_type\tdetected\tunknown", proc.stdout)
        self.assertIn("project_type\teffective\tunknown", proc.stdout)

    def test_public_go_library_is_never_auto_promoted(self) -> None:
        """The reported failure: `go.mod` + `pkg/`, no CI, few directories — a public Go
        SDK — was silently downgraded to lightweight and lost Installation and API.
        Absence of CI is not evidence of absence of users."""
        self.write("go.mod", "module github.com/acme/sdk\n\ngo 1.22\n")
        self.write("pkg/client.go", "package pkg\n\nfunc New() {}\n")
        proc = run_script(self.repo)
        self.assertIn("project_type\tdetected\tlibrary", proc.stdout)
        self.assertIn("project_type\teffective\tlibrary", proc.stdout)
        self.assertIn("project_type\tlightweight_eligible\tfalse", proc.stdout)
        self.assertIn("public distribution surface", proc.stdout)

    def test_discovery_never_promotes_on_its_own(self) -> None:
        """Whether the audience is internal is a judgement no probe can make; every other
        lightweight trigger is mechanical. The script reports eligibility;
        the Audience Gate decides and records it with `--type=lightweight`."""
        self.write("go.mod", "module example.com/x\n\ngo 1.22\n")
        self.write("main.go", "package main\n")
        proc = run_script(self.repo)
        self.assertIn("project_type\tlightweight_eligible\ttrue", proc.stdout)
        self.assertIn("project_type\teffective\tcli", proc.stdout,
                      "eligible is not the same as promoted")

    def test_blockers_are_named_individually(self) -> None:
        self.write("go.mod", "module example.com/x\n\ngo 1.22\n")
        self.write("main.go", "package main\n")
        self.write(".github/workflows/ci.yml", "name: ci\n")
        self.write("Dockerfile", "FROM scratch\n")
        proc = run_script(self.repo)
        self.assertIn("CI present", proc.stdout)
        self.assertIn("deployment surface", proc.stdout)

    def test_monorepo_and_directory_count_are_separate_blockers(self) -> None:
        """The reason goes to the user, so a workspace with one directory must not be told
        that it has five."""
        self.write("go.work", "go 1.22\n\nuse ./apps/svc\n")
        self.write("apps/svc/go.mod", "module svc\n\ngo 1.22\n")
        self.write("apps/svc/main.go", "package main\n")
        self.assertEqual(self.blockers(), ["monorepo"])
        for name in ("docs", "scripts", "tools", "assets"):
            (self.repo / name).mkdir()
        self.assertEqual(self.blockers(), ["monorepo", "5+ top-level dirs"])

    def test_directory_count_alone_blocks(self) -> None:
        self.write("go.mod", "module example.com/x\n\ngo 1.22\n")
        self.write("main.go", "package main\n")
        for name in ("docs", "scripts", "tools", "assets"):
            (self.repo / name).mkdir()
        self.assertEqual(self.blockers(), [], "four directories are fewer than five")
        (self.repo / "examples").mkdir()
        self.assertEqual(self.blockers(), ["5+ top-level dirs"])

    def test_small_repo_with_ci_is_not_eligible(self) -> None:
        self.write("go.mod", "module example.com/x\n\ngo 1.22\n")
        self.write("main.go", "package main\n")
        self.write(".github/workflows/ci.yml", "name: ci\n")
        proc = run_script(self.repo)
        self.assertIn("project_type\tlightweight_eligible\tfalse", proc.stdout)

    def test_small_repo_with_deploy_surface_is_not_eligible(self) -> None:
        self.write("go.mod", "module example.com/x\n\ngo 1.22\n")
        self.write("main.go", "package main\n")
        self.write("Dockerfile", "FROM scratch\n")
        proc = run_script(self.repo)
        self.assertIn("project_type\tlightweight_eligible\tfalse", proc.stdout)

    def test_published_package_is_not_eligible(self) -> None:
        """A package declaring `bin` has external consumers; its README is a homepage."""
        self.write("package.json", '{"name": "t", "bin": {"t": "./cli.js"}}')
        self.write("cli.js", "#!/usr/bin/env node\n")
        proc = run_script(self.repo)
        self.assertIn("project_type\thas_public_surface\ttrue", proc.stdout)
        self.assertIn("project_type\tlightweight_eligible\tfalse", proc.stdout)

    def test_verdict_reports_the_effective_type(self) -> None:
        """The verdict line is what consumers read, so it carries `effective`. Since the
        script no longer promotes, effective equals detected — the field still exists
        because `--type=` writes into it, keeping one value everything downstream reads."""
        self.write("go.mod", "module example.com/x\n\ngo 1.22\n")
        self.write("main.go", "package main\n")
        proc = run_script(self.repo)
        self.assertIn("verdict\tproject_type\tcli", proc.stdout)
        self.assertIn("verdict\tbase_type\tcli", proc.stdout)

    def test_cargo_workspace_with_crates_reaches_ready(self) -> None:
        """Routing said monorepo; the entrypoint scan walked only apps/, packages/,
        services/, so a crates/* workspace degraded on its own correct classification."""
        self.write("Cargo.toml", '[workspace]\nmembers = ["crates/*"]\n')
        self.write("crates/core/Cargo.toml", '[package]\nname = "core"\n')
        self.write("crates/core/src/lib.rs", "pub fn f() {}\n")
        self.write("crates/cli/Cargo.toml", '[package]\nname = "cli"\n')
        self.write("crates/cli/src/main.rs", "fn main() {}\n")
        proc = run_script(self.repo)
        self.assertIn("project_type\tdetected\tmonorepo", proc.stdout)
        self.assertIn("entrypoint\tmodule\tcrates/core", proc.stdout)
        self.assertIn("entrypoint\tmodule\tcrates/cli", proc.stdout)
        self.assertIn("verdict\tstatus\tREADY", proc.stdout)

    def test_go_workspace_root_counts_as_build_system(self) -> None:
        self.write("go.work", "go 1.22\n\nuse ./apps/svc\n")
        self.write("apps/svc/go.mod", "module svc\n\ngo 1.22\n")
        self.write("apps/svc/main.go", "package main\n")
        proc = run_script(self.repo)
        self.assertIn("verdict\tstatus\tREADY", proc.stdout)


class DiscoveryScriptContract(unittest.TestCase):
    """Static guards: keep the probe-script robustness rules from regressing."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.script_text = SCRIPT.read_text()

    def test_no_errexit_or_pipefail(self) -> None:
        """Probe scripts must not use errexit/pipefail: empty probe results are
        normal outcomes. Checks executable `set` lines only, so comments
        discussing the rule do not trip the assertion."""
        set_lines = [
            line.strip()
            for line in self.script_text.splitlines()
            if line.strip().startswith("set ")
        ]
        self.assertTrue(set_lines, "expected at least `set -u`")
        for line in set_lines:
            code = line.split("#", 1)[0]
            self.assertNotRegex(
                code, r"-\w*e|errexit|pipefail",
                f"errexit/pipefail found in probe script: {line!r} — "
                "empty probes would kill the script mid-TSV",
            )

    def test_set_u_present(self) -> None:
        self.assertRegex(self.script_text, r"(?m)^set -u\s*$")

    def test_explicit_exit_zero(self) -> None:
        last_line = self.script_text.rstrip().splitlines()[-1].strip()
        self.assertEqual(
            "exit 0", last_line,
            "probe script must end with explicit `exit 0` so a trailing failed "
            "probe cannot set a non-zero exit status",
        )


class TestRoutingSync(unittest.TestCase):
    """Project-type routing exists in two places (SKILL.md prose + bash logic).
    Guard against one-sided edits — the drift twin of the security-review
    suppression-rules incident."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.script_text = SCRIPT.read_text()
        cls.skill_text = SKILL_MD.read_text()

    # Each workspace signal in SKILL.md's rule table: the variable or file that the script
    # tests for it, and the smallest repository that shows it.
    WORKSPACE_SIGNALS = {
        "go.work": ("has_go_work", {"go.work": "go 1.22\n"}),
        "workspaces": ("node_workspaces",
                       {"package.json": '{"name": "r", "workspaces": ["libs/*"]}'}),
        "pnpm-workspace.yaml": ("pnpm-workspace.yaml",
                                {"pnpm-workspace.yaml": "packages: [libs/*]\n"}),
        "lerna.json": ("lerna.json", {"lerna.json": "{}\n"}),
        "nx.json": ("nx.json", {"nx.json": "{}\n"}),
        "[workspace]": ("rust_workspace", {"Cargo.toml": '[workspace]\nmembers = ["a"]\n'}),
        "apps/": ("apps_count", {"apps/a/x": ""}),
        "packages/": ("packages_count", {"packages/a/x": "", "packages/b/x": ""}),
        "cmd/*/go.mod": ("cmd_modules",
                         {"go.mod": "module x\n", "cmd/a/go.mod": "module a\n", "cmd/b/go.mod": "module b\n"}),
        "**/go.mod": ("nested_modules", {"a/go.mod": "module a\n", "svc/b/go.mod": "module b\n"}),
    }

    def rule(self, look_at: str) -> str:
        """The rule cell for one row of the table in §Project Type Routing."""
        m = re.search(rf"(?m)^\| {look_at} \| (.+) \|$", self.skill_text)
        self.assertIsNotNone(m, f"no {look_at!r} row in SKILL.md §Project Type Routing")
        return m.group(1)

    def detected(self, files: dict) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            for rel, body in files.items():
                target = Path(tmp) / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(body)
            return re.search(r"project_type\tdetected\t(\S+)",
                             run_script(Path(tmp)).stdout).group(1)

    def test_every_documented_workspace_signal_means_monorepo(self) -> None:
        documented = re.findall(r"`([^`]+)`", self.rule("Workspace").split("→")[0])
        self.assertEqual(sorted(self.WORKSPACE_SIGNALS), sorted(documented))
        for signal in documented:
            with self.subTest(signal=signal):
                self.assertEqual("monorepo", self.detected(self.WORKSPACE_SIGNALS[signal][1]))

    def test_script_has_no_undocumented_workspace_signal(self) -> None:
        condition = re.search(r'if \[\[((?:(?!if \[\[)[\s\S])*?)\]\]; then\n\s*project_type="monorepo"',
                              self.script_text)
        self.assertIsNotNone(condition, "monorepo condition not found in the script")
        tested = [var or file for var, file in
                  re.findall(r"\$(\w+)|-f (\S+)", condition.group(1))]
        self.assertEqual(sorted(name for name, _ in self.WORKSPACE_SIGNALS.values()), sorted(tested),
                         "the script tests a monorepo signal that SKILL.md does not list")

    def test_lightweight_blockers_are_the_documented_ones(self) -> None:
        listed = re.search(r"`lightweight_blocked_by` list \(([^)]+)\)", self.skill_text).group(1)
        self.assertEqual(
            {" ".join(name.split()) for name in listed.split("·")},
            set(re.findall(r"\$\{lightweight_blockers\}([^;]+);", self.script_text)))

    def test_server_frameworks_are_the_documented_ones(self) -> None:
        """Each documented name makes a program a service, and the script knows no other."""
        node = re.findall(r"`([^`]+)`", self.rule("Node").split("one of")[1].split(" in ")[0])
        rust = re.findall(r"`([^`]+)`", self.rule("Rust").split("one of")[1].split(" in ")[0])
        known = re.search(r"known = \(([^)]+)\)", self.script_text).group(1)
        self.assertEqual(sorted(re.findall(r'"([^"]+)"', known)), sorted(node))
        for names in re.findall(r"\((axum[a-z|-]+)\)", self.script_text):
            self.assertEqual(sorted(names.split("|")), sorted(rust))
        for name in node:
            with self.subTest(node=name):
                self.assertEqual("service", self.detected(
                    {"package.json": json.dumps({"name": "s", "dependencies": {name: "*"}})}))
        for name in rust:
            with self.subTest(rust=name):
                self.assertEqual("service", self.detected(
                    {"Cargo.toml": f'[package]\nname = "s"\n\n[dependencies]\n{name} = "*"\n',
                     "src/main.rs": "fn main() {}\n"}))

    def test_script_emits_every_documented_project_type(self) -> None:
        emitted = set(re.findall(r'project_type="(\w+)"', self.script_text))
        for doc_type in ("service", "library", "cli", "monorepo"):
            self.assertIn(
                doc_type, emitted,
                f"SKILL.md §Project Type Routing documents {doc_type!r} but the "
                "discovery script never emits it",
            )
        self.assertIn(
            "lightweight_candidate", self.script_text,
            "SKILL.md documents lightweight mode but script has no lightweight probe",
        )

    def test_documented_types_cover_script_emissions(self) -> None:
        emitted = set(re.findall(r'project_type="(\w+)"', self.script_text))
        emitted.discard("unknown")  # unknown maps to the degraded path, not a template
        # Anchor on the section heading, not the Quick Reference table mention
        routing_start = self.skill_text.index("### 2) Project Type Routing")
        routing_section = self.skill_text[routing_start : routing_start + 600]
        for script_type in emitted:
            self.assertIn(
                script_type.lower(),
                routing_section.lower(),
                f"script emits project_type={script_type!r} but SKILL.md "
                "§Project Type Routing does not document it",
            )


if __name__ == "__main__":
    unittest.main()
