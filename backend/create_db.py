import asyncio
import asyncpg
from app.core.config import settings

async def create_db():
    # Connect to the default 'postgres' database
    conn = await asyncpg.connect(
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
        host=settings.POSTGRES_SERVER,
        database='postgres'
    )
    try:
        # Check if database exists
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", settings.POSTGRES_DB)
        if not exists:
            # Create the database
            # asyncpg doesn't allow CREATE DATABASE in a transaction, but it's okay here
            await conn.execute(f'CREATE DATABASE "{settings.POSTGRES_DB}"')
            print(f"Database '{settings.POSTGRES_DB}' created successfully!")
        else:
            print(f"Database '{settings.POSTGRES_DB}' already exists.")
    except Exception as e:
        print(f"Error: {e}")
    finally:
        await conn.close()

if __name__ == "__main__":
    asyncio.run(create_db())
