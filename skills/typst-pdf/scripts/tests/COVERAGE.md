# Coverage

Run `bash scripts/run_regression.sh`. Exit status 3 means that typst or poppler was missing and the tests marked with those tools below did not run.

| File | Needs | Verifies |
|---|---|---|
| `test_skill_contract.py` | – | frontmatter, permissions against the documented commands, four gates with stop conditions, output fields, routing, links and anchors, every option and exit status of the script that SKILL.md mentions |
| `test_checker.py` · `Functions` | – | parsing of Markdown, BibTeX and content streams (text, lines, clipping), geometry, choice of pages, exit status without typst |
| `test_checker.py` · `Prepared` | poppler | the checker on the PDF files in `golden/pdf` (three faulty, one correct) |
| `test_checker.py` · `Commands` | typst, poppler | each check on a faulty and on a correct document through the command line; behaviour without poppler |
| `test_examples.py` | typst, poppler | every Typst example and every table of old and new forms does what the comment above it says; the new forms print what the old ones printed, and the replacement for `path` draws the same curve |

`golden/data` holds the files the examples read. `golden/pdf/*.pdf` were compiled with Typst 0.15.1 from the `.typ` files next to them: `typst compile --root golden --creation-timestamp 0 golden/pdf/good.typ`.

## How the tests were tested

On 2026-12-26 each of 103 conditions in `check_typst.py` was switched off one at a time in a copy; each time a test failed. That covers the conditions in the list, not every line.

False alarms were looked for in real files the same day: 438 PDF files of earlier runs and public templates (the findings on borders and clipping were all real faults), and 155 Markdown files converted with pandoc (10 had absent text, all of it really changed by the conversion).

## Not covered

- Fonts of Windows and Linux. The font names in `chinese-typesetting.md` are marked accordingly. The case "no Chinese font on the machine" is simulated with `--ignore-system-fonts`.
- Typst versions other than the installed one. On 2026-12-26 all tests passed with 0.13.1, 0.14.2 and 0.15.1. What the old forms printed was read once from PDFs made by 0.12.0 to 0.14.2 and is written into the test. The messages in `version-upgrade.md` are those of 0.15 and are skipped before it, the replacements before 0.14; a line `NOT VERIFIED` says so.
- The list of old packages: it needs the network and an old compiler.
- `pandoc`, `iconv` and the install commands: shown, not run.
- PDF files with compressed object streams (not written by Typst): the checker reports what it cannot check there and returns 3.
- What the checker cannot see, by design: values printed in the wrong row (a test pins that the output says so), text covered by a shape, and text that leaves a cell without border lines.
- Whether a model follows the skill. That is measured with separate runs, not here.
