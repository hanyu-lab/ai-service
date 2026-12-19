# service/answer_cache.py
import hashlib
import json

from redis import Redis
from redis.exceptions import RedisError
from utils.logger import logger
from config.settings import settings

_client = Redis.from_url(settings.redis_url, decode_responses=True)
KB_VERSION_KEY = "kb:version"


def current_kb_version() -> str:
    """当前库版本：配置前缀 + Redis 计数器（键缺失按 0）。"""
    raw = _client.get(KB_VERSION_KEY)
    return f"{settings.kb_version}.{raw or '0'}"


def make_key(question: str, user: dict, kb_version: str) -> str:
    """问题 + 权限 + 库版本 → 缓存 key。"""
    # 1. 规范化：用 " ".join(question.split())，一步做掉「去首尾空白 + 连续空白折成一个空格」
    s=" ".join(question.split())
    # 2. 哈希：sha256 → hexdigest → 取前 16 位
    digest=hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]
    # 3. 拼成  ans:{kb_version}:{user["dept"]}:{user["role"]}:{digest}
    return f"ans:{kb_version}:{user["dept"]}:{user["role"]}:{digest}"


def get(key: str) -> dict | None:
    """命中返回 dict，否则 None。"""
    # 1. _client.get(key)
    raw=_client.get(key)
    # 2. None → 返回 None
    if raw is None:
        return None
    return json.loads(raw)


def put(key: str, payload: dict, ttl_minutes: int) -> None:
    """把答案 dict 写进 Redis。"""
    # 1. json.dumps(payload, ensure_ascii=False)  —— 中文别转成 \uXXXX
    value=json.dumps(payload, ensure_ascii=False)
    # 2. _client.set(key, ..., ex=ttl_minutes * 60)
    _client.set(key, value, ex=ttl_minutes * 60)

def is_cacheable(answer: str, tools_used: list) -> bool:
    """写缓存前的闸门：时间敏感或拒答不进缓存。"""
    if "now" in tools_used:
        return False
    if answer == "资料中没有相关内容":
        return False
    return True

def bump_kb_version():
    """写盘 / 建库成功后递增库版本，使旧答案缓存整体失效；Redis 异常时只告警不阻塞主流程。"""
    try:
        return _client.incr(KB_VERSION_KEY)
    except RedisError as e:
        logger.warning(f"kb_cache | version_bump_skipped | reason={e}")
        return None
