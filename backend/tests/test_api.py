"""
API integration tests for EduMotion AI using FastAPI TestClient and an isolated SQLite async DB.
"""
import os
import sys
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.main import app
from app.database import Base, get_db


@pytest.fixture
def client(tmp_path):
    db_file = tmp_path / "test_edumotion.db"
    test_engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", future=True)
    TestSessionLocal = sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False,
    )

    import asyncio

    async def init_models():
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init_models())

    async def override_get_db():
        async with TestSessionLocal() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise
            finally:
                await session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    asyncio.run(test_engine.dispose())


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_auth_and_project_lifecycle(client):
    # Register user A
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "teacher_a@example.com",
            "username": "teachera",
            "password": "strongpassword123",
            "full_name": "Prof. A",
        },
    )
    assert reg.status_code == 201, reg.text
    assert reg.json()["email"] == "teacher_a@example.com"

    # Duplicate registration fails
    dup = client.post(
        "/api/v1/auth/register",
        json={
            "email": "teacher_a@example.com",
            "username": "teachera",
            "password": "strongpassword123",
        },
    )
    assert dup.status_code == 400

    # Login user A
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "teacher_a@example.com", "password": "strongpassword123"},
    )
    assert login.status_code == 200
    token_a = login.json()["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # Me endpoint
    me = client.get("/api/v1/auth/me", headers=headers_a)
    assert me.status_code == 200
    assert me.json()["username"] == "teachera"

    # Unauthenticated request rejected
    assert client.get("/api/v1/projects").status_code == 401

    # Empty projects list initially
    empty_list = client.get("/api/v1/projects", headers=headers_a)
    assert empty_list.status_code == 200
    assert empty_list.json() == []

    # Create project
    created = client.post(
        "/api/v1/projects",
        json={"title": "Thermodynamics 101", "description": "First law"},
        headers=headers_a,
    )
    assert created.status_code == 201
    proj_id = created.json()["id"]
    assert created.json()["status"] == "pending"

    # Process without audio returns 422
    proc = client.post(f"/api/v1/projects/{proj_id}/process", headers=headers_a)
    assert proc.status_code == 422

    # Register & login user B -> verify ownership enforcement
    client.post(
        "/api/v1/auth/register",
        json={"email": "teacher_b@example.com", "username": "teacherb", "password": "strongpassword123"},
    )
    token_b = client.post(
        "/api/v1/auth/login",
        json={"email": "teacher_b@example.com", "password": "strongpassword123"},
    ).json()["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    assert client.get(f"/api/v1/projects/{proj_id}", headers=headers_b).status_code == 403
    assert client.delete(f"/api/v1/projects/{proj_id}", headers=headers_b).status_code == 403

    # Update project as owner A
    updated = client.patch(
        f"/api/v1/projects/{proj_id}",
        json={"title": "Thermodynamics 102"},
        headers=headers_a,
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Thermodynamics 102"

    # Delete project as owner A
    deleted = client.delete(f"/api/v1/projects/{proj_id}", headers=headers_a)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/projects/{proj_id}", headers=headers_a).status_code == 404


def test_knowledge_and_flow_endpoints(client):
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "knowledge@example.com",
            "username": "knowledgeuser",
            "password": "strongpassword123",
        },
    )
    token = client.post(
        "/api/v1/auth/login",
        json={"email": "knowledge@example.com", "password": "strongpassword123"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        "/api/v1/projects",
        json={
            "title": "Neural Networks",
            "knowledge_config": {"web_research_enabled": False, "max_web_sources": 4},
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    assert created.json()["knowledge_config"] == {
        "web_research_enabled": False,
        "max_web_sources": 4,
    }

    status = client.get(f"/api/v1/projects/{project_id}/knowledge", headers=headers)
    assert status.status_code == 200
    assert status.json()["document_count"] == 0
    assert status.json()["chunk_count"] == 0
    assert status.json()["web_research_enabled"] is False

    documents = client.get(f"/api/v1/projects/{project_id}/documents", headers=headers)
    assert documents.status_code == 200
    assert documents.json() == []

    prompts = client.get(f"/api/v1/projects/{project_id}/flow/prompts", headers=headers)
    assert prompts.status_code == 200
    assert len(prompts.json()["character_prompts"]) == 9
    assert len(prompts.json()["broll_shots"]) == 1

    updated = client.patch(
        f"/api/v1/projects/{project_id}",
        json={"knowledge_config": {"web_research_enabled": True, "max_web_sources": 8}},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["knowledge_config"]["max_web_sources"] == 8
