from pathlib import Path
import numpy as np
import faiss
import json
import random
from service.embed_client import embed, EMBED_DIM
from config.settings import settings

# index 字段干什么用的 ——  字段在 JSON 里，不在 faiss 里，值等于这条记录在列表里的下标，防止数据总数对但顺序颠倒还不报错
# 元数据为什么不塞进向量 —— 塞不进去。FAISS 的一个条目就是 1024 个 float32，它的数据结构里根本没有存字符串的位置，FAISS 只关心「在几百万条里快速算距离」
# build 花钱、load 免费 —— build调用embed。load不调用，build放离线，load放在线

#{"text": "块正文", "source": "README.md", "page": None, "index": 0}
# 取每块 text 一次批处理 embed() → float32 → normalize_L2 → IndexFlatIP(1024) → add → 写 kb.faiss + kb_meta.json

# ── 权限过滤（11-22 任务3）──
# acl 是块级字段：["tech"] 只有技术部能看，["tech","hr"] 两个部门都能看。
# 它不在向量里（FAISS 条目只有 1024 个 float32，存不了字符串），存在 kb_meta.json，
# 过滤在 search() 里做 —— 必须在块进入 prompt 之前，不能留给模型回答阶段判断。
#
# ⚠️ FAISS 的 IndexFlatIP.search 不支持条件过滤，所以走「宽召回 + 后过滤」：
#    取 min(k*5, ntotal) 条候选 → Python 侧按 acl 筛 → 取前 k。
#    正确性没问题（无权块绝不外泄），代价是**漏召回**：有权的块没进候选就永远取不到。
#
# ⚠️ 漏召回是实测过的，不是理论风险（11-22 · out_acl_demo 20 块库 · k=3 取 15 候选）：
#    问「服务器怎么申请」，三个身份各能看公司+本部门共 10 块，实际筛出 tech 10 / finance 9 / hr 6
#    ⇒ hr 有 4 块有权却压根没进候选池。**权限越窄漏得越多**。
#    用户侧表现是「我有权限，系统却说没资料」，最难排查。
#
# ⚠️ 5 这个倍数不是拍的：它直接决定安全线（实测见文件末尾「分库值不值」）。
#   候选数 = k*5 ⇒ 要取满 k 条，最窄用户的可见占比得 ≳ 1/5。
#   彻底解决只有两条路：分库（每部门一个索引）或换支持 metadata filter 的库
#   （pgvector / Milvus / Qdrant）。IDSelector 走不通 —— sel 参数只有 IVF/PQ 系列认，
#   IndexFlat.search() 的签名里根本没有这个位置。

def build(chunks: list[dict], out_dir: Path) -> None:
    """把块列表建成向量库并落盘:kb.faiss 存向量,kb_meta.json 存块 + 元数据。"""

    faiss_path = out_dir / "kb.faiss"        
    meta_path = out_dir / "kb_meta.json"


    # 1 取出要向量化的文本（每块一个字符串，顺序不能乱）
    texts = [c["text"] for c in chunks]

    # 2 一次批处理转成向量，不要循环 13 次
    vectors=embed(texts)
    # 3 转成 float32 的二维数组
    arr=np.array(vectors, dtype="float32")
    # 4 归一化
    faiss.normalize_L2(arr)
    # 5 造索引 + add
    index=faiss.IndexFlatIP(EMBED_DIM)
    index.add(arr)
    # 6 写 kb.faiss
    faiss.write_index(index, str(faiss_path))
    # 7 写 kb_meta.json（中文原样，ensure_ascii=False）
    with open(meta_path, "w", encoding="utf-8") as f:
    # ensure_ascii=False 让中文保持原样
      json.dump(chunks, f, ensure_ascii=False) #写块列表

def load(out_dir: Path) -> tuple:
    """从磁盘读回索引和块元数据，不调用 embed。"""
    # 1 拼两个路径

    faiss_path = out_dir / "kb.faiss"        
    meta_path = out_dir / "kb_meta.json"
    
    # 2 判断：两个文件都在、且都不是空文件？不满足就 raise（不自动重建）
    if not faiss_path.exists() or not meta_path.exists():
      raise FileNotFoundError(f"索引不存在，先跑 build():{faiss_path}")
    if faiss_path.stat().st_size == 0 or meta_path.stat().st_size == 0:
      raise ValueError(f"索引文件是空的，重建:{faiss_path} / {meta_path}")
    # 3 读回索引
    index=faiss.read_index(str(faiss_path))
    # 4 读回 JSON
    with open(meta_path, "r", encoding="utf-8") as f:
        meta=json.load(f)
    if index.ntotal != len(meta): # 向量条数 ≠ 元数据条数
        raise ValueError(f"数量对不上：faiss {index.ntotal} 条 / json {len(meta)} 条")
    for i, m in enumerate(meta):
        if m["index"] != i: # 每条自称的下标 == 它在列表里的位置
            raise ValueError(f"第{i}块对不上,可能不是同一次 build 的产物，删掉两个文件重建")
    return(index, meta)

