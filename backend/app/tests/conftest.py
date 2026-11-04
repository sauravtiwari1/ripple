import os
import tempfile

os.environ["RIPPLE_DATA_DIR"] = tempfile.mkdtemp(prefix="ripple-test-")
os.environ["RIPPLE_ENV"] = "development"
import pytest
from fastapi.testclient import TestClient

from app.db import Base, engine
from app.main import app
from app.seed import initialize


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    initialize()
    with TestClient(app) as c:
        c.post("/api/demo/session", json={"user_id": "rha-treasurer"})
        yield c


def login(client, user):
    assert client.post("/api/demo/session", json={"user_id": user}).status_code == 200
