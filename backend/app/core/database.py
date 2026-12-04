from pathlib import Path
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base
from sqlalchemy.pool import NullPool
from app.core.config import settings

# SQLite lives in a single local file: no Docker, no database server.
if settings.DATABASE_URL.startswith("sqlite"):
    _db_file = settings.DATABASE_URL.split("///", 1)[-1]
    if _db_file and _db_file != ":memory:":
        Path(_db_file).parent.mkdir(parents=True, exist_ok=True)

# NullPool: opening a local SQLite file is microseconds, and it avoids connections crossing event loops.
_pool = {"poolclass": NullPool} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_async_engine(settings.DATABASE_URL, echo=False, future=True, **_pool)


@event.listens_for(engine.sync_engine, "connect")
def _sqlite_pragmas(dbapi_conn, _record):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.close()


AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False
)

Base = declarative_base()


async def get_db():
    """Dependency for yielding an async database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def init_db():
    """Creates all tables, indexes and the FTS5 keyword index."""
    async with engine.begin() as conn:
        # Import models so Base.metadata knows about them
        from app.storage.models import Document, DocumentChunk, QueryLog  # noqa
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_document_chunks_document_id ON document_chunks (document_id)"
        ))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_chat_messages_session_id ON chat_messages (session_id, created_at)"
        ))
        # Keyword search: standalone FTS5 table kept in sync by the ingestion/delete code paths
        await conn.execute(text(
            "CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5("
            "content, chunk_id UNINDEXED, document_id UNINDEXED, tokenize='porter unicode61')"
        ))
