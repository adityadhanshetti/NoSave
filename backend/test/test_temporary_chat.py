import pytest
import os
import shutil
import time
from datetime import datetime, timezone, timedelta
from httpx import AsyncClient, ASGITransport
from sqlalchemy import text

from app.main import app
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.temporary.manager import temporary_session_manager, TemporarySession, TemporaryDocument

@pytest.mark.asyncio
async def test_temporary_session_creation_and_attributes():
    """Verify unique temporary session ID, temporary=true, and token generation."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post("/api/temp-chat", json={"ttl_minutes": 15})
        assert res.status_code == 201, res.text
        data = res.json()

        assert "session_id" in data
        assert data["session_id"].startswith("temp_")
        assert data["temporary"] is True
        assert data["ttl_minutes"] == 15
        assert "session_token" in data
        assert len(data["session_token"]) > 16

        session_id = data["session_id"]
        token = data["session_token"]

        # Fetch status with valid token
        status_res = await client.get(
            f"/api/temp-chat/{session_id}",
            headers={"X-Session-Token": token}
        )
        assert status_res.status_code == 200
        status_data = status_res.json()
        assert status_data["session_id"] == session_id
        assert status_data["temporary"] is True
        assert status_data["message_count"] == 0

        # Verify access with invalid token is rejected with 403 Forbidden
        unauth_res = await client.get(
            f"/api/temp-chat/{session_id}",
            headers={"X-Session-Token": "invalid_token_123"}
        )
        assert unauth_res.status_code == 403

        # Clean up
        await client.delete(
            f"/api/temp-chat/{session_id}",
            headers={"X-Session-Token": token}
        )


@pytest.mark.asyncio
async def test_isolation_from_permanent_chats_and_database():
    """Verify temporary chats are never listed in normal chats or allowed in permanent persistence."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Create temporary chat
        res = await client.post("/api/temp-chat", json={"ttl_minutes": 20})
        assert res.status_code == 201
        data = res.json()
        temp_id = data["session_id"]
        token = data["session_token"]

        # 1. Normal chats listing MUST NOT include temporary session
        chats_res = await client.get("/api/chats")
        assert chats_res.status_code == 200
        normal_chats = chats_res.json()
        assert not any(c["id"] == temp_id for c in normal_chats)

        # 2. Accessing temp chat via permanent chats endpoint must be blocked
        blocked_get = await client.get(f"/api/chats/{temp_id}")
        assert blocked_get.status_code == 404

        # 3. Permanent query endpoints must block temp_ session IDs at service level
        blocked_query = await client.post(
            "/api/query/text",
            data={"query": "Test blocked query", "session_id": temp_id}
        )
        assert blocked_query.status_code == 400
        assert "temporary" in blocked_query.text.lower() or "policy" in blocked_query.text.lower()

        # Clean up
        await client.delete(f"/api/temp-chat/{temp_id}", headers={"X-Session-Token": token})


