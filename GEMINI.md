# AxomAI Project Conventions & Engineering Rules

## Overview
**AxomAI** is a Sovereign Artificial General Intelligence (AGI) enterprise platform built with a **Clean Modular Architecture** under `src/axomai/`.

## Runtime & Environment
- **Python**: Version **3.11+** required.
- **Virtual Environment**: Use `.venv` (e.g., `.venv\Scripts\python.exe` on Windows, `.venv/bin/python` on Linux/macOS).
- **Module Path**: Always set `PYTHONPATH=src` when running scripts, servers, or tests so `axomai.*` imports resolve cleanly.
- **Web Server**: FastAPI (`axomai.api.app:app`) served via Uvicorn (`run_panel.py` or `python -m uvicorn axomai.api.app:app --host 127.0.0.1 --port 8080`).

## Languages & Frameworks
- **Backend**: Python 3.11+, FastAPI, Uvicorn, Pydantic / Pydantic Settings, SQLAlchemy, AsyncIO.
- **Frontend**: Vanilla ES6+ JavaScript, TailwindCSS, Chart.js, Server-Sent Events (SSE) in `src/axomai/api/templates/`.
- **Data & AI**: DuckDB, Pandas, NumPy, NetworkX, Google GenAI (`google-genai`), OpenAI (`openai`).

## Coding Standards
- **Strict Typing**: All new and modified Python functions, methods, and class attributes must include accurate type annotations.
- **No Placeholder TODOs**: Never leave `TODO`, `FIXME`, `pass` stubs, or unimplemented placeholder blocks. Write complete, production-ready implementations.
- **Error Handling**: Handle external API calls, I/O, and optional dependencies gracefully with explicit exception handling and meaningful error messages.
- **Docstrings**: Include concise, idiomatic docstrings on modules, classes, and public functions.
- **Security**: Never commit `.env` or real credentials. Keep `AXOMAI_ALLOW_UNSAFE_CODE_EXEC` disabled (`false`) unless explicitly required in an isolated sandbox.
