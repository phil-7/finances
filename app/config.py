import os
from pathlib import Path

APP_NAME = "Finances"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
DB_PATH = DATA_DIR / "finances.db"
CSV_DIR = DATA_DIR / "csv"
DATABASE_URL = f"sqlite:///{DB_PATH}"
