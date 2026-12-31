from __future__ import annotations

import os
import tempfile
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

# Configure isolated SQLite DB before importing app
_TMP_DB = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_TMP_DB.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB.name}"
os.environ["APP_ENV"] = "test"
os.environ["SSRF_BLOCK_PRIVATE_IPS"] = "true"
os.environ["ALLOW_LOCAL_OLLAMA"] = "false"

from backend.app.core.config import get_settings  # noqa: E402
from backend.app.core.database import SessionLocal, init_db  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.repositories.seed import seed_builtin_data  # noqa: E402

get_settings.cache_clear()
init_db()
with SessionLocal() as _db:
    seed_builtin_data(_db)


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    with TestClient(app) as tc:
        yield tc