@pytest.mark.asyncio
async def test_zero_permanent_storage_policy():
    """Verify messages and temporary files are NEVER written to PostgreSQL or ./data/uploads/."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Create temporary chat
        res = await client.post("/api/temp-chat", json={"ttl_minutes": 10})
        assert res.status_code == 201
        data = res.json()
        temp_id = data["session_id"]
        token = data["session_token"]

        # 2. Upload an ephemeral document
        dummy_content = b"Confidential Project Falcon: Secret launch date is November 12th."
        upload_res = await client.post(
            f"/api/temp-chat/{temp_id}/upload",
            files={"file": ("falcon_secret.txt", dummy_content, "text/plain")},
            headers={"X-Session-Token": token}
        )
        assert upload_res.status_code == 201, upload_res.text
        upload_data = upload_res.json()
        assert upload_data["data"]["filename"] == "falcon_secret.txt"
        assert upload_data["data"]["chunks_count"] > 0

        # Check status contains the in-memory document
        status_res = await client.get(
            f"/api/temp-chat/{temp_id}",
            headers={"X-Session-Token": token}
        )
        status_data = status_res.json()
        assert status_data["document_count"] == 1
        assert status_data["documents"][0]["filename"] == "falcon_secret.txt"

        # 3. Query PostgreSQL directly to ensure ZERO persistence
        from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
        from sqlalchemy.orm import sessionmaker

        test_engine = create_async_engine(settings.DATABASE_URL)
        TestSession = sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
        try:
            async with TestSession() as db:
                # Check chat_sessions table
                sess_check = await db.execute(
                    text("SELECT count(*) FROM chat_sessions WHERE id = :id"),
                    {"id": temp_id}
                )
                assert sess_check.scalar() == 0, "Temporary session was found in chat_sessions table!"

                # Check chat_messages table
                msg_check = await db.execute(
                    text("SELECT count(*) FROM chat_messages WHERE session_id = :id"),
                    {"id": temp_id}
                )
                assert msg_check.scalar() == 0, "Temporary messages were found in chat_messages table!"

                # Check documents table
                doc_check = await db.execute(
                    text("SELECT count(*) FROM documents WHERE filename = :fn"),
                    {"fn": "falcon_secret.txt"}
                )
                assert doc_check.scalar() == 0, "Ephemeral document was persisted in documents table!"

                # Check document_chunks table
                chunk_check = await db.execute(
                    text("SELECT count(*) FROM document_chunks WHERE content LIKE :q"),
                    {"q": "%Project Falcon%"}
                )
                assert chunk_check.scalar() == 0, "Ephemeral chunks were persisted in document_chunks table!"
        finally:
            await test_engine.dispose()

        # 4. Verify permanent uploads folder has NO trace of the file
        permanent_upload_path = os.path.join(settings.UPLOAD_DIR, "falcon_secret.txt")
        assert not os.path.exists(permanent_upload_path)

        # 5. Verify file was placed ONLY in isolated temp directory
        temp_dir = os.path.join(settings.TEMP_SESSIONS_DIR, temp_id)
        assert os.path.exists(temp_dir)
        temp_files = os.listdir(temp_dir)
        assert any(f.endswith("falcon_secret.txt") for f in temp_files)

        # Clean up
        await client.delete(f"/api/temp-chat/{temp_id}", headers={"X-Session-Token": token})


@pytest.mark.asyncio
async def test_explicit_deletion_purges_all_traces():
    """Verify ending a temporary chat deletes memory structures and removes disk directories."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Create session
        res = await client.post("/api/temp-chat", json={"ttl_minutes": 10})
        assert res.status_code == 201
        data = res.json()
        temp_id = data["session_id"]
        token = data["session_token"]

        # Add a dummy file
        await client.post(
            f"/api/temp-chat/{temp_id}/upload",
            files={"file": ("purge_me.txt", b"To be destroyed immediately.", "text/plain")},
            headers={"X-Session-Token": token}
        )

        session_folder = os.path.join(settings.TEMP_SESSIONS_DIR, temp_id)
        assert os.path.exists(session_folder)
        assert (await temporary_session_manager.get_session(temp_id)) is not None

        # Delete session
        del_res = await client.delete(
            f"/api/temp-chat/{temp_id}",
            headers={"X-Session-Token": token}
        )
        assert del_res.status_code == 200
        assert del_res.json()["status"] == "deleted"
        assert del_res.json()["success"] is True

        # Verify manager in-memory session is gone
        assert (await temporary_session_manager.get_session(temp_id)) is None

        # Verify disk directory is completely deleted
        assert not os.path.exists(session_folder)

        # Subsequent GET returns 404
        get_res = await client.get(
            f"/api/temp-chat/{temp_id}",
            headers={"X-Session-Token": token}
        )
        assert get_res.status_code == 404


@pytest.mark.asyncio
async def test_ttl_expiration_cleanup():
    """Verify expired temporary sessions are cleaned up automatically by TTL background logic."""
    # Create an expired session directly in manager
    session = await temporary_session_manager.create_session(ttl_minutes=1)
    temp_id = session.session_id
    session_dir = str(session.temp_dir)

    # Write a test file in its temporary folder
    test_file = os.path.join(session_dir, "expired.txt")
    with open(test_file, "w") as f:
        f.write("I am about to expire")
    assert os.path.exists(test_file)

    # Force expiration timestamp into the past
    session.last_accessed_at = datetime.now(timezone.utc) - timedelta(minutes=5)

    # Run cleanup
    await temporary_session_manager.cleanup_expired_sessions()

    # Verify session is wiped from memory
    assert (await temporary_session_manager.get_session(temp_id)) is None

    # Verify directory is deleted from disk
    assert not os.path.exists(session_dir)


@pytest.mark.asyncio
async def test_startup_crash_orphan_directory_cleanup():
    """Verify abandoned disk folders from a prior crash are purged on startup cleanup."""
    # Simulate an orphaned directory left by a server crash
    orphan_dir = os.path.join(settings.TEMP_SESSIONS_DIR, "temp_crashed_session_9999")
    os.makedirs(orphan_dir, exist_ok=True)
    orphan_file = os.path.join(orphan_dir, "crash_dump.txt")
    with open(orphan_file, "w") as f:
        f.write("crash remnants")
    assert os.path.exists(orphan_file)

    # Run cleanup of orphaned directories
    temporary_session_manager.cleanup_orphaned_directories()

    # Verify directory was completely removed
    assert not os.path.exists(orphan_dir)


