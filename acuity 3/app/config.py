import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"
MIGRATIONS_DIR = BASE_DIR / "migrations"

APP_NAME = "ACUITY"
HOST = os.getenv("ACUITY_HOST", "127.0.0.1")
PORT = int(os.getenv("ACUITY_PORT", "8000"))
DATABASE_PATH = Path(os.getenv("ACUITY_DB", str(DATA_DIR / "acuity.db")))

SESSION_COOKIE = "acuity_session"
SESSION_TTL_SECONDS = int(os.getenv("ACUITY_SESSION_TTL_SECONDS", str(8 * 60 * 60)))
COOKIE_SECURE = os.getenv("ACUITY_COOKIE_SECURE", "0") == "1"

PASSWORD_ITERATIONS = int(os.getenv("ACUITY_PASSWORD_ITERATIONS", "390000"))
APP_SECRET = os.getenv("ACUITY_SECRET_KEY", "dev-only-change-this-secret-before-production")

JSON_MAX_BYTES = int(os.getenv("ACUITY_JSON_MAX_BYTES", str(1024 * 1024)))

DEFAULT_ADMIN_EMAIL = os.getenv("ACUITY_ADMIN_EMAIL", "admin@acuity.local")
DEFAULT_ADMIN_PASSWORD = os.getenv("ACUITY_ADMIN_PASSWORD", "ChangeMe!123")
