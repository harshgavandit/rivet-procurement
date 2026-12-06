import os

import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from backend import config
from backend.api import app
from backend.db import migrate
from backend.seed import DEMO_PASSWORD, seed


@pytest.fixture(scope="module")
def client():
    if os.getenv("RIVET_RUN_POSTGRES_TESTS") != "1":
        pytest.skip("Set RIVET_RUN_POSTGRES_TESTS=1 with an isolated database")
    assert not config.LIVE, "Run integration tests with AI_MODE=demo"
    assert conninfo_to_dict(config.DATABASE_URL)["dbname"].endswith("_test"), "Point tests at a dedicated *_test database"
    assert conninfo_to_dict(config.BOOTSTRAP_URL)["dbname"].endswith("_test")
    migrate()
    seed()
    with TestClient(app) as browser:
        yield browser


@pytest.fixture(scope="module")
def roles(client):
    users = {}
    for name, email in {"buyer": "buyer@meridian.example", "employee": "employee@meridian.example",
                        "approver": "reviewer@meridian.example", "admin": "admin@meridian.example",
                        "super": "platform@rivet.example", "other": "buyer@keystone.example"}.items():
        organization = None if name == "super" else "keystone" if name == "other" else "meridian"
        auth = client.post("/api/auth/login", json={"organization": organization, "email": email, "password": DEMO_PASSWORD})
        assert auth.status_code == 200, auth.text
        headers = {"Authorization": "Bearer " + auth.json()["token"]}
        users[name] = headers, client.get("/api/me", headers=headers).json()
    return users
