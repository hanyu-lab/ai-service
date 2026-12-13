"""根据 settings.checkpoint_backend 返回对应的 checkpointer。

业务层只调用 get_checkpointer()，不关心底层是 sqlite 还是 redis。
注意：这个函数只在模块加载时调用一次，不要每个请求都调。
"""
import sqlite3

from redis import Redis
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.checkpoint.redis import RedisSaver

from config.settings import settings


def _sqlite_saver():
    # check_same_thread=False 必须给：FastAPI 多线程，sqlite 默认禁止连接跨线程复用。
    conn = sqlite3.connect(settings.checkpoint_db, check_same_thread=False, timeout=30)
# WAL：读不阻塞写、写不阻塞读。不加的话 checkpoint 后台写和 ai_call_log 记账
# 会撞 database is locked——sqlite 的写锁是数据库级的，同一时刻只允许一个连接写。
    conn.execute("PRAGMA journal_mode=WAL")
    return SqliteSaver(conn)


def _redis_saver():
    # decode_responses=False 必须保留 bytes：checkpoint 是序列化后的二进制，
    # 让客户端自动解码会破坏 RedisSaver 的读写。
    client = Redis.from_url(settings.redis_url, decode_responses=False)
    saver = RedisSaver(redis_client=client,ttl={"default_ttl": settings.checkpoint_ttl_minutes},)
    # setup() 建 RediSearch 索引（checkpoint / checkpoint_write），返回 None。
    saver.setup()
    return saver


def get_checkpointer():
    # 只在这里做后端分支；调用方只认 BaseCheckpointSaver 接口。
    if settings.checkpoint_backend == "redis":
        return _redis_saver()
    return _sqlite_saver()