def search(query: str, k: int, out_dir: Path, user: dict, stats: dict | None = None) -> list[dict]:

    """问题 → 向量 → 搜 k 条 → 每块带 score 返回。"""
    index, meta = load(out_dir)          # 不花钱
    # 1 query 转向量（注意 embed 收的是 list）
    res=embed([query])
    # 2 转成 float32 的二维数组
    q=np.array(res, dtype="float32")
    # 3 归一化，和建库时同一套
    faiss.normalize_L2(q)
    # 4 index.search(q, k)
    # 倍数不是拍的：候选数 = k*factor，要取满 k 条，最窄用户的可见占比得 ≳ 1/factor。
    # 实测曲线见文件末尾「分库值不值」——factor=5 时安全线 30%，改大等于放宽，但要付候选数变多的代价。

    candidates = min(k * settings.rag_candidate_factor, index.ntotal)#要多少条的候选值
    D, I = index.search(q, candidates)
    

    #D是前三条的得分，I是前三的索引下标
    
    # 5 按 I[0] 遍历取 meta[i]，加 score，凑成 list[dict] 返回
    results=[]#设置一个空列表存储返回数据
    for j in range(candidates):
      i = I[0][j]#取出索引为前k个的下标赋值给i
      b = dict(meta[i])#meta 里每条字段：{"text": "块正文", "source": "README.md", "page": None, "index": 0}赋值给b
      if(user["dept"] not in b["acl"]):
         continue
      b["score"]=float(D[0][j])#设置一个b里面的字段score为原来的得分
      results.append(b)#向列表添加b对象里面的值

    # 6 过滤统计：看得到「筛掉多少」，差异才是数字不是感觉
    #   这里只填数字、不打印 —— 展示归调用方（rag_pipeline.ask 把它拼进 logger 那一行）
    #   把三个中间数填进调用方给的字典：候选（FAISS 给了几条）/ 可见（acl 筛完剩几条）/ 返回（[:k] 之后）
    # 为什么不改返回值：一改，所有调用点都得解包
    if stats is not None:
        stats["cand"] = candidates
        stats["visible"] = len(results)
        stats["ret"] = min(len(results), k)
        stats["top1"] = round(results[0]["score"], 4) if results else None

    return results[:k]#返回

# ── 噪声基线（11-23）──
# estimate_threshold 采样估计「库内两块无关内容能拿多少分」。用途是诊断，不是定 min_score。
#
#   · 同库内检索时，所有块共有的噪声（页眉、文档标题）对所有候选是同一个常数，
#     **不改排序，只抬高绝对水位** —— 这也是分数不能跨库比较的原因。
#   · 真正会破坏检索的是「重复内容」：同一段出现几十次，那些块向量几乎重合，
#     会霸占整个 top-k 把正确答案挤出去。这种污染会让基线异常高，一查一个准。
#
# 实测 out_pdf：清洗页眉后 0.905 → 0.7336，但 #73 仍是第一、分数 0.7586 → 0.7234，
# 印证了「共同噪声不改排序」。剩下的 0.73 是这份语料的下限（同一本手册、术语密集、
# 句式模板化），不是清洗没干净。
#
# ⚠️ 这个数不能直接当 min_score 用：它跟正确答案的分数同量级（#68 是 0.7241，p95 是 0.6857~0.7336）。
#    它的用途是把绝对分数换算成 z，供 ask() 的 min_z 门禁使用 —— 门禁只负责省钱，
#    判「有没有答案」的活仍然交给 rag_pipeline.ask 里的引用标记。
#
# ⚠️ 采样估出来的 std 本身会漂移：30 块 = 435 对，同一个库两次跑得到 0.0681 / 0.0740（差 9%），
#    0.7241 的 z 跟着在 2.17 和 2.00 之间跳。所以 min_z 只能取 1.0 这类整数，不能写 1.3。
#
# ⚠️ 两种退化情况会让 z 失去意义，调用方要自己挡：
#    库只有 1 块 → triu 取到空数组 → mean 变 nan（不是抛错，是静默算出一个 nan）
#    库内全是重复内容 → 所有块对分数相同 → std = 0 → 直接除零崩溃
#    正常语料碰不到，但「同一份文件被灌了两遍」就会踩到第二种。

