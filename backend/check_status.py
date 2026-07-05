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
        version = await conn.fetchval("SELECT version_num FROM alembic_version")
        print(f"Current migration version: {version}")

        tables = await conn.fetch("SELECT tablename FROM pg_catalog.pg_tables WHERE schemaname = 'public'")
        print("Tables in public schema:")
        for table in tables:
            print(f" - {table['tablename']}")

        if any(t['tablename'] == 'user_company_roles' for t in tables):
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
