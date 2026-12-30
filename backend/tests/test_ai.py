"""Project credentials, model selection and static-only checks."""
import zipfile
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import select

from app.api.deps import get_current_user
from app.core import llm, repair
from app.core.config import settings
from app.main import app
from app.models.doc_chunk import DocChunk
from app.models.project import Project
from app.models.snapshot import Snapshot
from app.models.user import User


@pytest.mark.asyncio
async def test_credentials_and_reindex(test_db, tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(settings, "AI_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "OPENAI_API_KEY", None)
    secret = "fake-key-never-return"
    async with test_db() as db:
        owner = User(email="owner@example.org", password_hash="x")
        db.add(owner)
        await db.flush()
        project = Project(name="demo", user_id=owner.id)
        db.add(project)
        await db.flush()
        path = tmp_path / "src.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(".README.md", "hidden")
            archive.writestr("README.md", "example")
        snap = Snapshot(project_id=project.id, tree=[{"path": "README.md"}], file_count=1,
                        archive_path=str(path), total_bytes=7, sha256="example")
        db.add(snap)
        await db.commit()
        url = f"/projects/{project.id}/ai"
        key_url = url + "/keys/openai"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
            app.dependency_overrides[get_current_user] = lambda: User(id=owner.id + 1)
            assert (await api.put(key_url, json={"api_key": secret})).status_code == 404
            app.dependency_overrides[get_current_user] = lambda: owner
            invalid = await api.put(key_url, json={"api_key": [secret]})
            assert invalid.status_code == 422 and secret not in invalid.text
            saved = await api.put(key_url, json={"api_key": secret})
            assert saved.status_code == 204 and not saved.content
            await db.refresh(project)
            assert secret not in project.openai_key
            assert llm.credential(project, "openai").get_secret_value() == secret
            info = await api.get(url)
            assert secret not in info.text and project.openai_key not in info.text
            assert info.json()["keys"]["openai"]["saved"]
            with patch("app.core.llm.test_credential", new_callable=AsyncMock) as probe:
                assert (await api.post(key_url + "/test")).status_code == 204
                probe.assert_awaited_once()
            models = dict(chat_model="gpt-4.1-mini", embedding_model=project.embedding_model)
            with patch("app.core.rag.embed_texts", new_callable=AsyncMock) as embed:
                assert (await api.put(url, json=models)).status_code == 200
                embed.assert_not_awaited()
                models["auto_index"] = True
                models["embedding_model"] = "text-embedding-3-small"
                embed.return_value = [[0.1] * 768]
                assert (await api.put(url, json=models)).status_code == 200
                embed.assert_awaited_once()
                assert embed.await_args.args[0] == ["example"]
                monkeypatch.setattr(settings, "GEMINI_API_KEY", "fake")
                embed.side_effect = llm.ProviderError("No vectors")
                models["embedding_model"] = "gemini-embedding-2"
                # A background failure must leave old vectors intact but invisible to the new model.
                assert (await api.put(url, json=models)).status_code == 200
                status = (await api.get(f"/projects/{project.id}/rag/status")).json()
                assert status["status"] == "failed" and status["indexed_chunks"] == 0
            await db.refresh(project)
            assert project.embedding_model == "gemini-embedding-2"
            assert (await db.scalar(select(DocChunk))).embedding_model == "text-embedding-3-small"
            assert (await api.delete(key_url)).status_code == 204
            await db.refresh(project)
            assert project.openai_key is None
            assert secret not in caplog.text


@pytest.mark.parametrize("provider", ["gemini", "openai"])
@pytest.mark.asyncio
async def test_output_retry_and_redaction(provider, monkeypatch):
    key = SecretStr("sensitive-value")
    model = llm.CHAT_MODELS[provider][0]
    client = MagicMock()
    monkeypatch.setattr(llm, "_chat", lambda *args: client)
    invoke = AsyncMock(side_effect=[{}, {"patched_code": "x=2", "root_cause": "wrong value"}])
    client.with_structured_output.return_value.ainvoke = invoke
    assert (await llm.generate_patch(model, key, "sample")).patched_code == "x=2"
    assert invoke.await_count == 2
    invoke.side_effect = [{"root_cause": ""}, {}]
    with pytest.raises(llm.ProviderError, match="twice"):
        await llm.generate_patch(model, key, "sample")
    assert invoke.await_count == 4
    invoke.side_effect = RuntimeError(key.get_secret_value())
    with pytest.raises(llm.ProviderError) as failure:
        await llm.generate_patch(model, key, "sample")
    assert key.get_secret_value() not in str(failure.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("provider,status,body,reason,code", [
    ("gemini", 400, {"status": "INVALID_ARGUMENT", "details": [{"reason": "API_KEY_INVALID"}]},
     "Invalid API key", "API_KEY_INVALID"),
    ("gemini", 503, {"status": "UNAVAILABLE"}, "Service unavailable", "UNAVAILABLE"),
    ("openai", 429, {"code": "insufficient_quota"}, "Quota exhausted", "insufficient_quota"),
])
async def test_chat_reason_through_real_adapters(monkeypatch, caplog, provider, status, body, reason, code):
    import httpx2

    async def send(self, request, **kwargs):
        transport = httpx2 if isinstance(request, httpx2.Request) else httpx
        error = {**body, "message": "private-key private-prompt"}
        return transport.Response(status, request=request, json={"error": error})

    for transport in (httpx, httpx2):
        monkeypatch.setattr(transport.AsyncClient, "send", send)
    model = llm.CHAT_MODELS[provider][0]
    with pytest.raises(llm.ProviderError) as failure:
        await llm.generate_patch(model, SecretStr("private-key"), "private-prompt")
    assert reason in str(failure.value)
    assert code in caplog.text and model in caplog.text and str(status) in caplog.text
    assert "private-" not in str(failure.value) + caplog.text


@pytest.mark.asyncio
async def test_unknown_reason_redacted_for_key_check_and_embedding(monkeypatch, caplog):
    async def send(self, request, **kwargs):
        return httpx.Response(429, request=request, json={
            "error": {"details": [{"reason": "private-code"}], "message": "private-message"}
        })

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "private-key")
    with pytest.raises(llm.ProviderError, match="Rate or quota limit reached") as key:
        await llm.test_credential("gemini", SecretStr("private-key"))
    with pytest.raises(llm.TransientEmbeddingError, match="Rate or quota limit reached") as embed:
        await llm.embed_texts(["private-text"], project=Project(embedding_model="gemini-embedding-2"),
                              task_type="RETRIEVAL_QUERY")
    assert "private-" not in caplog.text + str(key.value) + str(embed.value)


def test_unavailable_and_skipped_analysis(monkeypatch):
    assert repair.verify_patched_code("demo.go", "package main")[0] == "unverified"
    monkeypatch.setattr(repair, "ANALYZER_SCRIPT", "absent")
    assert repair.verify_patched_code("demo.js", "const x=1")[0] == "unverified"


@pytest.mark.asyncio
async def test_no_change_is_a_failure(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "fake")
    project = Project(chat_model=llm.CHAT_MODELS["gemini"][0])
    args = dict(original_code="x = 1", file_path="f.py", line_num=1, sliced={}, related_docs=[],
                error_title="incorrect x", stack_or_snippet="")
    with patch("app.core.repair.generate_patch", return_value=llm.Patch(root_cause="x", patched_code="x = 1\n")):
        result = await repair.repair_graph(project, args, None, 2)
    assert result["status"] == "failed" and result["attempts"] == 2


@pytest.mark.asyncio
async def test_openai_transport_without_live_credentials(monkeypatch):
    """Exercise the real chat adapter using a local HTTPX transport."""
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "offline-placeholder")
    model = llm.CHAT_MODELS["openai"][0]
    project = Project(chat_model=model, embedding_model="text-embedding-3-small")
    import httpx2  # Transport used by openai 3.x
    requests = []

    async def send(self, request, **kwargs):
        requests.append(request.url.path)
        assert request.headers["Authorization"] == "Bearer offline-placeholder"
        assert "offline-placeholder" not in str(request.url)
        if request.url.path.endswith("/embeddings"):
            data = {"data": [{"index": 0, "embedding": [1.0] * 768}]}
        elif request.url.path.endswith("/completions"):
            data = {"id": "test", "object": "chat.completion", "created": 1, "model": model,
                    "choices": [{"index": 0, "finish_reason": "stop", "message": {
                        "role": "assistant", "content": '{"root_cause":"incorrect","patched_code":"x=1"}'
                    }}]}
        else:
            data = {"id": model}
        transport = httpx2 if isinstance(request, httpx2.Request) else httpx
        return transport.Response(200, request=request, json=data)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    monkeypatch.setattr(httpx2.AsyncClient, "send", send)
    key = llm.credential(project, "openai")
    await llm.test_credential("openai", key)
    assert (await llm.generate_patch(model, key, "sample")).patched_code == "x=1"
    assert len((await llm.embed_texts(["sample"], project=project, task_type="RETRIEVAL_QUERY"))[0]) == 768
    assert requests == [f"/v1/models/{model}", "/v1/chat/completions", "/v1/embeddings"]


@pytest.mark.asyncio
async def test_gemini_embedding_headers_and_dimensions(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "gemini-placeholder")
    project = Project(embedding_model="gemini-embedding-2")

    async def send(self, request, **kwargs):
        assert request.headers["x-goog-api-key"] == "gemini-placeholder"
        assert not request.url.query
        return httpx.Response(200, request=request, json={"embeddings": [{"values": [0.1]}]})

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    with pytest.raises(llm.ProviderError, match="invalid vectors"):
        await llm.embed_texts(["sample"], project=project, task_type="RETRIEVAL_DOCUMENT")