def estimate_stats(out_dir, sample: int = 30) -> dict:
    """采样估计库内「两块无关内容」的相似度分布，返回 {mean, std, p95}。
    这三个数用来把绝对分数换算成「比随机块强几个标准差」（z 分数），
    z 是无量纲的，才能跨库比较。绝对余弦不行 —— 每个库的水位不一样。

    调用成本≈0（向量从索引取，不 embed），所以 ask 里每问一次都调也不用心疼。
    """

    index, meta = load(out_dir)

    n = min(sample, len(meta))                    # 库比 sample 小就全取，否则 sample() 会抛错
    if n < 3:
    # n=2 只有 1 对,单样本 std 恒为 0 → 除零;n=1 时 triu 取空 → mean/std 变 nan → 门禁静默失效
    # nan = Not a Number，“不是一个数”。它是浮点数体系里的一个特殊值，专门表示“这次运算产不出合法数字”。
      raise ValueError(f"库太小({len(meta)} 块),采不出分布,别开 min_z")

    pick = random.sample(range(len(meta)), n)     # 随机下标，不重复

    # 向量本来就在索引里，按位置取回来，不用再调 embed(省一次网络往返和费用)
    # IndexFlatIP 平铺存原始向量,reconstruct(i) 取回的就是 build 时存进去的那一条
    arr = np.stack([index.reconstruct(i) for i in pick])
    faiss.normalize_L2(arr)                       # 存进去时已归一化过;再归一化一次是幂等的(不变),防以后 build 改动

    sims = arr @ arr.T

    # 只取上三角、不含对角线，两个原因：
    #   矩阵对称，全取等于每对算两遍，分布会被拉偏
    #   对角线是自己跟自己，恒为 1.0，混进去 95 分位直接变成 1
    iu = np.triu_indices(n, k=1)
    pairs = sims[iu]

    return {
        "mean": round(float(np.mean(pairs)), 4),
        "std": round(float(np.std(pairs)), 4),
        "p95": round(float(np.percentile(pairs, 95)), 4),
    }


# ── 分库值不值（11-23 D 块实测，tests/acl_split.py + tests/acl_narrow.py）──
# 结论：看「最窄用户的可见占比」，不看部门数。
#
# 安全线是算出来的：候选数 = k*5，要取满 k 条 ⇒ 前 k*5 名里至少 k 条可见
#   ⇒ 可见占比 ≳ k/(k*5) = 1/5（跟 k 无关，倍数固定 5 就恒为 20%）。
#
# 实测 out_acl_demo（20 块 · 候选 15 · k=3 · 每档 500 种随机权限配置）：
#   可见占比 10% → 拿不满 3 条 100%      可见占比 30% → 1.2%   ← 断崖在这
#   可见占比 15% → 62.3%                可见占比 50% → 0%
#   可见占比 20% → 25.6%                可见占比 70% → 0%
#   ⇒ 20% 只是「期望值刚好够」，仍有四分之一取不满；30% 以上才放心。
#   ⇒ 判据：最窄可见占比 < 30% 就得动；< 15% 必然出事。
#
# 分库能 100% 消除漏召回（可见占比变 100%），但 top1 分数几乎不变 ——
# 同 9 格对比差 ≤0.001。**分库不改变排序，只改变「能不能被看到」**。
# 所以它治不了「问法与原文不一致」（#113 那种高分答不了），那是另一回事。
#
# 代价三条，都要认：
#   1 索引数 1 → N 个部门；company 这类共享文档被存 N 份（实测 82KB → 3×41KB，多 50%）
#   2 权限判断从「逐块校验」变成「选目录」⇒ 变成 fail-open。路由错一次就是查别人的库，
#     所以部门必须由服务端从 token 解，不能接受前端传的 user
#   3 文档更新要写 N 个库，漏一个就是数据不一致
#
# ⇒ 部门数 10 个以内且可见占比 < 30%：分库值得。
#   部门数超过 10 个：分库变运维负担，换支持 metadata filter 的库。

