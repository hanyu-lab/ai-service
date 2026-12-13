"""Redis 容器重启后的恢复探针。

用法：
  python tests/redis_restart_probe.py start
  docker restart redis-stack
  python tests/redis_restart_probe.py confirm

start 必须返回 pending；confirm 必须返回 done，且第 8 块出现 redis-restart。
"""
import sys

from service import agent_graph, tags

THREAD_ID = "c2"
IDEMPOTENCY_KEY = "k2"
BLOCK_INDEX = 8
TAG = "redis-restart"


if len(sys.argv) != 2 or sys.argv[1] not in {"start", "confirm"}:
    raise SystemExit("用法: python tests/redis_restart_probe.py start|confirm")

if sys.argv[1] == "start":
    result = agent_graph.start(
        f"给第 {BLOCK_INDEX} 块打上 {TAG} 标签",
        {"dept": "tech"},
        THREAD_ID,
        IDEMPOTENCY_KEY,
    )
    print(result)
else:
    result = agent_graph.resume(THREAD_ID, True)
    print(result)
    print("tags[8] =", tags.get(BLOCK_INDEX))
