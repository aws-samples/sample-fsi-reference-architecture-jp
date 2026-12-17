# Setup

The script runs in its own virtual environment managed by uv, so it does not
depend on the Python or the libraries installed in the OS.

## 1. Install uv (only if `uv --version` fails)

Ask the user before installing. Choose one (from
<https://docs.astral.sh/uv/getting-started/installation/>, checked on
2026-11-20):

| OS | Command |
|---|---|
| macOS | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Windows (PowerShell) | `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 \| iex"` |
| Windows (WinGet) | `winget install --id=astral-sh.uv -e` |

Some organizations do not allow running install scripts from the internet. In
that case, ask the user to install uv in the way their organization allows.

## 2. Create the environment (first use only)

From any directory, where `SKILL_DIR` is the directory that contains SKILL.md:

```bash
uv sync --project "$SKILL_DIR/scripts"
```

This downloads, once, a uv-managed Python 3.12 (`scripts/.python-version`)
and strictyaml from PyPI, as pinned in `scripts/uv.lock`. Network access to
PyPI is needed only for this step. The script itself never uses the network.

On Windows PowerShell, set the variable with `$SKILL_DIR = "C:\path\to\skill"`
and use `"$SKILL_DIR\scripts"` in the commands.

## 3. Troubleshooting

- Show detailed logs on standard error with `LOG_LEVEL=DEBUG` (macOS) or
  `$env:LOG_LEVEL="DEBUG"` (PowerShell) before the command. Accepted values:
  DEBUG, INFO, WARN (default), ERROR, CRITICAL.
- If Japanese text is garbled in the Windows console, write the output to a
  file with `--output report.md` and open it as UTF-8.
- Outputs must be inside the current folder, and the report cannot overwrite
  the case file. Run the commands from the folder that holds the case file.
- The CSV file has a UTF-8 byte order mark so that Excel shows Japanese
  correctly.
- The HTML report (`--format html`) opens in any current browser without a
  network connection. To make a PDF, print it from the browser (A4
  landscape).

## 4. For developers

Run the tests and the linter from the `scripts` directory:

```bash
uv run --group dev pytest
uv run --group dev ruff check .
```
