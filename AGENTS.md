# Repository Guidelines

Sentiment-analysis platform combining a Python 3.12 FastAPI backend (`main:app` in `main.py`) with a Vite + React 19 + TypeScript frontend.

## Project Structure & Module Organization

- `backend/` — feature-domain packages: `routers/`, `services/`, `analysis/`, `factor/`, `macrosignal/`, `agent/`, `auth/`, `repositories/`. Match new code to its domain.
- `frontend/src/` — `features/` (e.g. `market`, `chat`, `monitor`), plus `components/`, `api/`, `shell/`, and `routes.tsx`.
- `tests/` — `tests/unit/` mirrors `backend/`; `tests/integration/` holds DB-backed tests; `tests/snapshots/` stores snapshots.
- `scripts/` — dev/CI tools only; server-shipped scripts live in `scripts/deploy/`.
- `sql/` — schema and numbered migrations (e.g. `041_user_agreement_columns.sql`). See also `data/` and `models/`.

## Build, Test, and Development Commands

Backend (use [uv](https://docs.astral.sh/uv/)):

```bash
uv sync                            # install locked dependencies
uv run python main.py              # API at http://127.0.0.1:8000
uv run ruff check backend tests    # lint
uv run pytest -m "not slow"        # fast local suite
```

Frontend (Node 24+, inside `frontend/`):

```bash
npm install
npm run dev          # dev server at http://localhost:5173
npm run typecheck    # tsc --noEmit
npm run test         # Vitest unit tests
npm run build        # production build
npm run e2e          # Playwright e2e tests
```

On Windows, `.\start.ps1` launches both stacks.

## Coding Style & Naming Conventions

- Python: 4-space indentation, Ruff (`line-length = 100`, rules `E`, `F`, `I`); snake_case modules/functions, PascalCase classes.
- TypeScript/React: 2-space indentation, Prettier (`.prettierrc`); PascalCase components, camelCase hooks/utilities.
- All files: UTF-8, LF, final newline, no trailing whitespace (see `.editorconfig`).
- Test files: `test_*.py` and `*.test.ts(x)`.

## Testing Guidelines

- Backend: pytest with `pytest-asyncio` (auto mode) and markers `fast`, `slow`, `integration`. Mock LLM/DB calls with `respx`/`freezegun`; no real external services in unit tests.
- Frontend: Vitest + Testing Library with MSW for API mocking; Playwright e2e specs live in `frontend/e2e/`.
- CI gates new code at 60% diff coverage via `scripts/check_diff_coverage.py` — cover every changed path.

## Commit & Pull Request Guidelines

- Use Conventional Commits (English or Chinese): `feat:`, `fix:`, `refactor:`, `docs:`, `chore:`, `ci:`, with optional scope — e.g. `feat(market): 新闻流卡片化改版`, `fix: 兼容 MySQL 5.7`. Use `!` for breaking changes.
- Complete the PR template: change summary, DoD checklist (ruff, typecheck, vitest, pytest), impact scope (backend modules / frontend pages / database), and screenshots for UI changes.
- CI must be green before merge; update `sql/` and `.env.example` with any schema/config change.

## Configuration & Security

Copy `.env.example` to `.env` locally; never commit `.env` or real database/LLM secrets.
Explicit process environment variables take precedence over repository `.env` values. Integration
tests must explicitly verify their target, and `MYSQL_TEST_DATABASE` must end with `_test`.

Shared instances retain only the original `Sentiment_analysis_test` database for each of SaaS
and bigfrontend. Do not leave additional test schemas on shared servers. Use disposable CI
containers for automated database testing and clean up temporary schemas after each task.
Demo launchers and standalone sample-test CLIs are retired; preserve automated regression and CI.


## Requirements, Design, and Spec

For new features, describe the requirement and design before implementation; use existing accepted requirements when available. Define interfaces, inputs/outputs, types, edge cases, exceptions, and invariants. Prefer meaningful tests that express those requirements before implementation. Small reversible maintenance changes can use the relevant existing regression suite.

Current documentation starts at `docs/README.md`. Historical plans and acceptance evidence are indexed in `docs/仓库清理与测试库维护记录.md` and are not current execution instructions. Follow `scripts/README.md` for development versus server deployment boundaries.