@pytest.mark.asyncio
async def test_unauthorized_token_access_protection():
    """Verify other users cannot access, upload, or delete a session without the matching token."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Create session
        res = await client.post("/api/temp-chat", json={"ttl_minutes": 10})
        assert res.status_code == 201
        data = res.json()
        temp_id = data["session_id"]
        token = data["session_token"]
        bad_token = "wrong_token_abcdef123456"

        # 1. Status with bad token -> 403 Forbidden
        status_bad = await client.get(
            f"/api/temp-chat/{temp_id}",
            headers={"X-Session-Token": bad_token}
        )
        assert status_bad.status_code == 403

        # 2. Upload with bad token -> 403 Forbidden
        upload_bad = await client.post(
            f"/api/temp-chat/{temp_id}/upload",
            files={"file": ("hack.txt", b"evil data", "text/plain")},
            headers={"X-Session-Token": bad_token}
        )
        assert upload_bad.status_code == 403

        # 3. Delete with bad token -> 403 Forbidden
        delete_bad = await client.delete(
            f"/api/temp-chat/{temp_id}",
            headers={"X-Session-Token": bad_token}
        )
        assert delete_bad.status_code == 403

        # 4. Correct token deletion succeeds
        delete_good = await client.delete(
            f"/api/temp-chat/{temp_id}",
            headers={"X-Session-Token": token}
        )
        assert delete_good.status_code == 200


@pytest.mark.asyncio
async def test_in_memory_temporary_rag_similarity():
    """Verify that ephemeral documents can be indexed and searched in memory without touching pgvector."""
    session = await temporary_session_manager.create_session(ttl_minutes=15)
    temp_id = session.session_id

    # Create dummy embeddings
    vector_a = [1.0, 0.0, 0.0]
    vector_b = [0.0, 1.0, 0.0]

    doc = TemporaryDocument(
        doc_id="tdoc_test_1",
        filename="project_metrics.txt",
        file_type="document",
        file_path=session.temp_dir / "project_metrics.txt",
        file_size_bytes=120,
        chunks=[
            {
                "id": "c1",
                "content": "Quarterly revenue grew by 45 percent.",
                "chunk_type": "text",
                "embedding": vector_a,
                "metadata": {}
            },
            {
                "id": "c2",
                "content": "Server latency reduced to 12 milliseconds.",
                "chunk_type": "text",
                "embedding": vector_b,
                "metadata": {}
            }
        ]
    )
    session.add_document(doc)

    # Search with vector close to vector_a
    results = session.search_temporary_chunks(query_embedding=[0.95, 0.05, 0.0], top_k=2)
    assert len(results) == 2
    assert results[0]["id"] == "c1"
    assert results[0]["cosine_score"] > 0.9
    assert "revenue" in results[0]["content"]

    # Purge
    await temporary_session_manager.delete_session(temp_id, token=session.session_token)


@pytest.mark.asyncio
async def test_use_documents_toggle_option():
    """Verify user can toggle between using uploaded documents or chatting directly with model."""
    from app.rag.orchestrator import rag_orchestrator

    # 1. Orchestrator test when use_documents is False
    async with AsyncSessionLocal() as db:
        plan_no_docs = await rag_orchestrator.prepare_execution_plan(
            query="Tell me about company quarterly revenue",
            db=db,
            use_documents=False
        )
        assert plan_no_docs["is_rag"] is False
        assert plan_no_docs["route"] == "direct_no_docs"
        assert len(plan_no_docs["sources"]) == 0

        # 2. Orchestrator test when document_id is "none"
        plan_none_doc = await rag_orchestrator.prepare_execution_plan(
            query="Tell me about company quarterly revenue",
            db=db,
            document_id="none",
            use_documents=True
        )
        assert plan_none_doc["is_rag"] is False
        assert plan_none_doc["route"] == "direct_no_docs"
        assert len(plan_none_doc["sources"]) == 0

    # 3. HTTP Endpoint test with use_documents=false
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Create temp session
        create_res = await client.post("/api/temp-chat", json={"ttl_minutes": 10})
        sess_data = create_res.json()
        temp_id = sess_data["session_id"]
        token = sess_data["session_token"]

        # Call stream with use_documents=false
        stream_res = await client.post(
            f"/api/temp-chat/{temp_id}/query/stream",
            data={
                "query": "Hello without docs",
                "use_documents": "false"
            },
            headers={"X-Session-Token": token}
        )
        assert stream_res.status_code == 200
        text_body = stream_res.text
        assert "direct_no_docs" in text_body

        # Clean up
        await client.delete(f"/api/temp-chat/{temp_id}", headers={"X-Session-Token": token})


@pytest.mark.asyncio
async def test_undefined_session_id_graceful_handling():
    """Verify that requests with 'undefined' or 'null' session IDs are handled gracefully without 404 or crashes."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # GET /api/temp-chat/undefined
        res = await client.get("/api/temp-chat/undefined")
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is False
        assert data["temporary"] is True
        assert data["messages"] == []

        # GET /api/temp-chat/null
        res_null = await client.get("/api/temp-chat/null")
        assert res_null.status_code == 200
        assert res_null.json()["messages"] == []

        # DELETE /api/temp-chat/undefined
        del_res = await client.delete("/api/temp-chat/undefined")
        assert del_res.status_code == 200
        assert del_res.json()["success"] is True



