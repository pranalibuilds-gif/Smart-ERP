import asyncio
from sqlalchemy import select
from app.shared.database.session import AsyncSessionLocal
from app.modules.auth.models import User

async def main():
    async with AsyncSessionLocal() as db:
        res = await db.execute(select(User).where(User.email == 'demo@smarterp.io'))
        user = res.scalar_one_or_none()
        print('user_exists', user is not None)
        if user:
            print('active', user.is_active)
            print('email', user.email)
            print('hash_prefix', user.hashed_password[:40])

asyncio.run(main())
