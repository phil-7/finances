# App Template: FastAPI + SQLite + Jinja2, managed with uv

A starting point for small, self-hosted web apps structured like Manje Lakay: one Python process, one SQLite file, server-rendered pages, plain JavaScript, no build step.

The example app tracks a generic `Item`. Get it running first, then rename `Item` to whatever your app is about.

**Contents:** [1. App brief](#1-app-brief) · [2. Structure](#2-structure) · [3. Create the project](#3-create-the-project) · [4. Core files](#4-core-files) · [5. First run](#5-first-run) · [6. Adding a feature](#6-adding-a-feature) · [7. Optional modules](#7-optional-modules) · [8. Command reference](#8-command-reference) · [9. Conventions](#9-conventions)

---

## 1. App brief

Fill this in before writing code. If an AI assistant is building the app, give it this whole file with the brief completed.

```text
App name:          My App            (folder and container: my-app, database: my_app.db)
Purpose:           One sentence.
Main things:       e.g. Book, Author, Loan       (these become models)
Relationships:     e.g. a Book has many Loans
Pages:             e.g. Home, Add Book, All Books
Ports:             e.g. 8002 on the Pi, 8445 on Tailscale   (see the table under Tailscale)
Business rules:    e.g. a Book can only have one open Loan
Optional modules:  Docker / Tailscale / backups / one-to-many / import from URL / single-row settings
```

Replace these placeholders everywhere:

| Placeholder | Used for |
|---|---|
| `my-app` | Folder, project name, container name |
| `my_app` | Database filename |
| `My App` | Title shown in the browser |
| `8002` | The app's port on the Pi, different for every app |
| `8445` | The app's port in its Tailscale address, different for every app |
| `Item`, `item`, `items` | Your first model, its variables, and its table, files and URLs |

---

## 2. Structure

```text
my-app/
├── app/
│   ├── __init__.py
│   ├── main.py              # Creates the app, connects routers, maps errors to HTTP
│   ├── config.py            # App name, paths, database URL
│   ├── database.py          # Engine, session, Base, get_db
│   ├── errors.py            # NotFoundError, InvalidInputError
│   ├── models.py            # SQLAlchemy tables
│   ├── schemas.py           # Pydantic request/response shapes
│   ├── items.py             # Business logic, one file per feature
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── items.py         # /api/items, one file per feature
│   │   └── pages.py         # HTML pages and the nav list
│   ├── templates/
│   │   ├── base.html        # Shared layout
│   │   └── index.html       # One file per page
│   └── static/
│       ├── style.css
│       ├── common.js        # Shared helpers
│       └── items.js         # One file per page
├── alembic/                 # Database migrations
├── scripts/                 # Optional: backups and other utilities
├── tests/
│   ├── conftest.py
│   └── test_items.py
├── data/                    # SQLite database, not committed
├── alembic.ini
├── pyproject.toml           # Dependencies and tool settings
├── uv.lock                  # Exact versions, committed
└── .python-version          # Python version, committed
```

Each layer has one job:

```text
Browser JS  →  routers/items.py  →  items.py        →  models.py  →  SQLite
               HTTP only            rules and queries   tables
```

- **Routers** receive a request, call one function, and return the result.
- **Feature modules** (`app/items.py`) hold the rules. They know nothing about HTTP, so they are easy to test and reuse.
- **Schemas** define what goes in and out of the API. **Models** define what is stored.
- **Pages** return mostly empty HTML. The page's JavaScript loads its data from `/api/...`.

---

## 3. Create the project

```bash
uv init --bare --python 3.13 my-app
cd my-app
uv python pin 3.13

uv add fastapi uvicorn sqlalchemy alembic jinja2
uv add --dev pytest httpx2 ruff

mkdir -p app/routers app/templates app/static tests scripts data
touch app/__init__.py app/routers/__init__.py data/.gitkeep

uv run alembic init alembic
git init
```

uv creates `.venv` by itself. You never need to activate it: put `uv run` in front of commands instead.

Add this to the end of the generated `pyproject.toml`:

```toml
[tool.uv]
package = false

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]

[tool.ruff]
line-length = 100
extend-exclude = ["alembic/versions"] # generated files

[tool.ruff.lint]
select = ["E", "F", "I"] # style, likely bugs, import order
```

`package = false` tells uv this is an app to run, not a library to install. Ruff formats, sorts imports and lints, replacing Black, isort and Flake8.

---

## 4. Core files

### Project files

#### `.gitignore`

```gitignore
.venv/
__pycache__/
*.pyc
.pytest_cache/
.ruff_cache/

# Personal data, not source code
data/*
!data/.gitkeep
*.db
*.csv

.env
*.log
.vscode/
.DS_Store
```

Commit `uv.lock` and `.python-version`. They are what make the app install the same way on every machine.

### Backend

#### `app/config.py`

```python
import os
from pathlib import Path

APP_NAME = "My App"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
DB_PATH = DATA_DIR / "my_app.db"
DATABASE_URL = f"sqlite:///{DB_PATH}"
```

#### `app/database.py`

```python
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import DATA_DIR, DATABASE_URL

DATA_DIR.mkdir(parents=True, exist_ok=True)

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autoflush=False, bind=engine)
Base = declarative_base()


@event.listens_for(engine, "connect")
def enable_foreign_keys(dbapi_connection, _record):
    """SQLite ignores foreign keys unless each connection turns them on."""
    dbapi_connection.execute("PRAGMA foreign_keys=ON")


def get_db():
    """FastAPI dependency: one session per request, always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

#### `app/errors.py`

```python
class NotFoundError(Exception):
    """The requested record does not exist. Returned to the client as a 404."""


class InvalidInputError(Exception):
    """The request breaks a business rule. Returned to the client as a 400."""
```

#### `app/models.py`

```python
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text

from app.database import Base


class Item(Base):
    __tablename__ = "items"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False, index=True)
    notes = Column(Text, nullable=True)
    is_done = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
