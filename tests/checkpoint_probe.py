import sqlite3
import sys

from langgraph.checkpoint.sqlite import SqliteSaver

from service.agent_graph import build_graph, SYSTEM


conn  = sqlite3.connect("checkpoints.db", check_same_thread=False)   # 建连接,check_same_thread=False允许跨线程共用
saver = SqliteSaver(conn)                                            # 用连接造 saver,把状态快照读写到 sqlite
app = build_graph().compile(checkpointer=saver)
messages = [
    {"role": "system", "content": SYSTEM},
    {"role": "user", "content": "给第 7 块打个 config 标签"},
]
cfg = {"configurable": {"thread_id": "c1"}}
if "read" not in sys.argv:
    state = app.invoke({"messages": messages, "steps": 0, "tools_used": [], "user": {"dept": "tech"}}, cfg)
    snapshot=app.get_state(cfg)
    print("=== 1. invoke 返回（本次执行结果，带 __interrupt__）===")
    print(state)
snapshot=app.get_state(cfg)

# app.get_state返回以下三样
# snapshot.values                                    # state 内容
# snapshot.next                                      # 下一步去哪，停在 interrupt 时是 ('confirm',)
# snapshot.config["configurable"]["checkpoint_id"]   # 这份快照的 id



print("\n=== 2. snapshot.values（数据库里存的 state，没有 __interrupt__）===")
print(snapshot.values)

print("\n=== 3. snapshot.next（下一步该去哪个节点）===")
print(snapshot.next)

print("\n=== 4. checkpoint_id（这份快照的 id）===")
print(snapshot.config["configurable"]["checkpoint_id"])
