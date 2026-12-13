# 幂等键要解决什么
# 场景：用户点了「确认」，请求发出去了，服务端写成功了，但响应在路上丢了。
# 客户端以为失败，自动重试一次 —— 同一个写操作执行了第二次。

import json
import sqlite3
from datetime import datetime

from config.settings import settings

conn = sqlite3.connect(settings.checkpoint_db, check_same_thread=False, timeout=30)
conn.execute(
    """CREATE TABLE IF NOT EXISTS idempotency (
    key     TEXT PRIMARY KEY,
    result  TEXT NOT NULL,
    created TEXT NOT NULL
)"""
)
conn.commit()

def get(key) -> str | None:
    result=conn.execute("SELECT result FROM idempotency WHERE key = ?", (key,)
    ).fetchone()
    if result is  None:
      return None
    return result[0]



def put(key, result) -> bool:
  try:
    conn.execute(
            "INSERT INTO idempotency (key, result, created) VALUES (?, ?, ?)",
            (key, result, datetime.now().isoformat()),
        )
    conn.commit()
    return True
  except sqlite3.IntegrityError:
    return False

