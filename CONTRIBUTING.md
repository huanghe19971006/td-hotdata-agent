# Contributing

Thanks for improving `td-hotdata-agent`.

## Local Setup

Backend:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python entrypoints/server.py
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

## Pull Request Checklist

- Keep API contract changes reflected in `docs/API.md`.
- Keep configuration changes reflected in `.env.example` and `docs/CONFIGURATION.md`.
- Do not commit `.env`, service account JSON, API keys, generated assets, database dumps, or local runtime output.
- Run backend and frontend checks where possible:

```bash
python -m compileall api config core entrypoints sources
cd frontend && npm run build
```

## Code Organization

- `api/`: FastAPI routers and schemas.
- `core/`: business workflows, model clients, storage, and processing.
- `sources/`: source-specific fetchers.
- `frontend/`: Vite React UI.
- `doc/`: domain and implementation notes.
- `docs/`: public-facing project documentation.
