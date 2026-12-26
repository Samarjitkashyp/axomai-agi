---
trigger: always_on
description: Core AxomAI project conventions, runtime environment, strict typing, and code quality rules.
---

# AxomAI Project Rules

- **Python & Environment**: Target Python 3.11+. Run commands using the project `.venv` with `PYTHONPATH=src` set.
- **Backend Stack**: FastAPI + Uvicorn (`src/axomai/api/app.py`), Pydantic v2 / `pydantic-settings`, SQLAlchemy (PostgreSQL / asyncpg), and DuckDB.
- **Frontend Stack**: Vanilla ES6+ JavaScript, HTML templates (`src/axomai/api/templates/`), TailwindCSS, Chart.js, and SSE streaming.
- **Strict Typing**: Enforce strict type annotations across all Python modules, functions, and return types.
- **No Placeholder TODOs**: Never leave `TODO` comments, stub implementations, or truncated logic. Every change must be complete, reliable, and include proper error handling.
- **Docstrings & Clean Modular Architecture**: Follow clean modular boundaries under `src/axomai/` with standard docstrings and idiomatic naming.
- **Secrets & Safety**: Never hardcode or commit API keys or database passwords. Document environment variables in `.env.example` only.
