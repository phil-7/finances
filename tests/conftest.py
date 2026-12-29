import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import csv_files
from app.database import Base, enable_foreign_keys, get_db
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A test client with its own empty in-memory database. Never touches data/."""
    monkeypatch.setattr(csv_files, "CSV_DIR", tmp_path / "csv")
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    event.listen(engine, "connect", enable_foreign_keys)
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(autoflush=False, bind=engine)

    def override_get_db():
        with TestSession() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def add(client):
    """Create a record through the API, filling in whatever the test doesn't care about."""
    defaults = {
        "incomes": {
            "name": "Job",
            "tax_type": "pre-tax",
            "frequency": "salary",
            "amount": 78000,
        },
        "bills": {
            "name": "Rent",
            "kind": "bill",
            "tax_type": "post-tax",
            "mode": "fixed",
            "value": 1000,
        },
        "savings": {
            "name": "Fund",
            "period": "monthly",
            "tax_type": "post-tax",
            "mode": "fixed",
            "value": 100,
        },
        "charges": {"category": "Gas", "amount": 30, "date": "2026-03-01"},
    }

    def _add(feature, **fields):
        response = client.post(f"/api/{feature}", json={**defaults[feature], **fields})
        assert response.status_code == 201, response.text
        return response.json()

    return _add
