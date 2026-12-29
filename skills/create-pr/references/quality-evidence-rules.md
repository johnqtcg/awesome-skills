# Quality Evidence Rules (Gate D)

This file is part of the Gate D specification. `SKILL.md` states the three conditions a
command must meet to earn a dimension; this file gives the per-tool detail behind each one.
`scripts/create_pr.py` implements it, and `scripts/tests/test_skill_contract.py` fails when
the two drift. Load it when running Gate D by hand or when changing these rules.

A command earns **test**, **lint**, or **build** only when all three hold:

1. it is for that dimension (§1);
2. its run mode executes a check (§2);
3. for **test**, its output shows that a test ran (§3).

Under-crediting is the safe direction: the dimension stays uncovered and the PR stays draft
until the author declares the command per dimension, or declares the dimension not applicable
with `quality.not_applicable` / `--quality-na`.

## 1. Which dimension a command is for

Discovery per dimension:

1. explicit declaration: `quality.<dimension>_cmd` in config, or `--test-cmd` / `--lint-cmd` / `--build-cmd`
2. `--check-cmd` / `check_cmd` entries, classified from the command's **argv** — never from its text
3. repository discovery: a `Makefile` target of the same name, then language defaults (Go: `go test ./...`, `go build ./...`, `golangci-lint run` when installed), once in every changed Go module that holds Go files, wherever its `go.mod` is

Automatic classification is deliberately narrow, and anything it does not recognise stays **unclassified** (credited to no dimension):

- Recognised: a single simple command whose first word is a known tool — `go test|build|vet|fmt`, `golangci-lint run`, `staticcheck`, `gofmt`, `pytest`, `python -m pytest|unittest`, `cargo test|build|clippy`, `mvn`, `gradle`, `ruff check`, `eslint`, `flake8`, `pylint`, `shellcheck`, `mypy`, `tsc`, `ctest` — plus a task runner whose target names it (`make test`, `make unit-test`, `npm run lint`, `yarn build`). One compound shape is supported: `cd <dir> && <simple command>`.
- Unclassified: wrappers (`make ci`, `./scripts/verify.sh`, `bash ci.sh`), anything chaining shell operators (`go test ./... && golangci-lint run`), and anything whose tool names appear only inside arguments. `printf '%s' 'go test ./...; golangci-lint run'` prints text and runs nothing; a text search would credit all three dimensions to a command that verified nothing, so only argv[0] and its subcommand/target are trusted. Quoted arguments are fine — `go test -run 'TestBuild;lint' ./...` is still a test command.

## 2. Does the command execute a check at all

Answered by run-mode inspection — and **applied to every source, including explicit per-dimension declarations**. A declaration states intent; it is never a substitute for execution. `quality.test_cmd: ["make -n test"]` is refused exactly like a classified dry run, with the reason reported against that dimension.

- **A recognised tool in a mode that executes no check is refused.** The name being right is not evidence the check ran — `make -n test lint build` prints three recipes and runs none of them. Reject per tool: dry-run/print-only (`make -n|--dry-run|--just-print|-q|-t`, `go test|build -n`, `gradle --dry-run|-m`, `just -n`), list/collect-only (`pytest --collect-only`, `go test -list`, `ctest -N`, `cargo test --no-run`, `go test -c`), skip switches (`mvn -DskipTests`, `gradle -x test`, `npm run … --if-present`), and `--help` / `--version` / `--usage` anywhere. The sets are **per tool** because the spelling flips meaning: `make -n` is a dry run but `pytest -n 4` runs tests in parallel; `make -q` asks a question but `mvn -q` is only quiet; `cargo -V` prints a version but `ctest -V` is verbose.
- **Bundled short options count, including bundles that carry a value.** `make -sn test lint build` is `-s -n` — a silent dry run — so whole-token matching misses it. For a tool that bundles, parse a single-dash token **left to right, letter by letter, over the raw token**:
  - a non-executing letter (`n`, `q`, `t`, …) → refuse the command;
  - a letter that takes a value (`make -f`, `-C`, `-I`, `-j`, `-l`, `-o`, `-O`, `-W`; `mvn -D`, `-P`, `-T`; `gradle -P`, `-b`; `ctest -R`, `-M`) → stop: the remainder of the token is that value;
  - any non-letter → stop for the same reason.

  **Do not require the token to be all letters.** `make -snj2` (`-s -n -j2`) and `make -nf./Makefile` (`-n -f ./Makefile`) execute nothing, and an all-letters precondition skips both while `-sj2` and `-fMakefile.test` must stay credited. Only genuinely value-taking letters belong in the stop set — listing one that takes no value (`mvn -o` is offline) ends the scan early and hides a later dry-run letter. **`go` is excluded from bundle expansion on purpose** — Go's flag package has no bundling, so `-run` is one flag and must never be read as `-r -u -n`.
