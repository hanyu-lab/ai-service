# tests/acl_split.py
# D 块：分库值不值 —— 宽召回+后过滤  vs  按部门分库
#
# 为什么不能直接用 kb_store.search 比：
#   search 最后一步是 return results[:k]，内部筛出 6 条还是 10 条，外面都只看到 3 条。
#   漏召回恰恰是「候选池里筛出几条」这个中间数，所以这里把三步拆开报：
#     候选 = min(k*5, ntotal)   FAISS 给了几条
#     可见 = 按 acl 筛完剩几条   ← 真正的漏召回指标
#     返回 = visible[:k]        调用方看到的
#
# 跑法（工作目录在项目根）：.venv/Scripts/python.exe tests/acl_split.py
# 产物：out_tech/ out_hr/ out_finance/（各 10 块，删了重跑再建）

from pathlib import Path

import faiss
import numpy as np

from service import kb_store
from service.embed_client import embed

BASE = Path(__file__).resolve().parent.parent
SRC = BASE / "out_acl_demo"
DEPTS = ["tech", "hr", "finance"]
QUESTIONS = ["服务器怎么申请", "年假怎么请", "发票有什么要求"]
K = 3


def split() -> None:
    """把单库按 acl 拆成每部门一个库。块只要 acl 里有该部门就进这个库。"""
    _, meta = kb_store.load(SRC)
    for dept in DEPTS:
        chunks = [dict(c) for c in meta if dept in c["acl"]]
        for i, c in enumerate(chunks):
            c["index"] = i           # 必须重编号：load() 里有 index 等于下标的断言
        out = BASE / f"out_{dept}"
        out.mkdir(parents=True, exist_ok=True)
        kb_store.build(chunks, out)
        print(f"{dept:8s} {len(chunks):2d} 块 -> {out.name}/")


def probe(out_dir: Path, dept: str, q: str, k: int = K) -> tuple:
    """复现 search 的内部三步，返回 (候选数, 可见条数, 返回条数, top1 分数)。"""
    index, meta = kb_store.load(out_dir)
    qv = np.array(embed([q]), dtype="float32")
    faiss.normalize_L2(qv)
    cand = min(k * 5, index.ntotal)
    D, I = index.search(qv, cand)

    visible = []
    for j in range(cand):
        b = dict(meta[I[0][j]])
        if dept not in b["acl"]:
            continue
        b["score"] = float(D[0][j])
        visible.append(b)

    top1 = visible[0]["score"] if visible else 0.0
    return cand, len(visible), min(len(visible), k), top1


if __name__ == "__main__":
    split()

    print("\n=== 同一个问题、同一个身份，两种取法 ===")
    print(f"{'身份':6s} {'问题':14s} {'库':8s} {'候选':>4s} {'可见':>4s} {'返回':>4s} {'top1':>7s}")

    for dept in DEPTS:
        for q in QUESTIONS:
            c1, v1, r1, s1 = probe(SRC, dept, q)
            print(f"{dept:6s} {q:14s} {'20块单库':8s} {c1:4d} {v1:4d} {r1:4d} {s1:7.3f}")
            c2, v2, r2, s2 = probe(BASE / f"out_{dept}", dept, q)
            print(f"{'':6s} {'':14s} {'10块分库':8s} {c2:4d} {v2:4d} {r2:4d} {s2:7.3f}")
        print()
