# tests/acl_narrow.py
# D 块补测：权限占比 → 「拿不满 k 条」的概率
#
# 为什么不造一个「只看 3 块」的场景：
#   20 块库里可见 3 块的组合有 C(20,3)=1140 种，单跑一种只能看到一次结果，
#   演出来是运气，演不出来也不说明没问题。这里直接扫占比，统计概率曲线。
#
# 只算检索、不调模型、不建新库：
#   每个问题 embed 一次 → 与 20 块算余弦 → 取前 cand 名当候选池 →
#   对随机的可见集合，数「候选池里有几条可见」。
#   候选池里可见条数 < k ⇒ 用户拿不满 k 条，就是漏召回伤到人。
#
# 跑法（工作目录在项目根）：.venv/Scripts/python.exe tests/acl_narrow.py

import random
from pathlib import Path

import faiss
import numpy as np

from service import kb_store
from service.embed_client import embed

BASE = Path(__file__).resolve().parent.parent
SRC = BASE / "out_acl_demo"
QUESTIONS = ["服务器怎么申请", "年假怎么请", "发票有什么要求", "会议室怎么订", "密码忘了怎么办"]
K = 3
TRIALS = 500


def candidate_pools(out_dir: Path) -> tuple:
    """每个问题返回「候选池里的块号集合」。候选数 = min(k*5, ntotal)，和 search 一致。"""
    index, meta = kb_store.load(out_dir)
    n = index.ntotal
    cand = min(K * 5, n)
    vecs = np.stack([index.reconstruct(i) for i in range(n)])   # 向量从索引取，不花钱
    pools = []
    for q in QUESTIONS:
        qv = np.array(embed([q]), dtype="float32")
        faiss.normalize_L2(qv)
        sims = vecs @ qv[0]                  # (n,1024) @ (1024,) → (n,)
        order = np.argsort(-sims)[:cand]     # 分数从高到低，取前 cand 名
        pools.append(set(order.tolist()))
    return pools, cand, n


if __name__ == "__main__":
    pools, cand, n = candidate_pools(SRC)
    print(f"库 {n} 块 · 候选池 {cand} 条 · k={K} · 每档随机 {TRIALS} 种权限配置\n")
    print(f"{'可见占比':>10s}{'可见块数':>10s}{'候选池平均可见':>16s}{'拿不满 k 条':>14s}")

    rng = random.Random(0)
    for p in (0.10, 0.15, 0.20, 0.30, 0.50, 0.70):
        m = max(1, round(n * p))
        short = 0
        vis_sum = 0
        for _ in range(TRIALS):
            allow = set(rng.sample(range(n), m))
            for pool in pools:
                v = len(allow & pool)
                vis_sum += v
                if v < K:
                    short += 1
        total = TRIALS * len(pools)
        print(f"{p:10.0%}{m:10d}{vis_sum / total:16.2f}{short / total:14.1%}")
