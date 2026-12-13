"""AI 调用记录表。独立的 ai_call_log.db，不跟 checkpoints.db 抢写锁。"""

import json
import sqlite3
from datetime import datetime
from utils.logger import logger
from config.settings import settings

from pathlib import Path

LOG_DB = Path(settings.checkpoint_db).parent / "ai_call_log.db"
conn = sqlite3.connect(LOG_DB, check_same_thread=False, timeout=30)
conn.row_factory = sqlite3.Row        # 让查询结果能按列名取，见 recent()
conn.execute(
    """CREATE TABLE IF NOT EXISTS ai_call_log (
    trace_id          TEXT PRIMARY KEY,
    question          TEXT NOT NULL,
    role              TEXT,
    dept              TEXT,
    tools_used        TEXT,
    steps             INTEGER,
    prompt_tokens     INTEGER,
    completion_tokens INTEGER,
    latency_ms        INTEGER,
    created           TEXT
)"""
)
conn.commit()


def log(trace_id, question, user, tools_used, steps,
        prompt_tokens, completion_tokens, latency_ms):
    role=(user or {}).get("role")
    dept=(user or {}).get("dept")
    x=json.dumps(tools_used, ensure_ascii=False)
    try:
        conn.execute(
            "INSERT INTO ai_call_log (trace_id, question, role, dept, tools_used, "
            "steps, prompt_tokens, completion_tokens, latency_ms, created) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (trace_id, question, role, dept, x, steps,
             prompt_tokens, completion_tokens, latency_ms,
             datetime.now().isoformat()),
        )
        conn.commit()
    except sqlite3.OperationalError as e:
        logger.warning(f"ai_call_log 写入失败 trace={trace_id}: {e}")
def recent(n=20):
    rows = conn.execute("SELECT * FROM ai_call_log ORDER BY created DESC LIMIT ?", (n,)).fetchall()
    return [dict(r) for r in rows]