```

#### `app/schemas.py`

```python
from datetime import datetime

from pydantic import BaseModel, ConfigDict

# --- Requests ---


class ItemWrite(BaseModel):
    """Used for both creating and updating."""

    name: str
    notes: str | None = None


# --- Responses ---


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    notes: str | None
    is_done: bool
    created_at: datetime
```

#### `app/items.py`

```python
from sqlalchemy.orm import Session

from app.errors import InvalidInputError, NotFoundError
from app.models import Item


def _clean(name: str, notes: str | None) -> tuple[str, str | None]:
    name = " ".join(name.split())
    if not name:
        raise InvalidInputError("Name cannot be empty.")
    return name, (notes or "").strip() or None


def list_items(db: Session) -> list[Item]:
    return db.query(Item).order_by(Item.is_done, Item.name).all()


def get_item(db: Session, item_id: int) -> Item:
    item = db.get(Item, item_id)
    if item is None:
        raise NotFoundError(f"Item {item_id} not found")
    return item


def create_item(db: Session, name: str, notes: str | None) -> Item:
    name, notes = _clean(name, notes)
    item = Item(name=name, notes=notes)
    db.add(item)
    db.commit()
    return item


def update_item(db: Session, item_id: int, name: str, notes: str | None) -> Item:
    item = get_item(db, item_id)
    item.name, item.notes = _clean(name, notes)
    db.commit()
    return item


def toggle_done(db: Session, item_id: int) -> Item:
    item = get_item(db, item_id)
    item.is_done = not item.is_done
    db.commit()
    return item


def delete_item(db: Session, item_id: int) -> None:
    db.delete(get_item(db, item_id))
    db.commit()
```

#### `app/routers/items.py`

```python
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import items
from app.database import get_db
from app.schemas import ItemOut, ItemWrite

router = APIRouter(prefix="/api/items", tags=["items"])


@router.get("", response_model=list[ItemOut])
def list_items(db: Session = Depends(get_db)):
    return items.list_items(db)


@router.post("", response_model=ItemOut, status_code=201)
def create_item(payload: ItemWrite, db: Session = Depends(get_db)):
    return items.create_item(db, payload.name, payload.notes)


@router.get("/{item_id}", response_model=ItemOut)
def get_item(item_id: int, db: Session = Depends(get_db)):
    return items.get_item(db, item_id)


@router.put("/{item_id}", response_model=ItemOut)
def update_item(item_id: int, payload: ItemWrite, db: Session = Depends(get_db)):
    return items.update_item(db, item_id, payload.name, payload.notes)


@router.post("/{item_id}/toggle-done", response_model=ItemOut)
def toggle_done(item_id: int, db: Session = Depends(get_db)):
    return items.toggle_done(db, item_id)


@router.delete("/{item_id}", status_code=204)
def delete_item(item_id: int, db: Session = Depends(get_db)):
    items.delete_item(db, item_id)
