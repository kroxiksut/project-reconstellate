# Contributing

Thanks for contributing to CommentRake.

CommentRake is a local-first tool for safely reviewing and reducing noisy source-code comments. A contribution must preserve the principle: the tool proposes; the developer decides.

## Development target

- Python: **3.12 only**.
- Target platforms: Linux, macOS, and Windows.
- The dependency manager and final package layout are not selected yet. Do not add dependencies or bootstrap an environment without an explicit maintainer decision.

When a supported environment and `pyproject.toml` are available, follow the installation commands in `README.md`. A typical `venv` workflow will be:

### Linux/macOS

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
python -m pip install -e .[dev]
```

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install -e .[dev]
```

## Before opening a pull request

1. Keep the change within the approved product scope.
2. Add or update focused tests and fixtures. Every confirmed false positive becomes a regression case.
3. Verify protected directives, documentation comments, TODO-family comments, inline comments, and commented-out code remain safe.
4. For edits, verify the `EditPlan`, dry-run, stale-file detection, archive, and restore invariants affected by the change.
5. Update documentation and project skills when their contract changes.
6. Run the relevant tests, Ruff, and the selected type checker once the toolchain is available.

## Code and documentation rules

- Keep the core independent of GUI, TUI, CLI formatting, and future web frameworks.
- Use parser-backed comment spans; never introduce destructive regex fallback for parse errors.
- Keep rule findings deterministic and explainable.
- Technical code comments and docstrings are in English.
- Preserve UTF-8 and LF line endings. Do not leave mojibake or placeholder text in edited files.
- Do not add comments that only restate obvious code; explain intent, constraints, invariants, workarounds, or external reasons.

Before substantial changes, read:

- [README.md](./README.md)
- [ARCHITECTURE.md](./ARCHITECTURE.md)
- [AI_RULES.md](./AI_RULES.md) when available locally
- [AGENTS.md](./AGENTS.md)

## Commit messages

Prefer concise prefixes such as:

- `core: ...`
- `parser: ...`
- `rules: ...`
- `config: ...`
- `cli: ...`
- `gui: ...`
- `docs: ...`
- `tests: ...`
- `ci: ...`

Each message should state what changed and why.
