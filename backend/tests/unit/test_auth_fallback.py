import pytest

from app.modules.auth.services.auth_service import AuthService


class BrokenAsyncSession:
    async def execute(self, *args, **kwargs):
        raise RuntimeError("database unavailable")

    async def commit(self):
        raise RuntimeError("database unavailable")

    async def flush(self):
        raise RuntimeError("database unavailable")

    async def refresh(self, *args, **kwargs):
        raise RuntimeError("database unavailable")


@pytest.mark.asyncio
async def test_demo_login_falls_back_when_database_is_unavailable():
    service = AuthService(db=BrokenAsyncSession())

    tokens = await service.authenticate_user("demo@smarterp.io", "Password123")

    assert tokens.access_token
    assert tokens.refresh_token

    user = await service.user_repo.get_by_email("demo@smarterp.io")
    assert user is not None
    assert user.email == "demo@smarterp.io"
