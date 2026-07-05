import asyncio
from app.modules.auth.services.auth_service import AuthService
from app.shared.database.session import AsyncSessionLocal

async def main():
    async with AsyncSessionLocal() as db:
        svc = AuthService(db)
        try:
            user, tokens = await svc.authenticate_user('demo@smarterp.io', 'Password123')
            print('OK')
            print(user.email)
            print(tokens.access_token[:20])
        except Exception as e:
            print(type(e).__name__, e)

asyncio.run(main())
