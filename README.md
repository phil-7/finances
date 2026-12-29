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

Open <http://127.0.0.1:8001>. To load existing data, put its CSV in `data/csv/`
and open it from **Settings > Open from the Pi**.

There is no login. Keep the app on `127.0.0.1` and share it only through Tailscale.

## Run it in Docker

```bash
docker compose up -d --build
```

This also uses port 8001, so stop the development server first. Run the same command to update after
a change. The database and the saved CSVs stay in `data/` on the host.

## Other commands

| Task | Command |
|---|---|
| Run the tests | `uv run pytest` |
| Format and lint | `uv run ruff format . && uv run ruff check --fix .` |
| Back up the database | `uv run python -m scripts.backup_db` |

## Comparing cities

**Compare cities** shows the budget with another state, city and salary. Costs that are known to be
different there can be filled in, and new ones added. Comparisons are kept in the database but are
not part of the saved CSVs.

## New tax year

The federal figures are in `app/taxes.py`, along with `TAX_YEAR`. The state and city ones are in
`app/tax_data/`. A state's `older` lists what was still the previous year's figure, and a city's
`year` is the year its rate was published for. Remove or update those as new figures come out.

## What the tax estimate covers

Federal, FICA, state and local tax on wages, for the state and city chosen on the Summary page.
It leaves out child and earned income credits, credits for tax paid to another city or state,
school district taxes, and payroll programs such as California's SDI. Ohio, Pennsylvania, Kentucky,
Michigan, Missouri, Delaware and Alabama cities are calculated on gross pay.

The figures were collected in December 2026 from the IRS (Rev. Proc. 2026-35), state tax
departments, RITA's 2027 rates, the Ohio Department of Taxation's list, PolicyEngine and the Tax
Foundation. Many small places are missing: choose "Not listed" and type in the rate.
