import asyncio
import asyncpg
from app.core.config import settings

async def reset():
    conn = await asyncpg.connect(
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
        host=settings.POSTGRES_SERVER,
        database='postgres'
    )
    try:
        # Terminate other connections to the database before dropping
        await conn.execute(f"""
            SELECT pg_terminate_backend(pg_stat_activity.pid)
            FROM pg_stat_activity
            WHERE pg_stat_activity.datname = '{settings.POSTGRES_DB}'
              AND pid <> pg_backend_pid();
        """)
        await conn.execute(f'DROP DATABASE IF EXISTS "{settings.POSTGRES_DB}"')
        await conn.execute(f'CREATE DATABASE "{settings.POSTGRES_DB}"')
        print(f"Database '{settings.POSTGRES_DB}' reset successfully!")
    except Exception as e:
        print(f"Error: {e}")
    finally:
        await conn.close()

if __name__ == "__main__":
    asyncio.run(reset())
