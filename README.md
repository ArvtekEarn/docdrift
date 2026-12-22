# docdrift

[![test](https://github.com/ArvtekEarn/docdrift/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/ArvtekEarn/docdrift/actions/workflows/test.yml)
[![PyPI](https://img.shields.io/pypi/v/docstring-drift)](https://pypi.org/project/docstring-drift/)
[![GitHub Marketplace](https://img.shields.io/badge/Marketplace-Docstring%20Drift%20Fix-blue?logo=github)](https://github.com/marketplace/actions/docstring-drift-fix)

Fix Python docstring drift in the functions a pull request changed. It runs as a CLI and as a
GitHub Action. It has no dependencies (stdlib `ast` only, Python ≥ 3.9) and reads Google, NumPy
and Sphinx/reST docstrings.

```text
$ docdrift check --base origin/main
rich/cells.py:98: DD101 cell_len: parameter 'version' is not documented
rich/cells.py:98: DD102 cell_len: docstring documents 'unicode_version', which is not in the signature (renamed to 'version'? its description is kept)
rich/console.py:2186: DD101 Console.export_text: parameter 'strip' is not documented
rich/console.py:2186: DD301 Console.export_text: raises ValueError, which is not in Raises

4 problem(s) in 2 changed functions. Run `docdrift fix --base origin/main` to fix them.
```

## How it differs from pydoclint / darglint

- **Only the functions the change touched.** `--base REF` looks at `git diff` from the merge base,
  so in a legacy repo you get no wall of old warnings and no baseline file to keep up.
- **It fixes, not only flags.** It adds missing entries (type taken from the annotation,
  description `TODO`), removes stale ones, reorders entries to match the signature, carries the
  description over on a rename (`width` → `widths`), and adds or removes Returns and adds Raises.
  The text you wrote is never rewritten.
- **The fix lands in the PR.** When the docstring is inside the diff, you get a GitHub
  ```` ```suggestion ```` block you can apply with one click. Otherwise you get a comment showing the
  exact diff, and `mode: commit` pushes the fix as a commit.

## Install

```bash
pip install docstring-drift      # the command is `docdrift`
```

PyPI: [docstring-drift](https://pypi.org/project/docstring-drift/) · GitHub Marketplace:
[Docstring Drift Fix](https://github.com/marketplace/actions/docstring-drift-fix)

Or use it with no install at all, as a GitHub Action (below) or a pre-commit hook.

## CLI

```bash
docdrift check [paths] [--base REF] [--head REF] [--ignore DD301]   # exit 1 on drift
docdrift fix   [paths] [--base REF]                                 # rewrite in place
docdrift suggest --json [--base REF --head REF]                     # review comments as JSON
docdrift github-review --base SHA --head SHA                        # post one PR review
```

Codes: `DD101` param not documented · `DD102` documented param not in the signature · `DD103`
order · `DD201` Returns missing · `DD202` Returns on a `-> None` function · `DD301` raised
exception not in Raises.

It skips:
- docstrings with no Args/Returns/Raises section (a summary only),
- `self`/`cls`,
- `@overload`,
- Returns for generators, properties, `__init__` and abstract stubs,
- `raise err` (a variable) and `NotImplementedError`.

When a function has `**kwargs`, extra names in its docstring are treated as documented keyword
arguments, not as stale entries.

## GitHub Action

```yaml
on: pull_request
permissions:
  contents: read
  pull-requests: write
jobs:
  docdrift:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
        with:
          fetch-depth: 0
      - uses: ArvtekEarn/docdrift@v0
        with:
          mode: suggest        # or commit (needs contents: write) or check
          fail-on-drift: false
```

Outside pull requests (push, `merge_group`, a schedule), give it the range and use `mode: check`:

```yaml
      - uses: ArvtekEarn/docdrift@v0
        with:
          mode: check
          base: ${{ github.event.before }}
          fail-on-drift: true
```

On fork PRs the token is read-only, so it writes annotations instead. Re-runs don't post the same
suggestion twice.

## pre-commit

```yaml
repos:
  - repo: https://github.com/ArvtekEarn/docdrift
    rev: v0.1.2
    hooks:
      - id: docdrift        # check only; or docdrift-fix to rewrite the docstrings
```

The hook checks the staged files as a whole (pre-commit passes file names, not a diff).

Docs and guides: https://arvtekearn.github.io/docdrift/

Write the docstring in the editor, keep it true in CI: autoDocstring (Maintained), by the same maintainers, generates and
updates docstrings in VS Code ([Marketplace](https://marketplace.visualstudio.com/items?itemName=arvtekearn.autodocstring-maintained))
and in Cursor or VSCodium ([Open VSX](https://open-vsx.org/extension/arvtekearn/autodocstring-maintained)).

## Limits (v0)

- GitHub only takes review comments on lines inside the diff (3 lines of context). After a pure
  signature change, the Args block is usually further down than that, so you get a diff comment
  rather than a one-click suggestion (0 of 6 in our real-repo test, see TESTS.md). `mode: commit`
  is the zero-click way.
- Class docstrings that document `__init__` arguments are not checked. Yields and type mismatches
  are not checked either.
