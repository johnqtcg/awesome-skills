"""Integration tests for scripts/discover_e2e_needs.sh.

COVERAGE.md previously listed "discover_e2e_needs.sh not integration-tested" as a
known gap: the script was only checked for existence and for containing certain
strings. That is how it shipped with a `set -e` abort that truncated the report,
and with verdict logic that declared a public documentation site "blocked".

These tests build throwaway repositories and run the real script against them.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
SCRIPT = SKILL_DIR / "scripts" / "discover_e2e_needs.sh"


def run_script(root: Path, **extra_env: str) -> subprocess.CompletedProcess:
    # Scrub inherited E2E_* and CYPRESS_* so a developer's own shell cannot flip a verdict
    # and make these tests pass or fail for reasons unrelated to the fixture.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("E2E_", "CYPRESS_"))}
    env.update(extra_env)
    return subprocess.run(
        ["bash", str(SCRIPT), str(root)],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )


def parse_report(stdout: str) -> dict:
    fields = {}
    for line in stdout.split("\n"):
        if "\t" in line:
            key, _, value = line.partition("\t")
            fields[key.strip()] = value.strip()
    return fields


class DiscoverScriptTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="e2e-discover-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write(self, rel: str, content: str) -> None:
        path = self.tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def report(self, root: str = ".", **extra_env: str) -> dict:
        proc = run_script(self.tmp / root, **extra_env)
        self.assertEqual(
            0, proc.returncode, f"scan aborted (rc={proc.returncode}): {proc.stderr}"
        )
        self.assertIn("=== End Report ===", proc.stdout, "report was truncated")
        return parse_report(proc.stdout)


class TestScanNeverAborts(DiscoverScriptTestCase):
    """A probe must always produce a complete report."""

    def test_empty_directory(self) -> None:
        fields = self.report()
        self.assertEqual("unknown", fields["project_type"])

    def test_makefile_without_e2e_target(self) -> None:
        """The regression that motivated dropping `set -e`.

        `grep -oE '...e2e...:' Makefile` exits 1 when no target matches. Under
        `set -e` that killed the script mid-report, right after the go section
        header — indistinguishable from "found nothing else".
        """
        self.write("go.mod", "module x\ngo 1.22\n")
        self.write("Makefile", "build:\n\tgo build ./...\n")
        fields = self.report()
        self.assertEqual("none", fields["go_makefile_e2e_targets"])
        self.assertIn("readiness", fields)

    def test_makefile_with_e2e_target(self) -> None:
        self.write("go.mod", "module x\ngo 1.22\n")
        self.write("Makefile", "e2e-test:\n\tgo test ./tests/e2e\n")
        fields = self.report()
        self.assertIn("e2e-test", fields["go_makefile_e2e_targets"])

    def test_nonexistent_root_exits_2(self) -> None:
        proc = run_script(self.tmp / "does-not-exist")
        self.assertEqual(2, proc.returncode)

    def test_report_is_complete_for_every_fixture_shape(self) -> None:
        required = [
            "playwright_version",
            "node_version",
            "framework",
            "workspace",
            "go_mod",
            "e2e_directory",
            "E2E_BASE_URL",
            "dev_command",
            "ci_platform",
            "axe_core",
            "project_type",
            "suggested_runner",
            "blockers",
            "unknowns",
            "readiness",
        ]
        fields = self.report()
        for key in required:
            self.assertIn(key, fields, f"empty repo report missing {key}")


class TestNoFalseBlockers(DiscoverScriptTestCase):
    """`blocked` must mean "cannot produce a runnable test", nothing weaker.

    Every case here previously reported `readiness blocked`.
    """

    def test_public_site_with_base_url_in_config(self) -> None:
        """A docs site needs no login, and baseURL lives in the config."""
        self.write(
            "package.json",
            '{"devDependencies":{"@playwright/test":"1.55.0"},"scripts":{"dev":"vite"}}',
        )
        self.write(
            "playwright.config.ts",
            'export default { use: { baseURL: "https://docs.example.com" } };\n',
        )
        fields = self.report()
        self.assertEqual("true", fields["base_url_in_playwright_config"])
        self.assertEqual("none", fields["blockers"])
        self.assertNotEqual("blocked", fields["readiness"])

    def test_missing_account_is_an_unknown_not_a_blocker(self) -> None:
        self.write(
            "package.json", '{"devDependencies":{"@playwright/test":"1.55.0"}}'
        )
        self.write(
            "playwright.config.ts",
            'export default { use: { baseURL: "http://localhost:3000" } };\n',
        )
        fields = self.report()
        self.assertEqual("none", fields["blockers"])
        self.assertIn("no_test_account", fields["unknowns"])

    def test_web_server_config_satisfies_base_url(self) -> None:
        self.write(
            "package.json", '{"devDependencies":{"@playwright/test":"1.55.0"}}'
        )
        self.write(
            "playwright.config.ts",
            'export default { webServer: { command: "npm run dev", '
            'url: "http://localhost:3000" } };\n',
        )
        fields = self.report()
        self.assertEqual("true", fields["web_server_in_config"])
        self.assertNotIn("no_base_url", fields["blockers"])

    def test_fully_configured_project_is_ready(self) -> None:
        self.write(
            "package.json",
            '{"devDependencies":{"@playwright/test":"1.55.0"},"scripts":{"dev":"vite"}}',
        )
        self.write(
            "playwright.config.ts",
            'export default { use: { baseURL: "http://localhost:3000" }, '
            'webServer: { command: "npm run dev", url: "http://localhost:3000" } };\n',
        )
        self.write(".env", "E2E_BASE_URL=http://localhost:3000\nE2E_USER=u\nE2E_PASS=p\n")
        fields = self.report()
        self.assertEqual("ready", fields["readiness"])
        self.assertEqual("none", fields["blockers"])
        self.assertEqual("none", fields["unknowns"])


class TestProjectClassification(DiscoverScriptTestCase):
    def test_go_module_without_cmd_entrypoint(self) -> None:
        """Previously reported `unknown_project_type` despite a go.mod."""
        self.write("go.mod", "module x\ngo 1.22\n")
        fields = self.report()
        self.assertEqual("go", fields["project_type"])
        self.assertEqual("go_net_http", fields["suggested_runner"])

    def test_go_web_service_detected(self) -> None:
        self.write("go.mod", "module x\ngo 1.22\n")
        self.write(
            "cmd/server/main.go",
            'package main\n\nimport "net/http"\n\nfunc main() { http.ListenAndServe(":8080", nil) }\n',
        )
        fields = self.report()
        self.assertEqual("go_web", fields["project_type"])
        self.assertEqual("server", fields["go_web_cmd"])

    def test_go_root_main_detected(self) -> None:
        self.write("go.mod", "module x\ngo 1.22\n")
        self.write(
            "main.go",
            'package main\n\nimport "net/http"\n\nfunc main() { http.ListenAndServe(":8080", nil) }\n',
        )
        fields = self.report()
        self.assertEqual("root_main.go", fields["go_web_cmd"])

    def test_python_web_project(self) -> None:
        self.write("requirements.txt", "fastapi\nuvicorn\n")
        fields = self.report()
        self.assertEqual("python_web", fields["project_type"])
        self.assertEqual("pytest+httpx", fields["suggested_runner"])

    def test_rust_web_project(self) -> None:
        self.write("Cargo.toml", '[dependencies]\naxum = "0.7"\n')
        fields = self.report()
        self.assertEqual("rust_web", fields["project_type"])

    def test_tauri_routed_away_from_playwright(self) -> None:
        self.write(
            "package.json",
            '{"dependencies":{"react":"18.0.0","@tauri-apps/api":"2.0.0"}}',
        )
        fields = self.report()
        self.assertEqual("tauri", fields["framework"])
        self.assertEqual("tauri_desktop", fields["project_type"])
        self.assertIn("wdio", fields["suggested_runner"])

    def test_existing_cypress_runner_respected(self) -> None:
        """Recommending Playwright alongside an in-use runner is wrong."""
        self.write("package.json", '{"devDependencies":{"cypress":"13.0.0"}}')
        fields = self.report()
        self.assertEqual("cypress", fields["other_e2e_runner"])
        self.assertEqual("cypress", fields["suggested_runner"])
        self.assertIn("existing_runner_cypress", fields["unknowns"])

    def test_dependency_match_is_exact_not_substring(self) -> None:
        """`next-auth` must not register as Next.js, nor `react-native` as react."""
        self.write("package.json", '{"dependencies":{"next-auth":"4.0.0"}}')
        fields = self.report()
        self.assertNotIn("nextjs", fields["framework"])

    def test_nextjs_app_router_detected(self) -> None:
        self.write("package.json", '{"dependencies":{"next":"14.0.0"}}')
        (self.tmp / "app").mkdir()
        fields = self.report()
        self.assertEqual("nextjs-app-router", fields["framework"])

    def test_monorepo_flagged(self) -> None:
        self.write("package.json", '{"workspaces":["packages/*"]}')
        fields = self.report()
        self.assertEqual("npm-workspaces", fields["workspace"])


class TestSecretHandling(DiscoverScriptTestCase):
    def test_report_never_contains_a_secret_value(self) -> None:
        self.write(
            ".env",
            "E2E_BASE_URL=http://localhost:3000\n"
            "E2E_USER=real-user@example.com\n"
            "E2E_PASS=SuperSecret123\n",
        )
        proc = run_script(self.tmp)
        self.assertEqual(0, proc.returncode)
        self.assertNotIn("SuperSecret123", proc.stdout)
        self.assertNotIn("SuperSecret123", proc.stderr)
        self.assertNotIn("real-user@example.com", proc.stdout)
        fields = parse_report(proc.stdout)
        self.assertEqual("available", fields["E2E_PASS"])

    def test_env_example_is_declared_not_available(self) -> None:
        """A template proves the variable is expected, not that a value exists.

        This test previously asserted `available` for an empty `.env.example`,
        pinning the wrong behaviour: the verdict logic reads `available` to clear
        the `no_base_url` blocker, so a template with no values could make a
        project report `ready` when nothing could actually run.
        """
        self.write(".env.example", "E2E_BASE_URL=\nE2E_USER=\nE2E_PASS=\n")
        fields = self.report()
        self.assertEqual("declared", fields["E2E_BASE_URL"])
        self.assertEqual("declared", fields["E2E_USER"])
        self.assertEqual("declared", fields["E2E_PASS"])

    def test_filled_env_example_still_only_declared(self) -> None:
        """Even a filled-in template is documentation, not configuration."""
        self.write(".env.example", "E2E_BASE_URL=http://example.test\n")
        fields = self.report()
        self.assertEqual("declared", fields["E2E_BASE_URL"])

    def test_empty_value_in_real_env_is_declared(self) -> None:
        self.write(".env", "E2E_BASE_URL=http://localhost:3000\nE2E_PASS=\n")
        fields = self.report()
        self.assertEqual("available", fields["E2E_BASE_URL"])
        self.assertEqual("declared", fields["E2E_PASS"])

    def test_real_value_is_available(self) -> None:
        self.write(".env", "E2E_BASE_URL=http://localhost:3000\nE2E_PASS=s3cret\n")
        fields = self.report()
        self.assertEqual("available", fields["E2E_PASS"])

    def test_quoted_value_is_available(self) -> None:
        self.write(".env", 'E2E_PASS="s3cret"\n')
        self.assertEqual("available", self.report()["E2E_PASS"])

    def test_absent_variable_is_missing(self) -> None:
        self.write(".env", "UNRELATED=1\n")
        self.assertEqual("missing", self.report()["E2E_PASS"])

    def test_export_prefix_recognised(self) -> None:
        self.write(".env", "export E2E_PASS=s3cret\n")
        self.assertEqual("available", self.report()["E2E_PASS"])

    def test_inline_comment_after_empty_value_is_declared(self) -> None:
        """`E2E_PASS= # TODO: inject from vault` supplies no value.

        Stripping only whitespace and quotes left "#TODO:injectfromvault", which
        is non-empty, so this was reported `available` — the strongest state, for
        a line that explicitly says the value is missing.
        """
        self.write(".env", "E2E_PASS= # TODO: inject from vault\n")
        self.assertEqual("declared", self.report()["E2E_PASS"])

    def test_value_that_is_only_a_comment_is_declared(self) -> None:
        self.write(".env", "E2E_PASS=#see vault\n")
        self.assertEqual("declared", self.report()["E2E_PASS"])

    def test_inline_comment_after_real_value_keeps_available(self) -> None:
        self.write(".env", "E2E_PASS=s3cret # rotated monthly\n")
        self.assertEqual("available", self.report()["E2E_PASS"])

    def test_hash_inside_unquoted_value_is_not_a_comment(self) -> None:
        """A '#' with no preceding whitespace is part of the value."""
        self.write(".env", "E2E_PASS=p#ss\n")
        self.assertEqual("available", self.report()["E2E_PASS"])

    def test_hash_inside_quoted_value_is_not_a_comment(self) -> None:
        self.write(".env", 'E2E_PASS="p#ss"\n')
        self.assertEqual("available", self.report()["E2E_PASS"])

    def test_quoted_value_with_trailing_comment(self) -> None:
        self.write(".env", "E2E_PASS='s3cret'  # rotated\n")
        self.assertEqual("available", self.report()["E2E_PASS"])

    def test_whitespace_only_value_is_declared(self) -> None:
        self.write(".env", "E2E_PASS=   \n")
        self.assertEqual("declared", self.report()["E2E_PASS"])

    def test_legend_emitted(self) -> None:
        """The three states are meaningless to a reader without the legend."""
        fields = self.report()
        self.assertIn("env_state_legend", fields)
        for state in ["available", "declared", "missing"]:
            self.assertIn(state, fields["env_state_legend"])


class TestEnvStateDrivesVerdict(DiscoverScriptTestCase):
    """`declared` must land between `available` and `missing`, not collapse into
    either. Collapsing toward available produces a false `ready`; collapsing
    toward missing produces a false `blocked`."""

    PKG = '{"devDependencies":{"@playwright/test":"1.55.0"}}'

    def test_declared_only_is_needs_confirmation(self) -> None:
        self.write("package.json", self.PKG)
        self.write(".env.example", "E2E_BASE_URL=\nE2E_USER=\n")
        fields = self.report()
        self.assertEqual("none", fields["blockers"])
        self.assertIn("base_url_declared_but_unset", fields["unknowns"])
        self.assertEqual("needs_confirmation", fields["readiness"])

    def test_no_evidence_at_all_is_blocked(self) -> None:
        self.write("package.json", self.PKG)
        fields = self.report()
        self.assertIn("no_base_url", fields["blockers"])
        self.assertEqual("blocked", fields["readiness"])

    def test_config_base_url_needs_target_verification(self) -> None:
        self.write("package.json", self.PKG)
        self.write(
            "playwright.config.ts",
            'export default { use: { baseURL: "http://localhost:3000" } };\n',
        )
        fields = self.report()
        self.assertEqual("none", fields["blockers"])
        self.assertIn("base_url_resolved_from_config", fields["unknowns"])

    def test_user_without_password_is_flagged(self) -> None:
        """A half-configured account fails at login with a misleading error."""
        self.write("package.json", self.PKG)
        self.write(
            "playwright.config.ts",
            'export default { use: { baseURL: "http://localhost:3000" } };\n',
        )
        self.write(".env", "E2E_USER=u@example.com\nE2E_PASS=\n")
        fields = self.report()
        self.assertIn("test_account_password_not_available", fields["unknowns"])

    def test_fully_available_env_is_ready(self) -> None:
        self.write("package.json", self.PKG)
        self.write(
            "playwright.config.ts",
            'export default { use: { baseURL: "http://localhost:3000" } };\n',
        )
        self.write(".env", "E2E_BASE_URL=http://localhost:3000\nE2E_USER=u\nE2E_PASS=p\n")
        fields = self.report()
        self.assertEqual("ready", fields["readiness"])
        self.assertEqual("none", fields["unknowns"])


class TestBaseUrlOfOtherRunners(DiscoverScriptTestCase):
    """Only Playwright's config was searched for a base URL, so a Cypress repository
    with `baseUrl` in its own config was reported `blocked: no_base_url`."""

    PKG = '{"devDependencies":{"cypress":"13.0.0"}}'
    JS_CONFIG = "export default {{ e2e: {{ {setting} }} }}\n"

    def test_base_url_in_any_cypress_config_is_an_unknown_to_confirm(self) -> None:
        js = self.JS_CONFIG.format(setting="baseUrl: 'http://localhost:4200'")
        for name, content in {
            "cypress.config.ts": js,
            "cypress.config.js": js,
            "cypress.config.mjs": js,
            "cypress.config.cjs": js,
            "cypress.config.mts": js,
            "cypress.config.cts": js,
            "cypress.json": '{ "baseUrl": "http://localhost:4200" }\n',
        }.items():
            with self.subTest(config=name):
                self.write(f"{name}.repo/package.json", self.PKG)
                self.write(f"{name}.repo/{name}", content)
                fields = self.report(f"{name}.repo")
                self.assertEqual("none", fields["blockers"])
                self.assertIn("base_url_resolved_from_config", fields["unknowns"])
                self.assertEqual("needs_confirmation", fields["readiness"])

    def test_only_the_config_of_the_suggested_runner_counts(self) -> None:
        """In a move from Cypress to Playwright the old config still sets `baseUrl`, but
        Playwright never opens it. Cypress opens no Playwright config either."""
        cy = self.JS_CONFIG.format(setting="baseUrl: 'http://localhost:4200'")
        pw = ("export default defineConfig({ use: { baseURL: 'http://localhost:4200' }, "
              "webServer: { command: 'npm start' } });\n")
        both = '{"devDependencies":{"cypress":"13.0.0","@playwright/test":"1.62.0"}}'
        for case, pkg, name, content, runner, blocked in [
            ("moving", both, "cypress.config.ts", cy, "playwright", True),
            ("moved", both, "playwright.config.ts", pw, "playwright", False),
            ("stays", self.PKG, "cypress.config.ts", cy, "cypress", False),
            ("tried", self.PKG, "playwright.config.ts", pw, "cypress", True),
        ]:
            with self.subTest(case=case):
                self.write(f"{case}/package.json", pkg)
                self.write(f"{case}/{name}", content)
                fields = self.report(case)
                self.assertEqual(runner, fields["suggested_runner"])
                self.assertEqual(blocked, "no_base_url" in fields["blockers"])
                self.assertEqual(not blocked, "resolved_from_config" in fields["unknowns"])

    def test_cypress_config_that_sets_no_base_url_is_still_blocked(self) -> None:
        self.write("package.json", self.PKG)
        for setting in ["video: false", "baseUrl: null", "baseUrl: ''",
                        "\n// baseUrl: 'http://localhost:4200',\n",
                        "\n/*\nbaseUrl: 'http://localhost:4200',\n*/\n"]:
            with self.subTest(setting=setting):
                self.write("cypress.config.ts", self.JS_CONFIG.format(setting=setting))
                fields = self.report()
                self.assertIn("no_base_url", fields["blockers"])
                self.assertEqual("blocked", fields["readiness"])

    def test_slashes_inside_a_string_do_not_start_a_comment(self) -> None:
        """A glob holds `/*` and a URL holds `//`; neither may hide the setting."""
        self.write("package.json", self.PKG)
        self.write("cypress.config.ts", self.JS_CONFIG.format(
            setting="specPattern: 'cypress/**/*.cy.ts', docs: 'http://x.test', "
                    "baseUrl: 'http://localhost:4200' // dev"))
        self.assertEqual("none", self.report()["blockers"])

    def test_cypress_reads_both_spellings_of_its_variable(self) -> None:
        self.write("package.json", self.PKG)
        for name in ["CYPRESS_BASE_URL", "CYPRESS_baseUrl"]:
            with self.subTest(name=name, source="process"):
                fields = self.report(**{name: "http://localhost:4200"})
                self.assertEqual("available", fields["CYPRESS_BASE_URL"])
                self.assertEqual("none", fields["blockers"])
                self.assertNotIn("base_url", fields["unknowns"])
            with self.subTest(name=name, source=".env"):
                self.write(".env", f"{name}=http://localhost:4200\n")
                self.assertEqual("available", self.report()["CYPRESS_BASE_URL"])
                self.write(".env", f"{name}=\n")
                self.assertEqual("declared", self.report()["CYPRESS_BASE_URL"])

    def test_template_or_cypress_env_json_is_only_declared(self) -> None:
        """`cypress.env.json` fills Cypress.env(), not the `baseUrl` option."""
        for name, content in {
            ".env.example": "CYPRESS_BASE_URL=http://localhost:4200\n",
            "cypress.env.json": '{ "BASE_URL": "http://localhost:4200" }\n',
        }.items():
            with self.subTest(source=name):
                self.write(f"{name}.repo/package.json", self.PKG)
                self.write(f"{name}.repo/{name}", content)
                fields = self.report(f"{name}.repo")
                self.assertEqual("declared", fields["CYPRESS_BASE_URL"])
                self.assertEqual("none", fields["blockers"])
                self.assertIn("base_url_declared_but_unset", fields["unknowns"])

    def test_cypress_variable_does_not_make_a_playwright_suite_ready(self) -> None:
        """Playwright never reads CYPRESS_BASE_URL."""
        self.write("package.json", '{"devDependencies":{"@playwright/test":"1.55.0"}}')
        fields = self.report(CYPRESS_BASE_URL="http://localhost:4200")
        self.assertEqual("playwright", fields["suggested_runner"])
        self.assertIn("base_url_declared_but_unset", fields["unknowns"])

    def test_config_that_is_not_read_is_an_unknown_not_a_blocker(self) -> None:
        """wdio.conf.ts may well set the address; the script has not looked."""
        self.write("package.json", '{"devDependencies":{"webdriverio":"9.0.0"}}')
        self.write("wdio.conf.ts", "export const config = { baseUrl: 'http://localhost:8080' }\n")
        fields = self.report()
        self.assertEqual("none", fields["blockers"])
        self.assertIn("base_url_not_looked_up_in_webdriverio_config", fields["unknowns"])

    def test_no_value_is_printed(self) -> None:
        self.write("package.json", self.PKG)
        self.write("cypress.config.ts",
                   self.JS_CONFIG.format(setting="baseUrl: 'http://from-config.internal'"))
        self.write("cypress.env.json", '{ "baseUrl": "http://from-env-json.internal" }\n')
        self.write(".env", "CYPRESS_BASE_URL=http://from-dotenv.internal\n")
        proc = run_script(self.tmp, CYPRESS_BASE_URL="http://from-process.internal")
        self.assertEqual("true", parse_report(proc.stdout)["base_url_in_cypress_config"])
        self.assertNotIn(".internal", proc.stdout + proc.stderr)


class TestCypressConfigWithoutThePackage(DiscoverScriptTestCase):
    """With `cypress.config.ts` but no cypress in package.json the script suggested
    Playwright and did not mention that a Cypress config is there."""

    NOTE = "found_but_cypress_not_in_package_json"
    CONFIG = "export default { e2e: { baseUrl: 'http://localhost:4200' } }\n"

    def test_the_suggestion_comes_with_a_remark(self) -> None:
        for name, manifest, content in [
            ("cypress.config.ts", "package.json", '{"dependencies":{"react":"19.0.0"}}'),
            ("cypress.json", "package.json", '{"dependencies":{"react":"19.0.0"}}'),
            ("cypress.config.js", "go.mod", "module x\ngo 1.22\n"),
        ]:
            with self.subTest(config=name, manifest=manifest):
                self.write(f"{name}.repo/{manifest}", content)
                self.write(f"{name}.repo/{name}", self.CONFIG)
                fields = self.report(f"{name}.repo")
                self.assertIn(f"{name}_{self.NOTE}", fields["unknowns"])
                self.assertNotEqual("ready", fields["readiness"])

    def test_no_remark_when_the_runner_is_clear(self) -> None:
        for case, pkg, config in [
            ("no Cypress config", '{"dependencies":{"react":"19.0.0"}}', None),
            ("Cypress in use", '{"devDependencies":{"cypress":"13.0.0"}}', self.CONFIG),
            ("Playwright in use", '{"devDependencies":{"@playwright/test":"1.62.0"}}', self.CONFIG),
            ("WebdriverIO in use", '{"devDependencies":{"webdriverio":"9.0.0"}}', self.CONFIG),
        ]:
            with self.subTest(case=case):
                self.write(f"{case}/package.json", pkg)
                if config:
                    self.write(f"{case}/cypress.config.ts", config)
                self.assertNotIn(self.NOTE, self.report(case)["unknowns"])


class TestDetectedPort(DiscoverScriptTestCase):
    """Only the Playwright config was searched, so `next dev -p 4000` was `unknown`."""

    CYPRESS = ("export default { env: { api: 'http://localhost:9999' },\n"
               "  e2e: { baseUrl: 'http://localhost:4200' } }\n")
    PLAYWRIGHT = "export default { use: { baseURL: 'http://localhost:3100' } }\n"

    def port(self, case: str, scripts: str = "", **configs: str) -> tuple:
        self.write(f"{case}/package.json", '{"scripts":{%s}}' % scripts)
        for name, content in configs.items():
            self.write(f"{case}/{name}.config.ts", content)
        fields = self.report(case)
        return fields["detected_port"], fields["detected_port_source"]

    def test_a_port_set_in_a_script(self) -> None:
        for i, (command, port) in enumerate([
            ("next dev -p 4000", "4000"),
            ("next dev -p4000", "4000"),
            ("vite --port 4173 --host", "4173"),
            ("vite --port=4173", "4173"),
            ("PORT=3001 react-scripts start", "3001"),
            ("cross-env NODE_ENV=dev PORT=3001 node server.js", "3001"),
            ("json-server --port 9000 && vite --port 5174", "5174"),
            ("docker compose up -d && vite --port 5174", "5174"),
            ("node run-prod.js --port 8080", "8080"),
        ]):
            with self.subTest(command=command):
                self.assertEqual((port, "dev_command"), self.port(f"d{i}", f'"dev":"{command}"'))
                self.assertEqual((port, "start_command"), self.port(f"s{i}", f'"start":"{command}"'))

    def test_a_number_that_is_no_port_of_the_app(self) -> None:
        for i, command in enumerate([
            "vite", "node --inspect-port 9229 server.js", "API_PORT=4000 vite",
            "docker run -p 8080:80 shop", "json-server --port 9000 & vite",
            "json-server --port 9000 && vite", "vite --port $PORT",
            "concurrently 'json-server --port 9000 db.json' vite",
            "conc 'json-server --port 9000 db.json' vite",
            "npx start-server-and-test 'json-server --port 9000 db.json' 9000 vite",
            "start-test 'json-server --port 9000 db.json' 9000 vite",
            "run-p 'mock -- --port 9000 --watch' web",
            "npm-run-all --parallel 'mock -- --port 9000 --watch' web",
            "docker compose -p 2024 up", "docker-compose -p 2024 up",
        ]):
            with self.subTest(command=command):
                self.assertEqual(("unknown", "none"), self.port(f"n{i}", f'"dev":"{command}"'))

    def test_the_base_url_of_cypress(self) -> None:
        self.assertEqual(("4200", "cypress_config"), self.port("cy", cypress=self.CYPRESS))
        self.assertEqual(("4200", "cypress_config"), self.port(
            "one-line", cypress=self.CYPRESS.replace("\n", "")))
        self.assertEqual(("unknown", "none"), self.port(
            "no-url", cypress="export default { env: { api: 'http://localhost:9999' } }\n"))
        self.assertEqual(("unknown", "none"), self.port(
            "off", cypress="export default {\n  // baseUrl: 'http://localhost:4200',\n}\n"))

    def test_the_first_source_wins(self) -> None:
        dev, start = '"dev":"vite --port 5174"', '"start":"node server.js --port 8080"'
        self.assertEqual(("3100", "playwright_config"), self.port(
            "all", f"{dev},{start}", playwright=self.PLAYWRIGHT, cypress=self.CYPRESS))
        self.assertEqual(("5174", "dev_command"), self.port("dev", f"{start},{dev}", cypress=self.CYPRESS))
        self.assertEqual(("8080", "start_command"), self.port(
            "start", f'"dev":"vite",{start}', cypress=self.CYPRESS))


class TestCommentedOutPlaywrightSettings(DiscoverScriptTestCase):
    """`npm init playwright` writes both settings commented out. Finding the words was
    enough to clear the blocker and to report a port nobody had configured."""

    def test_scaffolded_config_sets_neither_url_nor_server(self) -> None:
        self.write("package.json", '{"devDependencies":{"@playwright/test":"1.55.0"}}')
        self.write(
            "playwright.config.ts",
            "export default defineConfig({\n"
            "  use: {\n"
            "    /* Base URL to use in actions like `await page.goto('')`. */\n"
            "    // baseURL: 'http://localhost:3000',\n"
            "    trace: 'on-first-retry',\n"
            "  },\n"
            "  // webServer: {\n"
            "  //   command: 'npm run start',\n"
            "  //   url: 'http://localhost:3000',\n"
            "  // },\n"
            "});\n",
        )
        fields = self.report()
        self.assertEqual("false", fields["base_url_in_playwright_config"])
        self.assertEqual("false", fields["web_server_in_config"])
        self.assertEqual("unknown", fields["detected_port"])
        self.assertIn("no_base_url", fields["blockers"])


class TestExistingTestDiscovery(DiscoverScriptTestCase):
    def test_counts_playwright_specs(self) -> None:
        self.write("package.json", '{"devDependencies":{"@playwright/test":"1.55.0"}}')
        self.write("tests/e2e/login.spec.ts", "// spec\n")
        self.write("tests/e2e/checkout.spec.ts", "// spec\n")
        fields = self.report()
        self.assertEqual("tests/e2e", fields["e2e_directory"])
        self.assertEqual("2", fields["e2e_test_files"])

    def test_counts_go_e2e_tests(self) -> None:
        self.write("go.mod", "module x\ngo 1.22\n")
        self.write("tests/e2e/web_test.go", "package e2e\n")
        fields = self.report()
        self.assertEqual("1", fields["go_e2e_test_files"])

    def test_detects_playwright_visual_regression_usage(self) -> None:
        self.write("package.json", '{"devDependencies":{"@playwright/test":"1.55.0"}}')
        self.write(
            "tests/e2e/visual.spec.ts",
            "await expect(page).toHaveScreenshot('home.png');\n",
        )
        fields = self.report()
        self.assertEqual("playwright-built-in", fields["visual_regression"])

    def test_detects_ci_e2e_lane(self) -> None:
        self.write(".github/workflows/e2e.yml", "jobs:\n  e2e:\n    steps:\n      - run: npx playwright test\n")
        fields = self.report()
        self.assertEqual("github-actions", fields["ci_platform"])
        self.assertEqual("true", fields["ci_has_e2e"])


class TestPlaywrightVersionIsTheOneThatRuns(DiscoverScriptTestCase):
    """`"^1.25.0"` with 1.58.2 installed was reported as 1.25.0, and the version gate
    then withheld getByRole (1.27+) from a project that has it. The installed package
    wins, then a lockfile, then the declared range's floor — and the source is named."""

    DECLARED = '{"devDependencies": {"@playwright/test": "^1.25.0"}}'

    def version(self) -> tuple:
        f = self.report()
        return f["playwright_version"], f["playwright_version_source"], f["playwright_declared"]

    def test_installed_package_beats_the_declared_range(self) -> None:
        self.write("package.json", self.DECLARED)
        self.write("node_modules/@playwright/test/package.json",
                   '{"name": "@playwright/test", "version": "1.58.2"}')
        self.assertEqual(("1.58.2", "installed", "^1.25.0"), self.version())

    def test_npm_lockfile_is_read(self) -> None:
        self.write("package.json", self.DECLARED)
        self.write("package-lock.json", '{\n  "packages": {\n    "node_modules/@playwright/test": {\n'
                                        '      "version": "1.57.0",\n      "dev": true\n    }\n  }\n}\n')
        self.assertEqual(("1.57.0", "lockfile", "^1.25.0"), self.version())

    def test_pnpm_lockfile_is_read(self) -> None:
        self.write("package.json", self.DECLARED)
        self.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\nimporters:\n  .:\n    devDependencies:\n"
                                     "      '@playwright/test':\n        specifier: ^1.25.0\n"
                                     "        version: 1.56.1\n")
        self.assertEqual(("1.56.1", "lockfile", "^1.25.0"), self.version())

    def test_yarn_lockfile_is_read(self) -> None:
        self.write("package.json", self.DECLARED)
        self.write("yarn.lock", '# yarn lockfile v1\n\n"@playwright/test@^1.25.0":\n'
                                '  version "1.55.0"\n')
        self.assertEqual(("1.55.0", "lockfile", "^1.25.0"), self.version())

    def test_a_bare_range_is_reported_as_its_floor_and_labelled(self) -> None:
        self.write("package.json", self.DECLARED)
        self.assertEqual(("1.25.0", "declared_range", "^1.25.0"), self.version())

    def test_a_non_numeric_range_is_unknown_not_absent(self) -> None:
        # "latest" used to yield no digits and read as not_installed.
        self.write("package.json", '{"devDependencies": {"@playwright/test": "latest"}}')
        self.assertEqual(("unknown", "declared_range", "latest"), self.version())

    def test_the_automation_library_alone_is_not_a_test_runner(self) -> None:
        self.write("package.json", '{"dependencies": {"playwright": "^1.50.0"}}')
        self.write("node_modules/playwright/package.json", '{"name": "playwright", "version": "1.58.2"}')
        self.assertEqual(("not_installed", "none", "none"), self.version())


if __name__ == "__main__":
    unittest.main()