```

#### `app/routers/pages.py`

```python
import time

from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

from app.config import APP_NAME, BASE_DIR

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=BASE_DIR / "app" / "templates")

# Add a page here and it appears in the nav: (key, URL, label)
NAV = [
    ("home", "/", "Home"),
]

templates.env.globals.update(
    app_name=APP_NAME,
    nav=NAV,
    # Changes on every restart, so browsers fetch new CSS/JS after an update.
    static_version=int(time.time()),
)


@router.get("/")
def home_page(request: Request):
    return templates.TemplateResponse(request, "index.html", {"active_page": "home"})
```

#### `app/main.py`

```python
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import APP_NAME, BASE_DIR
from app.errors import InvalidInputError, NotFoundError
from app.routers import items, pages

# Tables are created by Alembic, not here. Run `uv run alembic upgrade head` first.
app = FastAPI(title=APP_NAME)


@app.exception_handler(NotFoundError)
def handle_not_found(_request: Request, exc: NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(InvalidInputError)
def handle_invalid_input(_request: Request, exc: InvalidInputError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


app.include_router(items.router)
app.include_router(pages.router)

app.mount("/static", StaticFiles(directory=BASE_DIR / "app" / "static"), name="static")
```

### Migrations

#### `alembic/env.py`

Replace the generated file. This version takes the database URL and tables from the app, so there is nothing to edit in `alembic.ini`.

```python
from logging.config import fileConfig

from sqlalchemy import create_engine, pool

from alembic import context
from app.config import DATABASE_URL
from app.models import Base

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name)

# A separate engine, so foreign keys stay off while batch mode rebuilds tables.
engine = create_engine(DATABASE_URL, poolclass=pool.NullPool)

with engine.connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,  # SQLite cannot do most ALTER TABLE changes without this
    )
    with context.begin_transaction():
        context.run_migrations()
```

### Frontend

#### `app/templates/base.html`

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{% block title %}{{ app_name }}{% endblock %}</title>
  <link rel="stylesheet" href="/static/style.css?v={{ static_version }}" />
</head>
<body class="{{ active_page }}-page">
  <main class="card">
    <nav class="top-nav">
      {% for key, url, label in nav %}
      <a href="{{ url }}" {% if key == active_page %}class="current" aria-current="page"{% endif %}>{{ label }}</a>
      {% endfor %}
    </nav>

    {% block content %}{% endblock %}
    <p id="message" class="message" role="status"></p>
  </main>

  <script src="/static/common.js?v={{ static_version }}"></script>
  {% block scripts %}{% endblock %}
</body>
</html>
```

#### `app/templates/index.html`

```html
{% extends "base.html" %}

{% block content %}
  <h1>{{ app_name }}</h1>
  <p class="subtitle">Everything you've saved.</p>

  <form id="item-form">
    <label>
      Name
      <input type="text" id="item-name" required />
    </label>
    <label>
      Notes (optional)
      <textarea id="item-notes" rows="3"></textarea>
    </label>
    <button type="submit" class="primary">Add item</button>
  </form>

  <div class="list" id="item-list">
    <p class="empty-state">Loading...</p>
  </div>
{% endblock %}

{% block scripts %}
  <script src="/static/items.js?v={{ static_version }}"></script>
{% endblock %}
```

#### `app/static/common.js`

```javascript
// Call the JSON API. Returns the parsed body, or throws an Error with the server's message.
async function api(path, { method = "GET", body } = {}) {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    throw new Error(typeof detail === "string" ? detail : "Something went wrong.");
  }
  return data;
}

// Create an element. Text is set with textContent, so saved data can never run as HTML.
function el(tag, { text, className, onClick } = {}, children = []) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  if (onClick) node.addEventListener("click", onClick);
  if (tag === "button") node.type = "button";
  node.append(...children);
  return node;
}

function showMessage(text, type = "success") {
  const message = document.getElementById("message");
  message.textContent = text;
  message.className = `message ${type}`;
}

// Run an action and show any error to the user.
async function attempt(action) {
  try {
    await action();
  } catch (err) {
    showMessage(err.message, "error");
  }
}
```

#### `app/static/items.js`

