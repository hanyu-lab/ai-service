import json
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from service import agent_graph, auth, tags,tools
from service.auth import AuthError, sign_token, verify_token


USER = {"user_id": 21, "name": "emma", "role": "editor", "dept": "tech"}


def test_sign_verify_roundtrip():
    """签完能验回原 payload，token 里只有一个 . 分段。"""
    t = sign_token(USER)
    assert verify_token(t) == USER
    assert t.count(".") == 1


def test_tampered_signature_401():
    """改签名一个字符，验签必须抛 AUTH_INVALID。"""
    payload, sig = sign_token(USER).split(".")
    bad = sig[:-1] + ("0" if sig[-1] != "0" else "1")
    with pytest.raises(AuthError) as e:
        verify_token(f"{payload}.{bad}")
    assert e.value.code == "AUTH_INVALID"


def test_missing_token_401():
    """没带 X-User-Token，/agent 直接 401 AUTH_MISSING（不进模型）。"""
    r = TestClient(app).post("/agent", json={"question": "x"})
    assert r.status_code == 401
    assert r.json()["code"] == "AUTH_MISSING"


def test_user_cannot_write_403():
    """role=user 调写接口：路由层直接 403，不进图。"""
    token = sign_token({"user_id": 9, "name": "u", "role": "user", "dept": "tech"})
    r = TestClient(app).post(
        "/agent/write",
        json={"question": "给第 0 块打上 x 标签", "thread_id": "t1", "idempotency_key": "k1"},
        headers={"X-User-Token": token},
    )
    assert r.status_code == 403
    assert r.json()["code"] == "FORBIDDEN_WRITE"


def _fake_chat_update_tag(index: int):
    def fake_chat(messages, **kwargs):
        tc = SimpleNamespace(
            id="tc1",
            function=SimpleNamespace(
                name="update_tag", arguments=json.dumps({"index": index, "tag": "x", "action": "add"})
            ),
        )
        choice = SimpleNamespace(
            finish_reason="tool_calls",
            message=SimpleNamespace(content="", tool_calls=[tc]),
        )
        return choice, SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)

    return fake_chat


def test_editor_can_write_own_dept(monkeypatch, tmp_path):
    """editor(tech) 写 tech 的块：进 pending，diff 指到那块。"""
    kb = [
        {"text": "一、依赖安装\n\n需要 Python 3.12+。", "source": "README.md",
         "page": 1, "index": 0, "acl": ["tech", "hr"]},
    ]
    (tmp_path / "kb_meta.json").write_text(json.dumps(kb, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(tools, "OUT_DIR", tmp_path)
    monkeypatch.setattr(tags, "TAGS_FILE", tmp_path / "tags.json")
    monkeypatch.setattr(agent_graph.llm_client, "chat", _fake_chat_update_tag(0))

    token = sign_token(USER)
    r = TestClient(app).post(
        "/agent/write",
        json={
            "question": "给第 0 块打上 x 标签",
            "thread_id": f"t-own-{uuid.uuid4().hex[:8]}",
            "idempotency_key": f"k-own-{uuid.uuid4().hex[:8]}",
        },
        headers={"X-User-Token": token},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "pending"
    assert body["diff"]["index"] == 0


def test_fake_verifier_no_controller_change(monkeypatch):
    """把 _VERIFIER 换成假的，controller 不改，身份立刻变成假的那份。"""
    class FakeVerifier:
        def verify(self, token):
            return {"user_id": 99, "name": "fake", "role": "user", "dept": "tech"}

    monkeypatch.setattr(auth, "_VERIFIER", FakeVerifier())
    r = TestClient(app).post(
        "/agent/write",
        json={"question": "x", "thread_id": "t1", "idempotency_key": "k1"},
        headers={"X-User-Token": "anything"},
    )
    assert r.status_code == 403
    assert r.json()["code"] == "FORBIDDEN_WRITE"


def test_editor_cannot_write_other_dept(monkeypatch, tmp_path):
    """editor(tech) 写 finance 块：不进 pending，标签文件不会被创建。"""

    # ── 1 造临时库：一块 tech、一块 finance ──
    kb = [
        {
            "text": "一、依赖安装\n\n需要 Python 3.12+。",
            "source": "README.md",
            "page": 1,
            "index": 0,
            "acl": ["tech", "hr"],
        },
        {
            "text": "财务口径说明",
            "source": "README.md",
            "page": 2,
            "index": 1,
            "acl": ["finance"],
        },
    ]
    (tmp_path / "kb_meta.json").write_text(
        json.dumps(kb, ensure_ascii=False), encoding="utf-8"
    )

    # ── 2 把 confirm_node 读的 meta、tags 的写盘位置，都挪到 tmp_path ──
    monkeypatch.setattr(tools, "OUT_DIR", tmp_path)
    monkeypatch.setattr(tags, "TAGS_FILE", tmp_path / "tags.json")

    # ── 3 模型换成假的 ──
    def fake_chat(messages, **kwargs):
        if messages[-1]["role"] == "tool":
            choice = SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(content="操作未执行", tool_calls=None),
            )
            return choice, SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)

        tc = SimpleNamespace(
            id="tc1",
            function=SimpleNamespace(
                name="update_tag", arguments='{"index": 1, "tag": "x", "action": "add"}'
            ),
        )
        choice = SimpleNamespace(
            finish_reason="tool_calls",
            message=SimpleNamespace(content="", tool_calls=[tc]),
        )
        return choice, SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)

    monkeypatch.setattr(agent_graph.llm_client, "chat", fake_chat)

    # ── 4 editor(tech) 打写接口 ──
    token = sign_token(USER)
    client = TestClient(app)
    resp = client.post(
        "/agent/write",
        json={
            "question": "给第 1 块打上 x 标签",
            "thread_id": f"t-perm-{uuid.uuid4().hex[:8]}",
            "idempotency_key": f"k-perm-{uuid.uuid4().hex[:8]}",
        },
        headers={"X-User-Token": token},
    )

    # ── 5 断言 ──
    assert resp.status_code == 200
    assert resp.json()["status"] != "pending"
    assert not (tmp_path / "tags.json").exists()
