# Evidence Commands Reference

Per-language commands for gathering the code evidence that documentation claims
must trace back to. Load this after `scripts/discover_doc_scope.sh` has reported
`DOMINANT:` — that value selects the block below.

## Regex conventions (read before copying any command)

`rg` uses the Rust regex crate, **not** POSIX basic regular expressions:

- Alternation is a bare `|`. Writing `\|` matches a *literal pipe character*, so
  a pattern like `rg "app\.listen\|createServer"` finds nothing and exits 1 —
  the same exit status as a correct pattern that legitimately has no matches.
  Nothing distinguishes the two, so an unchecked call leaves evidence gathering
  to continue with zero evidence. Never escape the alternation pipe in an `rg`
  pattern.
- `.` must be escaped as `\.` when you mean a literal dot.
- `-l` (files-with-matches) suppresses line output, so combining it with `-n` is
  contradictory. Pick one.

Shell conventions:

- `cmd_a | head -40 || cmd_b` does **not** mean "fall back to `cmd_b`". The `||`
  binds to `head`, which exits 0 even when `cmd_a` produced nothing, so `cmd_b`
  never runs. Use an explicit `if [ -f … ]` chain for manifest fallbacks.

## When a search comes back empty

An empty result means *this pattern* found nothing. It does not mean the
repository lacks the thing, and the per-language patterns below cannot cover
every framework. Two rules follow:

- `rg` exits 1 for "no match" and 2 for an error. "No files were searched" is
  exit 2: the glob matched no file at all. That is expected only when that kind
  of file does not exist here (no `pyproject.toml` in a `requirements.txt`
  project). When the project's source files do exist, the glob's extensions are
  wrong (`.mjs`, `.tsx`, `.kt`); fix the command before reading anything into
  the silence.
- Before writing `Not found in repo` for a fact the document would state (an env
  var, a route, an entrypoint, a port), run one search that could have found it
  in any form: the literal name across all files (`rg -n "REDIS_URL"`), or read
  the file that would define it. An absence claim needs a search that could have
  come back positive.

Route patterns below anchor on a path literal (`("/` or `("GET /`). That is what
separates `r.GET("/health")` from `http.Get(url)` or `cache.get(key)` without
listing every router's method names twice.

## Go

```bash
# entry points
rg -n "^func main\(" --glob '*.go'

# routes / handlers: gin/echo (GET), chi/fiber (Get), net/http and Go 1.22 mux patterns
rg -n '\.(GET|POST|PUT|PATCH|DELETE|Any|Get|Post|Put|Patch|Delete|Handle|HandleFunc|Group|Route|Mount)\(\s*"(/|[A-Z]+ /)' --glob '*.go'

# env and config loading, including LookupEnv and struct-tag loaders (envconfig, caarlos0/env)
rg -n 'os\.(Getenv|LookupEnv|Environ)\(|viper\.|godotenv|envconfig|env:"' --glob '*.go'

# dependency manifest
head -20 go.mod
```

## Python

```bash
# entry points
rg -n "^if __name__.*__main__" --glob '*.py'
rg -n "^\s*app\s*=\s*(Flask|FastAPI|Quart|Starlette)\(" --glob '*.py'
rg -n "^\[(project|tool\.poetry)\.scripts\]" --glob 'pyproject.toml'
ls manage.py wsgi.py asgi.py 2>/dev/null

# routes / handlers: Flask/blueprint @x.route, FastAPI @router.get, Django urlpatterns
rg -n "^\s*@\w+\.(route|get|post|put|delete|patch|api_route)\(" --glob '*.py'
rg -n "urlpatterns" --glob '*.py'

# env and config loading
rg -n "os\.environ|os\.getenv|dotenv|BaseSettings" --glob '*.py'

# dependency manifest — explicit fallback, not `||`
if [ -f requirements.txt ]; then head -30 requirements.txt
elif [ -f pyproject.toml ]; then head -30 pyproject.toml
fi
```

## Node.js / TypeScript

```bash
# entry points (.mjs/.cjs/.tsx count: a glob of only js,ts searches none of them)
rg -n '"(main|bin|exports)"\s*:' package.json
rg -n "\.listen\(|createServer\(|export default" --glob '*.{js,jsx,ts,tsx,mjs,cjs,mts,cts}'

# routes / handlers: express/koa/fastify style, anchored on the path literal
rg -n "\.(get|post|put|patch|delete|all|route)\(\s*['\"]/" --glob '*.{js,jsx,ts,tsx,mjs,cjs,mts,cts}'

# env and config loading: process.env.X, process.env["X"], const { X } = process.env, Vite
rg -n "process\.env|import\.meta\.env|dotenv" --glob '*.{js,jsx,ts,tsx,mjs,cjs,mts,cts}'

# dependency manifest
head -40 package.json
```

## Java / Kotlin / Spring Boot

```bash
# entry points
rg -n "@SpringBootApplication" --glob '*.{java,kt}'

# routes / handlers
rg -n "@(GetMapping|PostMapping|PutMapping|PatchMapping|DeleteMapping|RequestMapping)" --glob '*.{java,kt}'

# env and config loading
rg -n "@Value|@ConfigurationProperties|System\.getenv|getProperty\(" --glob '*.{java,kt}'
# one command for both formats: a project has one or the other, and a glob
# that matches no file at all exits 2
rg -n "^[a-zA-Z]" --glob 'application*.{properties,yml,yaml}'

# dependency manifest — explicit fallback, not `||`
if [ -f pom.xml ]; then grep -A2 '<dependency>' pom.xml | head -40
elif [ -f build.gradle ]; then head -30 build.gradle
elif [ -f build.gradle.kts ]; then head -30 build.gradle.kts
fi
```

## Rust

```bash
# entry points (`#[tokio::main] async fn main()` is the usual shape for a service)
rg -n "^\s*(pub\s+)?(async\s+)?fn main\(" --glob '*.rs'

# routes / handlers (axum / actix)
rg -n "Router::new|\.route\(|#\[(get|post|put|patch|delete)\(" --glob '*.rs'

# env and config loading (`use std::env;` then `env::var(...)` is common)
rg -n "env::var(_os)?\(|envy::|dotenvy|config::Config" --glob '*.rs'

# dependency manifest
head -40 Cargo.toml
```

## Generic (language-agnostic)

```bash
# entry points — look for common runner patterns
rg -l "main|entrypoint|bootstrap|start" --glob '!*.{md,lock,sum}' | head -10

# env and config loading
rg -n "ENV|CONFIG|DOTENV|\.env" --glob '!*.{md,lock}' | head -20

# dependency manifests
ls requirements.txt pyproject.toml package.json go.mod Cargo.toml pom.xml build.gradle Gemfile 2>/dev/null
```

## Always run (any language)

```bash
# CI/CD workflows
ls .github/workflows 2>/dev/null

# existing docs whose structure must be preserved
ls docs/ README.md CHANGELOG.md 2>/dev/null
```

## Polyglot repositories

When `POLYGLOT: yes`, run the block for each language above its 10% share rather
than only the dominant one, and scope each run to the owning subtree:

```bash
rg -n "^func main\(" --glob 'services/**/*.go'
rg -n "^app = (Flask|FastAPI)" --glob 'services/**/*.py'
```

Document each module against its own language's evidence. A single root-level
command sweep across a polyglot monorepo produces evidence that cannot be mapped
back to the module it describes.
