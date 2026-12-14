"""Execute the evidence commands in references/evidence-commands.md.

The other guards on that file read its text: no `\\|` alternation, no
`| head ||` fallback. Text that looks right still returned nothing for
`#[tokio::main] async fn main()`, gin's `r.GET`, `os.LookupEnv`, `.mjs` files
and `process.env["X"]` — and an empty search is what turns a real env var into
`Not found in repo`. So each language's `rg` lines are extracted from the
document and run against a fixture written in the shapes real projects use, and
every fact in the fixture must come back.

ripgrep is used when it is installed. Without it the same lines run through a
small emulation of the rg features the document uses (regex, -n/-l, --glob with
braces and negation, explicit paths), so the check still runs in CI. When rg is
present the emulation is compared against it, so the two cannot drift silently.
"""

import fnmatch
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
DOC = Path(
    os.environ.get("UPDATE_DOC_EVIDENCE_DOC")
    or SKILL_DIR / "references" / "evidence-commands.md"
)
RG = shutil.which("rg")

# Section heading prefix -> (fixture files, lines that must be found,
# lines that must not be found by any command in the section).
FIXTURES = {
    "Go": (
        {
            "cmd/api/main.go": (
                "package main\n\nfunc main() {\n"
                '\tr := gin.Default()\n\tr.GET("/health", health)\n'
                '\te.POST("/orders", create)\n\tapp.Get("/fiber", h)\n'
                '\tmux.HandleFunc("GET /users/{id}", getUser)\n'
                '\tresp, _ := http.Get("https://example.com")\n}\n'
            ),
            "internal/config/config.go": (
                "package config\n\n"
                'var dsn, ok = os.LookupEnv("DB_URL")\n'
                'var port = os.Getenv("PORT")\n'
                'type C struct {\n\tRegion string `env:"AWS_REGION"`\n}\n'
            ),
        },
        [
            "func main() {", 'r.GET("/health"', 'e.POST("/orders"', 'app.Get("/fiber"',
            'mux.HandleFunc("GET /users', 'os.LookupEnv("DB_URL")',
            'os.Getenv("PORT")', 'env:"AWS_REGION"',
        ],
        ['http.Get("https://example.com")'],
    ),
    "Python": (
        {
            "app.py": (
                "from flask import Flask\napp = Flask(__name__)\n\n"
                '@app.route("/health")\ndef health():\n    return "ok"\n\n'
                'if __name__ == "__main__":\n    app.run()\n'
            ),
            "api/routes.py": (
                "router = APIRouter()\n\n"
                '@router.get("/items")\nasync def items():\n    return []\n'
            ),
            "api/main.py": "from fastapi import FastAPI\napp = FastAPI()\n",
            "settings.py": (
                "import os\n"
                'DB = os.environ["DATABASE_URL"]\nKEY = os.getenv("API_KEY")\n'
                "class S(BaseSettings):\n    redis_url: str\n"
            ),
            "pyproject.toml": '[project]\nname = "x"\n\n[project.scripts]\nx = "x:main"\n',
        },
        [
            '@app.route("/health")', '@router.get("/items")', 'if __name__ == "__main__":',
            "app = Flask(__name__)", "app = FastAPI()", 'os.environ["DATABASE_URL"]',
            'os.getenv("API_KEY")', "class S(BaseSettings)", "[project.scripts]",
        ],
        [],
    ),
    "Node.js": (
        {
            "package.json": '{"name": "x", "main": "server.mjs", "bin": {"x": "cli.cjs"}}\n',
            "server.mjs": (
                'import express from "express";\nconst app = express();\n'
                'app.get("/health", h);\nrouter.post(\'/orders\', c);\n'
                "const v = cache.get(key);\napp.listen(3000);\n"
            ),
            "src/config.ts": (
                "const { PORT, HOST } = process.env;\n"
                'const key = process.env["API_KEY"];\n'
                "export const url = process.env.DB_URL;\n"
            ),
            "app/page.tsx": "export default function Page() { return null }\n",
            "src/client.tsx": "const base = import.meta.env.VITE_API_BASE;\n",
        },
        [
            '"main": "server.mjs"', 'app.get("/health"', "router.post('/orders'",
            "app.listen(3000)", "= process.env;", 'process.env["API_KEY"]',
            "process.env.DB_URL", "export default function Page",
            "import.meta.env.VITE_API_BASE",
        ],
        ["cache.get(key)"],
    ),
    "Java": (
        {
            "src/main/kotlin/App.kt": (
                "@SpringBootApplication\nclass App\n\n"
                '@GetMapping("/items")\nfun items() = listOf<String>()\n'
                'val key = System.getenv("API_KEY")\n'
            ),
            "src/main/resources/application.yml": "server:\n  port: 8080\n",
        },
        ["@SpringBootApplication", '@GetMapping("/items")', 'System.getenv("API_KEY")', "server:"],
        [],
    ),
    "Rust": (
        {
            "src/main.rs": (
                "use std::env;\n\n#[tokio::main]\nasync fn main() {\n"
                '    let app = Router::new().route("/health", get(health));\n'
                '    let port = env::var("PORT");\n'
                '    let db = std::env::var("DB_URL");\n}\n'
            ),
        },
        ["async fn main()", '.route("/health"', 'env::var("PORT")', 'std::env::var("DB_URL")'],
        [],
    ),
}


