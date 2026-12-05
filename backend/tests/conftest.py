import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobfit.config import Settings
from jobfit.llm import MockLLM
from jobfit.main import create_app


class CountingProvider(MockLLM):
    def __init__(self):
        self.calls = 0

    def requirements(self, description):
        self.calls += 1
        return super().requirements(description)


@pytest.fixture
def provider():
    return CountingProvider()


@pytest.fixture
def settings(tmp_path):
    return Settings(jobfit_mode="demo", jobfit_db_path=tmp_path / "test.sqlite3")


@pytest.fixture
def client(settings, provider):
    with TestClient(create_app(settings, provider), base_url="http://127.0.0.1") as session:
        yield session


@pytest.fixture
def corpus():
    path = Path(__file__).resolve().parents[2] / "evaluation" / "synthetic_cases.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def confirmed(client, corpus):
    response = client.put("/api/profile", json={"confirmed": True, "needs_sponsorship": "yes", "facts": corpus["profile"]})
    assert response.status_code == 200, response.text
    return response.json()
