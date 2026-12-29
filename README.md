# Finances

A self-hosted budget tracker. It takes gross pay, subtracts deductions, estimated taxes, bills and
savings, and shows what is left over, by month or by paycheck.

Built with FastAPI, SQLite and Jinja2, following [APP_TEMPLATE.md](APP_TEMPLATE.md).
`finances.py` is the original desktop version. Both use the same CSV format.

## Run it

```bash
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8001
```

Open <http://127.0.0.1:8001>. To load existing data, use **Settings > Import**.

There is no login. Keep the app on `127.0.0.1` and share it only through Tailscale.

## Run it in Docker

```bash
docker compose up -d --build
```

This also uses port 8001, so stop the development server first. Run the same command to update after
a change. The database stays in `data/` on the host.

## Other commands

| Task | Command |
|---|---|
| Run the tests | `uv run pytest` |
| Format and lint | `uv run ruff format . && uv run ruff check --fix .` |
| Back up the database | `uv run python -m scripts.backup_db` |

## New tax year

The rates, brackets and limits are all in `app/taxes.py`. Update them there, along with `TAX_YEAR`.