- **Shell expressions are scanned segment by segment.** A declared command is refused if *any* recognised segment is non-executing (`make lint && make -n test`), which is why an unrecognised wrapper (`make ci`, `bash ci.sh`) still stands: there is nothing in it to contradict the declaration.

### Run modes that arrive through the environment

`MAKEFLAGS=n` *is* `make -n`. Parse the flag-carrying variables of each tool — `MAKEFLAGS` / `GNUMAKEFLAGS` (make), `GOFLAGS` (go), `PYTEST_ADDOPTS` (pytest), `MAVEN_ARGS` (mvn) — from **both** sources and feed the result through the same argument check:

- assignments written in the command, whether as a shell prefix (`MAKEFLAGS=n make test`) or as a make-style argument (`make MAKEFLAGS=n test`);
- the value inherited by the shell that will run the checks. This is the entry point that needs no custom command at all: an exported `MAKEFLAGS=n` turns the auto-discovered `make test` / `make lint` / `make build` into three dry runs.

**The checks run under `/bin/sh -c` with the environment the script inherited** — what typing the command in the shell that started the script gives. A non-interactive `sh` reads no startup file, so the inherited value is what the checks see.

**GOFLAGS is the exception: go also reads it from its env file.** `go env -w GOFLAGS=-n` makes `go build ./...` print its commands, build nothing, and exit 0, with no `GOFLAGS` in the environment at all. When go is installed the gate therefore asks `go env GOFLAGS`, from the filesystem root so that no `go.mod` can make the query switch toolchains; if the call fails, the environment value stands. go falls back to the file when the variable is *empty*, too (measured, go 1.26.1), so an empty `GOFLAGS=` prefix does not clear a file setting and the gate keeps the inherited value in force for it. When that inherited value came from an exported variable rather than the file, this refuses a command that would have run — the safe direction.

Two shells that were used before did not keep the inherited environment (measured on macOS, where `/bin/sh` is bash in POSIX mode):

| Shell | Reads a startup file? | Consequence |
|-------|----------------------|-------------|
| `/bin/sh -c` | no (`$ENV` is read only by interactive shells) | checks see the inherited environment |
| `zsh -c` | `~/.zshenv`, even without `-l` | a variable exported there reaches the checks unseen |
| `zsh -lc` | `.zshenv` and the login profile | profile and inherited variables mix: a profile putting `/usr/local/go` (1.24) first on PATH while the inherited `GOROOT` named a 1.26.1 toolchain failed every build with `compile: version "go1.26.1" does not match go tool version "go1.24.0"` |

`/bin/zsh` is also not part of a default Debian, Ubuntu, or Alpine install; with it missing, every check exited 127 and every dimension stayed uncovered (simulated by pointing the old code at a nonexistent shell).

`MAKEFLAGS`-style values follow make's own rule that a leading bare word is a switch bundle (`MAKEFLAGS=sn` ≡ `-s -n`). An assignment of any other variable is not a run mode (`make TESTS=1 build`, `CGO_ENABLED=0 go test ./...` stay credited, and neither is misread as naming a target), and `VAR=value` counts as an assignment only for tools that accept one as an argument (make, just, task) — for `pytest`/`go` it is a path or package pattern.

**Assignment precedence — measured against the tool, not assumed:**

- **Duplicates: the last one wins**, in both layers. `MAKEFLAGS=s MAKEFLAGS=n make …` runs nothing; `MAKEFLAGS=n MAKEFLAGS=s make …` runs everything. (Keeping the *first* duplicate is the bug this rule replaces.)
- **A shell prefix replaces the inherited value.** `MAKEFLAGS=s make …` executes even with `MAKEFLAGS=n` exported, and `MAKEFLAGS= make …` deliberately clears it. (An empty `GOFLAGS=` is the exception above.)
- **A command-line variable assignment is cumulative with the environment, not an override.** `MAKEFLAGS=n make MAKEFLAGS=s test` and `MAKEFLAGS=s make MAKEFLAGS=n test` both execute nothing, because whichever layer carries `n` still applies it. Evaluate both layers and refuse if **either** blocks.

