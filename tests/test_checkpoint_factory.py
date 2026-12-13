import sys

sys.path.insert(0, ".")

import pytest
from redis import Redis
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.checkpoint.redis import RedisSaver

from config.settings import settings
from service.checkpoint_factory import get_checkpointer


@pytest.fixture
def redis_client():
    # 用项目配置的地址，保持 bytes 模式，和 RedisSaver 的读写格式一致。
    client = Redis.from_url(settings.redis_url, decode_responses=False)
    try:
        client.ping()
    except Exception:
        pytest.skip("Redis 未启动")

    return client


def test_default_backend_is_sqlite(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "checkpoint_backend", "sqlite")
    monkeypatch.setattr(settings, "checkpoint_db", tmp_path / "checkpoints.db")
    assert isinstance(get_checkpointer(), SqliteSaver)


def test_redis_backend_returns_redis_saver(monkeypatch, redis_client):
    monkeypatch.setattr(settings, "checkpoint_backend", "redis")
    assert isinstance(get_checkpointer(), RedisSaver)


def test_redis_setup_creates_indexes(monkeypatch, redis_client):
    monkeypatch.setattr(settings, "checkpoint_backend", "redis")
    # 调工厂会走 RedisSaver.setup()，索引必须在那之后存在。
    get_checkpointer()
    indexes = redis_client.execute_command("FT._LIST")
    assert b"checkpoint" in indexes
    assert b"checkpoint_write" in indexes
