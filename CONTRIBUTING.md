# Contributing to Pageturnarr

Thanks for considering a contribution. Pageturnarr is a young (v0.1.0),
pre-release project, so expect some rough edges — see
[ROADMAP.md](ROADMAP.md) for the known gaps and a sense of what's most
useful to work on.

## Dev setup

### Backend (Python 3.12 / FastAPI)

```bash
cd backend
python -m venv .venv
.venv/bin/pip install -e ".[dev]"

# run the test suite
.venv/bin/python -m pytest -q

# lint
.venv/bin/python -m ruff check .
```

The backend reads configuration from environment variables / a `.env` file
— see [.env.example](.env.example) and the
[README configuration table](README.md#configuration) for what's available.

### Frontend (React 18 / Vite / TypeScript)

```bash
cd frontend
npm install

# dev server with hot reload
npm run dev

# production build (also runs the TypeScript compiler)
npm run build

# lint
npm run lint
```

The frontend expects the backend API to be reachable at the URL configured
in its Vite/axios setup — run the backend first (`uvicorn app.main:app
--reload` from `backend/`, or the full `docker compose up` stack) if you
need real API responses instead of just building.

## Code style

- **Backend**: [ruff](https://docs.astral.sh/ruff/), line length 100
  (configured in `backend/pyproject.toml`). Run `ruff check .` before
  opening a PR — the project has some accumulated lint debt, so please
  don't add to it in new code even if `main` isn't fully clean yet.
- **Frontend**: ESLint (`npm run lint`). A working ESLint config is not
  yet committed to the frontend — see [ROADMAP.md](ROADMAP.md) if you want
  to help fix that.
- No enforced formatter beyond what ruff/ESLint check. Match the style of
  the surrounding code.

## Tests

- Backend changes should come with `pytest` coverage in `backend/tests/`.
  The suite runs against an in-memory SQLite database, so it's fast and
  has no external dependencies.
- There is no frontend test suite yet. At minimum, make sure `npm run
  build` succeeds for frontend changes.
- Don't rely on a live SABnzbd/Prowlarr/Newznab indexer in tests — mock
  external HTTP calls the way the existing tests do (see `conftest.py`
  and `test_sab_offline_resilience.py` for examples).

## Branches and PRs

- Branch from `main`, name branches descriptively (e.g.
  `fix/audiobook-search` or `feat/naming-templates`).
- Keep PRs focused — one logical change per PR is much easier to review
  than a bundle of unrelated fixes.
- Write a PR description that explains *why*, not just what changed.
- Reference the relevant roadmap item or issue if there is one.
- Make sure `pytest`, `ruff check`, and `npm run build` all pass before
  requesting review.

## Where to start

Check [ROADMAP.md](ROADMAP.md) for a list of known gaps with rough
complexity labels — items marked small/medium are good entry points.
Also check open GitHub issues labeled `good first issue` and `help
wanted`. If nothing there fits, open an issue describing what you'd like
to work on before sending a large PR, so we can align on approach first.