```javascript
const formEl = document.getElementById("item-form");
const nameEl = document.getElementById("item-name");
const notesEl = document.getElementById("item-notes");
const listEl = document.getElementById("item-list");

function renderItem(item) {
  const details = el("div", {}, [el("span", { text: item.name, className: "row-title" })]);
  if (item.notes) details.append(el("p", { text: item.notes, className: "hint" }));

  return el("div", { className: item.is_done ? "row done" : "row" }, [
    details,
    el("div", { className: "row-actions" }, [
      el("button", {
        text: item.is_done ? "Undo" : "Done",
        onClick: () => change(`/items/${item.id}/toggle-done`, "POST"),
      }),
      el("button", {
        text: "Delete",
        onClick: () => {
          if (confirm(`Delete "${item.name}"?`)) change(`/items/${item.id}`, "DELETE");
        },
      }),
    ]),
  ]);
}

async function loadItems() {
  const items = await api("/items");
  listEl.replaceChildren(
    ...(items.length
      ? items.map(renderItem)
      : [el("p", { text: "Nothing here yet.", className: "empty-state" })])
  );
}

function change(path, method) {
  return attempt(async () => {
    await api(path, { method });
    await loadItems();
  });
}

formEl.addEventListener("submit", (event) => {
  event.preventDefault();
  attempt(async () => {
    const item = await api("/items", {
      method: "POST",
      body: { name: nameEl.value, notes: notesEl.value || null },
    });
    formEl.reset();
    showMessage(`Saved "${item.name}".`);
    await loadItems();
  });
});

attempt(loadItems);
```

#### `app/static/style.css`

```css
/* Change these to restyle the whole app. */
:root {
  --page: #f3f4f2;
  --surface: #ffffff;
  --ink: #20251f;
  --muted: #626b60;
  --line: #d5dad2;
  --accent: #3d6447;
  --error: #a1352b;
  --max-width: 760px;
}

* {
  box-sizing: border-box;
}

body {
  margin: 0;
  padding: 48px 20px;
  background: var(--page);
  color: var(--ink);
  font: 16px/1.5 system-ui, sans-serif;
}

.card {
  max-width: var(--max-width);
  margin: 0 auto;
  padding: 32px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 6px;
}

h1 {
  margin: 0;
}

.subtitle,
.hint,
.empty-state {
  margin: 0;
  color: var(--muted);
}

/* --- navigation --- */
.top-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 20px;
  margin-bottom: 24px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--line);
}

.top-nav a {
  color: var(--muted);
  text-decoration: none;
}

.top-nav a:hover,
.top-nav a.current {
  color: var(--accent);
  text-decoration: underline;
}

/* --- forms --- */
form {
  display: grid;
  gap: 14px;
  margin: 24px 0;
}

label {
  display: grid;
  gap: 4px;
}

input,
textarea,
select,
button {
  padding: 8px 12px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface);
  color: inherit;
  font: inherit;
}

button {
  cursor: pointer;
}

button:hover {
  border-color: var(--accent);
}

button.primary {
  justify-self: start;
  border-color: var(--accent);
  background: var(--accent);
  color: #ffffff;
}

/* --- lists --- */
.list {
  display: grid;
  gap: 10px;
}

.row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid var(--line);
  border-radius: 4px;
  overflow-wrap: anywhere;
}

.row-title {
  font-weight: 600;
}

.row.done .row-title {
  color: var(--muted);
  text-decoration: line-through;
}

.row-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
}

/* --- messages --- */
.message.success {
  color: var(--accent);
}

.message.error {
  color: var(--error);
}

/* --- phones --- */
@media (max-width: 480px) {
  body {
    padding: 12px;
  }

  .card {
    padding: 20px;
  }

  .row {
    flex-direction: column;
    align-items: flex-start;
  }
}
```

### Tests

#### `tests/conftest.py`

```python
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


@pytest.fixture
def client():
    """A test client with its own empty in-memory database. Never touches data/."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine)

    def override_get_db():
        with TestSession() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()
    engine.dispose()
```

#### `tests/test_items.py`

```python
def test_home_page_loads(client):
    assert client.get("/").status_code == 200


def test_item_lifecycle(client):
    created = client.post("/api/items", json={"name": "  First   item "})
    assert created.status_code == 201
    assert created.json()["name"] == "First item"
    url = f"/api/items/{created.json()['id']}"

    assert client.put(url, json={"name": "Renamed"}).json()["name"] == "Renamed"
    assert client.post(f"{url}/toggle-done").json()["is_done"] is True
    assert len(client.get("/api/items").json()) == 1

    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404


def test_empty_name_is_rejected(client):
    response = client.post("/api/items", json={"name": "   "})
    assert response.status_code == 400
    assert response.json()["detail"] == "Name cannot be empty."
```

