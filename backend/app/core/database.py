from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base
from sqlalchemy import text
from app.core.config import settings

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    future=True,
    pool_pre_ping=True
)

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
    """Initializes pgvector extension and creates all database tables."""
    async with engine.begin() as conn:
        # Enable pgvector extension inside PostgreSQL
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
        # Import models so Base.metadata knows about them
        from app.storage.models import Document, DocumentChunk, QueryLog  # noqa
        await conn.run_sync(Base.metadata.create_all)
        # Indexes (idempotent). The GIN expression matches the query in retrieval/vector_search.py.
        # NOTE: no HNSW/IVFFlat on the 2560-dim embedding: pgvector indexes `vector` up to 2000 dims.
        # To index it, store as halfvec (HNSW up to 4000 dims) or use a smaller embedding size.
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_document_chunks_fts "
            "ON document_chunks USING GIN (to_tsvector('english', content));"
        ))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_document_chunks_document_id ON document_chunks (document_id);"
        ))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_chat_messages_session_id ON chat_messages (session_id, created_at);"
        ))
