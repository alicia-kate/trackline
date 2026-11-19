"""Tests run against a real PostgreSQL database that they wipe and rebuild, so point TEST_DATABASE_URL at a throwaway one:

    TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost/trackline_test pytest
"""
import os
import tempfile

import pytest

TEST_URL = os.environ.get("TEST_DATABASE_URL")
if not TEST_URL:
    pytest.skip("Set TEST_DATABASE_URL to a throwaway PostgreSQL database to run these tests.", allow_module_level=True)
os.environ["DATABASE_URL"] = TEST_URL
os.environ["STORAGE_ROOT"] = tempfile.mkdtemp(prefix="trackline-test-")
os.environ["COOKIE_SECURE"] = "false"

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services import masters, users  # noqa: E402

PASSWORD = "Passw0rd!Passw0rd"


@pytest.fixture(scope="session", autouse=True)
def database():
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    command.upgrade(Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini")), "head")
    with SessionLocal() as db:
        for kind, names in {"projects": ["P1", "P2"], "vendors": ["Acme", "Globex"], "sites": ["HQ", "West"], "subsystems": ["Network", "Servers"], "lta_refs": ["LTA-1"]}.items():
            for n in names:
                masters.create(db, None, kind, n, {})
        for name, role in [("admin1", "admin"), ("manager1", "manager"), ("viewer1", "viewer")]:
            users.create(db, None, name, role, PASSWORD, must_change=False)
        users.create(db, None, "oic1", "oic", PASSWORD, must_change=False, projects=["P1"])
        db.commit()
    yield


def _login(name: str) -> TestClient:
    c = TestClient(app, headers={"X-Requested-With": "test"})
    r = c.post("/api/auth/login", json={"username": name, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture(scope="session")
def admin():
    return _login("admin1")


@pytest.fixture(scope="session")
def manager():
    return _login("manager1")


@pytest.fixture(scope="session")
def oic():
    return _login("oic1")


@pytest.fixture(scope="session")
def viewer():
    return _login("viewer1")
