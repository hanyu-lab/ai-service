import json
from types import SimpleNamespace

import pytest
from redis.exceptions import RedisError

from service import agent, answer_cache, kb_store, rag_pipeline, tools


class FakeRedis:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ex=None):
        self.data[key] = value
        return True

    def incr(self, key):
        n = int(self.data.get(key, 0)) + 1
        self.data[key] = str(n)
        return n


def test_cache_invalidated_after_acl_revoke(monkeypatch, tmp_path):
    # 1 假 Redis 顶掉模块里的真客户端（agent 读缓存、再 bump 都走它）
    monkeypatch.setattr(answer_cache, "_client", FakeRedis())

    # 2 tmp_path 造一块的 kb_meta.json，并把 tools.OUT_DIR 换过去
    (tmp_path / "kb_meta.json").write_text(
        json.dumps([{"index": 0, "text": "服务器密码重置流程：提交工单后由运维处理。",
                     "source": "README.md", "page": None, "acl": ["tech", "hr"]}],
                   ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(tools, "OUT_DIR", tmp_path)

    # 3 假模型：每被调一次就多一句「回答N」，calls 用来数被调了几次
    calls = []

    def fake_chat(messages, tools=None, raw_message=False, return_usage=False):
        calls.append(1)
        return (
            SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(content=f"回答{len(calls)}", tool_calls=[]),
            ),
            SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )

    monkeypatch.setattr(agent.llm_client, "chat", fake_chat)

    # 4 第一次问：未命中 → 调模型 → 写缓存
    hr_user = {"role": "user", "dept": "hr"}
    q = "怎么重置密码"
    r1 = agent.run(q, hr_user)
    assert r1["answer"] == "回答1"
    assert len(calls) == 1

    # 第二次问同一句：命中缓存，模型不再被调
    r2 = agent.run(q, hr_user)
    assert r2["answer"] == "回答1"
    assert len(calls) == 1

    # 管理员走真实写路径收回 hr 权限，commit 末尾会 bump_kb_version()
    admin = {"role": "admin", "dept": "tech"}
    args = {"index": 0, "acl": ["tech"]}
    diff = tools._propose_update_chunk(args, admin)
    tools._commit_update_chunk(args, admin, diff)

    # 第三次问同一句：版本从 v1.0 → v1.1，key 变了 → miss → 重新调模型
    r3 = agent.run(q, hr_user)
    assert len(calls) == 2
    assert r3["answer"] == "回答2"


def test_bump_degrades_when_redis_error(monkeypatch):
    class BrokenRedis:
        def incr(self, key):
            raise RedisError("connection refused")

    monkeypatch.setattr(answer_cache, "_client", BrokenRedis())
    assert answer_cache.bump_kb_version() is None


def test_ingest_bumps_kb_version(monkeypatch, tmp_path):
    fake = FakeRedis()
    monkeypatch.setattr(answer_cache, "_client", fake)

    def fake_embed(texts):
        return [[1.0] * 1024 for _ in texts]

    monkeypatch.setattr(kb_store, "embed", fake_embed)

    md = tmp_path / "doc.md"
    md.write_text(
        "## 一、安装\n\n安装 Python 依赖并创建虚拟环境，然后使用 pip 安装本项目，启动前需要准备好配置文件。\n\n"
        "## 二、启动\n\n在项目根目录执行 uvicorn app.main:app --reload 启动服务，然后访问本地服务端口。\n\n"
        "## 三、测试\n\n执行 pytest tests -q 运行全部自动化测试用例，确认本次改动没有破坏已有功能。\n",
        encoding="utf-8",
    )
    rag_pipeline.ingest(md, tmp_path / "out")
    assert answer_cache.current_kb_version() == "v1.1"