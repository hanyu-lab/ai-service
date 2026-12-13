import json
import uuid
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app
from service import agent_graph, tags
from service.auth import sign_token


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
    monkeypatch.setattr(agent_graph, "OUT_DIR", tmp_path)
    monkeypatch.setattr(tags, "TAGS_FILE", tmp_path / "tags.json")

    # ── 3 模型换成假的 ──
    # 第一次：最后一条是 user，返回一个"想调 update_tag(块1)"的 tool_call
    # 第二次：最后一条是 tool（刚被拒），返回普通回答，让图走到 END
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
                name="update_tag", arguments='{"index": 1, "tag": "x"}'
            ),
        )
        choice = SimpleNamespace(
            finish_reason="tool_calls",
            message=SimpleNamespace(content="", tool_calls=[tc]),
        )
        return choice, SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)

    monkeypatch.setattr(agent_graph.llm_client, "chat", fake_chat)

    # ── 4 editor(tech) 打写接口 ──
    token = sign_token(
        {"user_id": 21, "name": "emma", "role": "editor", "dept": "tech"}
    )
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
