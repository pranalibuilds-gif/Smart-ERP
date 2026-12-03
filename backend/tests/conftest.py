import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text


os.environ["DATABASE_URL"] = (
    "postgresql+psycopg://postgres@127.0.0.1:55432/smarterp_test"
)

from app.core.database import Base, SessionLocal, engine
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def reset_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session
        session.rollback()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
