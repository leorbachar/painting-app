# Repository Guidelines

## Project Structure & Module Organization

This repository is an early Python 3.12 scaffold. Place application code in `src/` and automated tests in `tests/`. Keep test modules aligned with source modules; for example, code in `src/canvas.py` should be covered by `tests/test_canvas.py`. Store new documentation at the repository root or in `docs/` if the documentation grows. Put non-code resources such as brush presets or sample images in a clearly named `assets/` directory, and avoid committing generated output.

## Build, Test, and Development Commands

Create and activate a local environment before development:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

`requirements.txt` is currently empty; add runtime dependencies there with deliberate version constraints. No packaging or build command is configured yet. Once tests are introduced, run them from the repository root with `python -m pytest`. Record any new setup, lint, or launch command in `README.md` and keep it runnable from a clean checkout.

## Coding Style & Naming Conventions

Follow PEP 8 with four-space indentation. Use `snake_case` for modules, functions, and variables; `PascalCase` for classes; and `UPPER_SNAKE_CASE` for constants. Add type hints to public functions and concise docstrings where behavior is not obvious. Prefer small modules with explicit imports. No formatter or linter is configured; if one is added, commit its configuration and apply it consistently rather than relying on editor-only settings.

## Testing Guidelines

Use `pytest` for new tests and name files `test_*.py` and test functions `test_<behavior>()`. Keep tests deterministic and isolate filesystem work with temporary directories. Cover normal behavior, boundary cases, and regressions for every bug fix. The project has no coverage threshold yet; prioritize meaningful assertions over a numeric target.

## Commit & Pull Request Guidelines

There is no existing commit history from which to infer a house style. Use short, imperative commit subjects such as `Add canvas resize validation`, and keep unrelated changes separate. Pull requests should explain the problem and solution, list verification commands, and link relevant issues. Include before-and-after screenshots or recordings for visual changes, and call out dependency or configuration updates explicitly.