---

## 5. First run

```bash
uv run alembic revision --autogenerate -m "initial schema"
uv run alembic upgrade head
uv run pytest
uv run uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>. Interactive API docs are at `/docs`.

`127.0.0.1` only works on the machine running the app. To reach it from your other devices, use [Tailscale](#tailscale-one-port-per-app).

The template has no login, so anyone who can reach the app can change its data. Avoid `--host 0.0.0.0`, which opens it to your whole network, unless that is acceptable or you have added authentication.

---

## 6. Adding a feature

For a new thing such as `Book`, work from the database outward:

1. **Model:** add `Book` to `app/models.py`.
2. **Migration:** run `uv run alembic revision --autogenerate -m "add books"`, read the generated file, then run `uv run alembic upgrade head`.
3. **Schemas:** add `BookWrite` and `BookOut` to `app/schemas.py`.
4. **Logic:** create `app/books.py`. Raise `NotFoundError` or `InvalidInputError` when something is wrong.
5. **Router:** create `app/routers/books.py` with the prefix `/api/books`, then include it in `app/main.py`.
6. **Page:** add a template, a JavaScript file, a route in `pages.py`, and an entry in `NAV`.
7. **Test:** add `tests/test_books.py`, covering at least one success and one rejected input.

Skip what you don't need. A page with no data only needs step 6, and a background feature may not need a page.

**Adding a required column to a table that already has rows:** give it a `server_default` in the migration, or the upgrade fails:

```python
batch_op.add_column(
    sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false())
)
```

---

## 7. Optional modules

Add only the ones your app needs.

### Docker

#### `Dockerfile`

```dockerfile
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies first, so code changes don't reinstall everything.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

COPY . .

ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
EXPOSE 8000

# Bring the database up to date, then start the server.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
```

#### `docker-compose.yml`

```yaml
services:
  my-app:
    build: .
    container_name: my-app
    # Your own user and group ID (run `id`), so files in ./data stay yours.
    user: "1000:1000"
    ports:
      # 127.0.0.1 keeps the app off the home network. Tailscale runs on the host, so it still reaches it.
      # Change 8002 if another app uses it. Leave the last number as 8000.
      - "127.0.0.1:8002:8000"
    volumes:
      - ./data:/app/data # The database lives on the host and survives rebuilds
    restart: unless-stopped
```

#### `.dockerignore`

```gitignore
.venv/
.git/
__pycache__/
*.pyc
.pytest_cache/
.ruff_cache/
data/
.env
*.log
```

Start or update the app with `docker compose up -d --build`. Back up first if the update includes a migration.

### Tailscale: one port per app

Every app shares the Pi's Tailscale name, and each has its own port. The connection is private to your tailnet and uses HTTPS. The app needs no code for this.

| App | Port on the Pi | Address |
|---|---|---|
| Home page | none, a folder | `https://<pi-name>.<tailnet>.ts.net` |
| Manje Lakay | 8000 | `https://<pi-name>.<tailnet>.ts.net:8444` |
| Finances | 8001 | `https://<pi-name>.<tailnet>.ts.net:8443` |
| My App | 8002 | `https://<pi-name>.<tailnet>.ts.net:8445` |

For each new app, use the next unused port of each kind and add a row here. Once the app is running, connect it from the Pi:

```bash
sudo tailscale serve --bg --https=8445 http://127.0.0.1:8002
```

This survives reboots, so it only has to be run once. `tailscale serve status` shows your Pi's name and every address in use. To remove one app's address, run `sudo tailscale serve --https=8445 off`. Avoid `tailscale serve reset`, which removes all of them.

Then add a link to the home page, a single HTML file at `~/home-page/index.html`. Tailscale serves that folder directly, so there is nothing to restart. Everything in the folder can be opened from your tailnet, so keep only the page's own files there.

Anyone who can reach the Pi on your tailnet can open the app. Add authentication if that includes other people and the app holds anything private. Browsers share cookies between ports on the same name, so give each app's login cookie its own name, such as `my_app_session`.

### Database backups

#### `scripts/backup_db.py`

