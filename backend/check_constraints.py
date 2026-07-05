import asyncio
import asyncpg
from app.core.config import settings

async def check():
    conn = await asyncpg.connect(
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
        host=settings.POSTGRES_SERVER,
        database=settings.POSTGRES_DB
    )
    try:
        rows = await conn.fetch("SELECT conname FROM pg_constraint WHERE conrelid = 'user_company_roles'::regclass")
        print("Constraints on user_company_roles:")
        for row in rows:
            print(f" - {row['conname']}")
    except Exception as e:
        print(f"Error: {e}")
    finally:
        await conn.close()

if __name__ == "__main__":
    asyncio.run(check())
