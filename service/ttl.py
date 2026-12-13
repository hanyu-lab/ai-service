"""checkpoint 的过期清理。

sqlite 的 checkpoints / writes 表没有时间列，所以另建 thread_activity 记每个
thread 的最后活跃时间。清理按 thread 整条删——checkpoint 是 parent_checkpoint_id
串起来的链条，从中间断一条，恢复就接不上了。

Redis 后端不用这套：RedisSaver 按 ttl 让 key 自己过期。
"""
import sqlite3
from datetime import datetime, timedelta

from config.settings import settings

conn = sqlite3.connect(settings.checkpoint_db, check_same_thread=False, timeout=30)
conn.execute(
    """CREATE TABLE IF NOT EXISTS thread_activity (
    thread_id  TEXT PRIMARY KEY,
    updated_at TEXT NOT NULL
)"""
)
conn.commit()


def touch(thread_id: str) -> None:
    """start / resume 时调一次，刷新这个 thread 的活跃时间。有则更新，无则插入。"""
    updated_at = datetime.now().isoformat()
    conn.execute(
        "INSERT INTO thread_activity (thread_id, updated_at) VALUES (?, ?) "
        "ON CONFLICT(thread_id) DO UPDATE SET updated_at = excluded.updated_at",
        (thread_id, updated_at),
    )
    conn.commit()


def stale_threads(days: int) -> list[str]:
    """返回 updated_at 早于 days 天的 thread_id。ISO 字符串的字典序等于时间序。"""
    cutoff = (datetime.now() - timedelta(days=days)).isoformat()
    rows = conn.execute(
        "SELECT thread_id FROM thread_activity WHERE updated_at < ?", (cutoff,)
    ).fetchall()
    return [r[0] for r in rows]


def cleanup(saver, days: int = 7) -> int:
    """删掉过期 thread 的 checkpoint 和活跃记录，返回删了几个 thread。

    saver 必须是单例（agent_graph._CHECKPOINTER）—— get_checkpointer() 每次调用都新建，
    传它等于拿一个刚建好、里面什么都没有的 saver 去删。
    """
    tids = stale_threads(days)
    for tid in tids:
        # delete_thread 会同时清 checkpoints 和 writes 两张表，别自己写 DELETE
        saver.delete_thread(tid)
        conn.execute("DELETE FROM thread_activity WHERE thread_id = ?", (tid,))
    if tids:
        conn.commit()
    return len(tids)