## 3. Did a test actually run

Exit status 0 says the command did not fail. It does not say a test ran, and no argument check can tell, because the flags that select nothing are ordinary flags. Measured: go 1.26.1 on a repository whose only test fails; pytest 8.4.2 on Python 3.9.6 on a file with passing tests and one skipped test `test_skipped`; unittest on Python 3.9.6 and 3.14 on a file with one passing test.

| Command | Exit | What the runner printed |
|---------|:----:|-------------------------|
| `go test ./...` | 1 | `--- FAIL: TestAlwaysFails` |
| `go test -run '^$' ./...` | 0 | `ok  example.com/probe 0.103s [no tests to run]` |
| `go test -skip . ./...` | 0 | `ok  example.com/probe 0.119s [no tests to run]` |
| `go test -run '^$' -bench XXX ./...` | 0 | `PASS` / `ok  example.com/probe 0.102s` — **no marker**, nothing ran |
| `GOFLAGS='-run=^$ -bench=XXX' go test ./...` | 0 | `PASS` / `ok  example.com/probe 0.517s` — the same, with the flags in the environment |
| `go test -exec true ./...` | 0 | `ok  example.com/probe 0.002s` — **no marker**; `true` never started the test binary |
| `pytest -k test_skipped` (only the skipped test is selected) | 0 | `1 skipped, 3 deselected in 0.00s` |
| `pytest -qq` | 0 | no summary line at all |
| `pytest -k nothing_matches` | 5 | `4 deselected` |
| `python3.9 -m unittest -k nothing` | 0 | `Ran 0 tests` / `OK` |
| `python3.14 -m unittest -k nothing` | 5 | `Ran 0 tests` / `NO TESTS RAN` |

The test dimension therefore also reads the runner's own report:

- **A direct `go test` must show at least one test that ran.** go prints a line for every package it tested, so the report is always there to read: an `ok <pkg> <time>` line without `[no tests to run]`, or, under `-v` / `-json`, a `--- PASS:` line. Under `-bench`, `-fuzz`, or `-exec`, go omits the marker although nothing ran (rows 4–6), so there only `-v` / `-json` output counts. Those flags are looked for in the arguments and in GOFLAGS, from a prefix in the command or inherited (§2).
- **Any segment that runs `go test` makes the command direct.** `go test -run '^$' ./... > /dev/null` sends the report elsewhere, so it shows no test and earns nothing; a chain such as `go test ./... && npm test` is held to the same rule.
- **Any other command loses the credit only when its output reports zero.** pytest under `-qq` prints no summary, and a wrapper may print anything, so for them a missing report leaves the exit status standing. A report of zero withholds the credit: a pytest summary with no `passed` / `xfailed` / `xpassed`, unittest `Ran N` where every test was skipped, `[no tests to run]` on every go package a wrapper ran, every cargo `test result: ok. 0 passed`, or ctest `No tests were found`. `[no test files]` is a zero report only for a direct `go test`: through a wrapper, one package without tests says nothing about the other runners it may call.
- **Colour is removed before any summary is read.** `pytest --color=yes` (also via `addopts`, `PYTEST_ADDOPTS`, `FORCE_COLOR`, or `PY_COLORS`) and unittest on Python 3.14 under `FORCE_COLOR=1` put escape codes between the words of the summary (measured), which no pattern would match.
- **Each changed Go module needs its own test evidence.** The default `go test ./...` runs once per module, and the dimension stays uncovered while the run of any one of them shows no test, although the others passed.
- A run that exits non-zero is a failure, as before: pytest with nothing selected and unittest on Python 3.12+ with nothing run both exit 5.

What the report cannot tell, stated rather than hidden:

- **Zero from some, not some from all.** `go test -run TestOne ./...` that runs one test is credited. The exact command is in the PR body's coverage table; scope is the reviewer's call.
- Plain `go test` output counts a test that calls `t.Skip` as run; only `-v` / `-json` show skips.
- Through a wrapper (`make test`), a benchmark-only `go test` run is credited: the wrapper's argv does not show `-bench`.
- The cargo and ctest formats come from their documented output and were not run here; they only ever withhold credit on an explicit zero report.
- A runner the gate does not recognise is judged by its exit status alone: jest or vitest under `--passWithNoTests`, or mocha reporting `0 passing`, is still credited.
- Lint and build print no comparable count, so they are judged by run mode and exit status alone.