```python
"""Back up the database. Safe while the app is running.

Run from the project root: uv run python -m scripts.backup_db
"""

import sqlite3
from contextlib import closing
from datetime import datetime

from app.config import DATA_DIR, DB_PATH

BACKUP_DIR = DATA_DIR / "backups"
KEEP_LAST = 14


def backup_database() -> None:
    if not DB_PATH.exists():
        raise SystemExit(f"No database found at {DB_PATH}")

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"{DB_PATH.stem}_{datetime.now():%Y%m%d_%H%M%S}.db"

    # SQLite's backup API, because copying the file mid-write can corrupt the copy.
    with closing(sqlite3.connect(DB_PATH)) as source, closing(sqlite3.connect(target)) as dest:
        source.backup(dest)
    print(f"Backed up to {target}")

    for old in sorted(BACKUP_DIR.glob(f"{DB_PATH.stem}_*.db"))[:-KEEP_LAST]:
        old.unlink()


if __name__ == "__main__":
    backup_database()
```

To run it daily at 3 a.m. on Linux, use `crontab -e` with your own paths (`which uv` shows where uv is):

```text
0 3 * * * cd /path/to/my-app && /home/you/.local/bin/uv run python -m scripts.backup_db
```

To restore, stop the app, copy a backup over `data/my_app.db`, and start the app again.

### One-to-many relationships

For records that belong to another record, as ingredients belong to a recipe:

```python
class Book(Base):
    __tablename__ = "books"

    id = Column(Integer, primary_key=True)
    title = Column(String, nullable=False)
    loans = relationship("Loan", back_populates="book", cascade="all, delete-orphan")


class Loan(Base):
    __tablename__ = "loans"

    id = Column(Integer, primary_key=True)
    book_id = Column(Integer, ForeignKey("books.id"), nullable=False, index=True)
    borrower = Column(String, nullable=False)
    book = relationship("Book", back_populates="loans")
```

The cascade deletes a book's loans along with the book. For many-to-many links that carry their own data, such as a quantity, give the link its own model, as Manje Lakay does with `RecipeIngredient`.

### Import from a URL, with review

Imported data is often slightly wrong, so let the user check it before it is saved:

1. `POST /api/items/import-preview` fetches and parses the page, and returns a draft. It writes nothing to the database.
2. The page shows the draft in an editable form.
3. The user saves it through the normal `POST /api/items`.

Put the fetching and parsing in `app/scraper.py`, and add its libraries with `uv add requests beautifulsoup4`. Always set a timeout on outgoing requests.

### Single-row settings

For settings the user can change inside the app, use a table with exactly one row:

```python
def get_settings(db: Session) -> Settings:
    settings = db.get(Settings, 1)
    if settings is None:
        settings = Settings(id=1)
        db.add(settings)
        db.commit()
    return settings
```

Settings that differ between machines, and secrets, belong in environment variables read by `app/config.py`.

---

## 8. Command reference

| Task | Command |
|---|---|
| Install everything after cloning | `uv sync` |
| Run the app | `uv run uvicorn app.main:app --reload` |
| Add or remove a package | `uv add <name>` / `uv remove <name>` |
| Add a development-only package | `uv add --dev <name>` |
| Upgrade all packages | `uv lock --upgrade && uv sync` |
| Create a migration | `uv run alembic revision --autogenerate -m "message"` |
| Apply migrations | `uv run alembic upgrade head` |
| Undo the last migration | `uv run alembic downgrade -1` |
| Run tests | `uv run pytest` |
| Format and lint | `uv run ruff format . && uv run ruff check --fix .` |
| Back up the database | `uv run python -m scripts.backup_db` |
| Start or update the container | `docker compose up -d --build` |
| Show Tailscale addresses | `tailscale serve status` |

Don't use `pip install` or keep a `requirements.txt`. `pyproject.toml` lists what you asked for, and `uv.lock` records the exact versions.

---

## 9. Conventions

- **One feature, one name.** `app/books.py`, `app/routers/books.py`, `static/books.js` and `/api/books` all belong together.
- **API URLs start with `/api`.** Page URLs then stay free, so `/books` can be a page.
- **Rules live in feature modules,** not in routers or JavaScript.
- **One app, one pair of ports.** Its port on the Pi and its Tailscale port belong to that app only.
- **Every schema change is a migration.** Never edit one that has already run on real data. Add another.
- **Never put saved data into `innerHTML`.** Use `el()` or `textContent`, so text containing HTML can't run as code.
- **Comments explain why,** not what.

Good reasons to outgrow this template: many people writing at once (move to PostgreSQL), public access (add authentication), or a highly interactive interface (consider a frontend framework).
