"""跑 30 条评测，算四个指标。

分工：
  A/B/C 23 条 -> service.agent.run（手写循环，已记账）
  D   7 条   -> agent_graph.start（判 pending + diff.index，D 类 tools_used 为空）

指标口径（写死在这里，README 照抄）：
  准确率 = 判对条数 / 30，判据 set(actual) == set(expect)
  平均步数 = sum(steps) / 30
  P95 延迟 = 30 个 latency_ms 升序后取第 28 个（0 基，ceil(30*0.95)-1）
  单次成本 = (prompt*1 + completion*4) / 1e6，30 条求平均（空闲价，周六）
  30 样本的 P95 只做横向对比，不当 SLA
"""
import re
import sys
import uuid

sys.path.insert(0, ".")

from eval_set import EVAL_SET

from service import agent, agent_graph, ai_call_log

USER = {"user_id": 21, "name": "emma", "role": "editor", "dept": "tech"}

rows = []

for i, case in enumerate(EVAL_SET, 1):
    q = case["q"]
    expect = set(case["expect_tools"])

    if "update_tag" in expect:
        r = agent_graph.start(
            q, USER,
            f"eval-{i}-{uuid.uuid4().hex[:6]}",
            f"key-{i}-{uuid.uuid4().hex[:6]}",
        )
        actual = ["update_tag"] if r.get("status") == "pending" else []
        trace_id = r.get("trace_id")
        # 块号对不对也要判，不然「写错块」也会算对
        m = re.search(r"第\s*(\d+)\s*块", q)
        want = int(m.group(1)) if m else None
        got = (r.get("diff") or {}).get("index")
        ok = actual == ["update_tag"] and (want is None or want == got)
        extra = f"块号 {got}"
    else:
        r = agent.run(q, USER,use_cache=False)
        actual = r["tools_used"]
        ok = set(actual) == set(expect)
        trace_id = r["trace_id"]
        extra = ""

    rows.append({
        "i": i, "q": q, "expect": sorted(expect), "actual": sorted(actual),
        "ok": ok, "trace_id": trace_id, "extra": extra,
    })
    print(f"{i:2d} {'OK ' if ok else 'BAD'} expect={sorted(expect)} actual={sorted(actual)}  {q}")

# 按 trace_id 回表拿 steps / token / latency
logs = {r["trace_id"]: r for r in ai_call_log.recent(200)}
miss = [x["i"] for x in rows if x["trace_id"] not in logs]

steps = [logs[x["trace_id"]]["steps"] for x in rows if x["trace_id"] in logs]
lats = sorted(logs[x["trace_id"]]["latency_ms"] for x in rows if x["trace_id"] in logs)
pt = sum(logs[x["trace_id"]]["prompt_tokens"] for x in rows if x["trace_id"] in logs)
ct = sum(logs[x["trace_id"]]["completion_tokens"] for x in rows if x["trace_id"] in logs)

n = len(lats)
correct = sum(1 for x in rows if x["ok"])
p95 = lats[28] if n >= 29 else (lats[-1] if lats else 0)
cost_total = (pt * 1 + ct * 4) / 1e6

print("\n===== 四个指标 =====")
print(f"工具调用准确率 : {correct}/{len(rows)} = {correct/len(rows)*100:.1f}%")
print(f"平均步数       : {sum(steps)/len(steps):.2f}")
print(f"P95 延迟       : {p95} ms（30 样本取第 28 位，仅供横向对比）")
print(f"单次成本       : {cost_total/len(rows):.6f} 元（空闲价，30 条合计 {cost_total:.4f} 元）")
print(f"样本量         : 进表 {n} 条，缺记录 {miss if miss else '无'}")
print(f"token          : prompt={pt} completion={ct}")

bad = [x for x in rows if not x["ok"]]
if bad:
    print("\n===== 判错明细 =====")
    for x in bad:
        print(f"{x['i']:2d} expect={x['expect']} actual={x['actual']} {x['extra']} | {x['q']}")