def fenced_bash(text):
    return re.findall(r"```bash\n(.*?)```", text, re.DOTALL)


def section_rg_lines(prefix):
    """`rg` command lines in the `## <prefix>...` section, as written."""
    text = DOC.read_text(encoding="utf-8")
    sections = re.split(r"^## ", text, flags=re.MULTILINE)
    for sec in sections:
        if sec.startswith(prefix):
            return [
                line.strip()
                for block in fenced_bash(sec)
                for line in block.splitlines()
                if line.strip().startswith("rg ")
            ]
    raise AssertionError(f"no section starting with {prefix!r} in {DOC.name}")


def expand_braces(glob):
    m = re.search(r"\{([^{}]*)\}", glob)
    if not m:
        return [glob]
    head, tail = glob[: m.start()], glob[m.end():]
    return [g for alt in m.group(1).split(",") for g in expand_braces(head + alt + tail)]


def glob_matches(glob, rel):
    """rg/gitignore semantics: a glob without `/` matches the basename."""
    for g in expand_braces(glob):
        if "/" not in g:
            if fnmatch.fnmatchcase(rel.rsplit("/", 1)[-1], g):
                return True
            continue
        rx = ""
        i = 0
        while i < len(g):
            if g.startswith("**/", i):
                rx += "(?:.*/)?"
                i += 3
            elif g[i] == "*":
                rx += "[^/]*"
                i += 1
            elif g[i] == "?":
                rx += "[^/]"
                i += 1
            else:
                rx += re.escape(g[i])
                i += 1
        if re.fullmatch(rx, rel):
            return True
    return False


def emulate_rg(line, root):
    """Return (exit_code, matched line texts) for the subset of rg in the doc."""
    argv = shlex.split(line)[1:]
    pattern, globs, paths = None, [], []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--glob":
            globs.append(argv[i + 1])
            i += 2
            continue
        if a in ("-n", "-l"):
            i += 1
            continue
        if a.startswith("-"):
            raise AssertionError(f"emulation does not support flag {a!r}: {line}")
        if pattern is None:
            pattern = a
        else:
            paths.append(a)
        i += 1
    files = paths or sorted(
        str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()
    )
    positive = [g for g in globs if not g.startswith("!")]
    negative = [g[1:] for g in globs if g.startswith("!")]
    searched = [
        f for f in files
        if (root / f).is_file()
        and (not positive or any(glob_matches(g, f) for g in positive))
        and not any(glob_matches(g, f) for g in negative)
    ]
    if not searched:
        return 2, []  # rg: "No files were searched"
    rx = re.compile(pattern)
    hits = [
        text
        for f in searched
        for text in (root / f).read_text(encoding="utf-8").splitlines()
        if rx.search(text)
    ]
    return (0 if hits else 1), hits


def run_real_rg(line, root):
    proc = subprocess.run(shlex.split(line), cwd=root, capture_output=True, text=True)
    return proc.returncode, proc.stdout


class EvidenceCommandExecutionTests(unittest.TestCase):

    def materialize(self, files):
        tmp = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR") or None)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for rel, body in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        return root

    def test_every_language_section_finds_its_facts(self):
        for prefix, (files, must_find, must_not_find) in FIXTURES.items():
            with self.subTest(section=prefix):
                root = self.materialize(files)
                lines = section_rg_lines(prefix)
                self.assertTrue(lines, f"{prefix}: no rg commands extracted")
                found = []
                for line in lines:
                    code, hits = emulate_rg(line, root)
                    self.assertNotEqual(code, 2, f"{prefix}: searches no file: {line}")
                    found.extend(hits)
                missed = [fact for fact in must_find if not any(fact in h for h in found)]
                self.assertFalse(missed, f"{prefix}: evidence commands missed {missed}")
                noise = [fact for fact in must_not_find if any(fact in h for h in found)]
                self.assertFalse(noise, f"{prefix}: matched a non-route/non-config line {noise}")

    @unittest.skipIf(RG is None, "ripgrep not installed; the emulated run above still ran")
    def test_emulation_agrees_with_real_ripgrep(self):
        """Every line the emulation matched, real rg matched too, with the same
        exit status — so the emulated run is evidence about the real command."""
        checked = 0
        for prefix, (files, _, _) in FIXTURES.items():
            root = self.materialize(files)
            for line in section_rg_lines(prefix):
                with self.subTest(command=line):
                    code, hits = emulate_rg(line, root)
                    real_code, real_out = run_real_rg(line, root)
                    self.assertEqual(real_code, code, f"exit status differs: {line}")
                    for text in hits:
                        self.assertIn(text, real_out)
                    checked += 1
        self.assertGreaterEqual(checked, 15, "compared almost nothing")


if __name__ == "__main__":
    unittest.main()
