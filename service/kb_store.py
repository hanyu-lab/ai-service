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

# 权限过滤与召回边界：
# acl 为块级权限元数据，存储在 kb_meta.json（FAISS IndexFlatIP 仅存向量，不支持前置条件过滤）。
# 当前采用「k * factor 宽召回 + Python 侧 acl 过滤」：无权文档块绝不会进入 prompt，
# 但当单用户可见文档占比较低时存在漏召回风险；彻底消除需按权限分库或换用支持 metadata filter 的向量库。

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

# 噪声分布基线说明：
# estimate_stats 通过随机采样估计库内无关文本对的余弦分布，用于将绝对相似度转换为无量纲 Z-score（供可选 min_z 门禁拦截跑题请求）。
# 绝对余弦阈值受语料同质化与模板水位影响明显，不适合跨库复用；库少于 3 块或全库内容重复时统计退化，需拦截并报错。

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


# ── 分库与后过滤演进边界（对应 tests/acl_split.py 与 tests/acl_narrow.py 评估结论）──
# 候选取 k * factor 时，按 500 轮随机权限矩阵模拟，可见占比 20% 时漏召回概率达 25.6%，
# 可见占比 >= 30% 时漏召回降至 1.2%。
# - 部门数量 <= 10 且最小可见占比 < 30%：可按部门拆分为独立索引（消除漏召回，需服务端严格校验身份路由）。
# - 部门数量 > 10 或需复杂多维过滤：应迁移至原生支持 metadata filter 的向量数据库（如 pgvector / Milvus / Qdrant）。

def replace_vector(out_dir: Path, chunk_index: int, text: str) -> None:
  """替换第 chunk_index 块的向量：只对新正文重算一次 embedding，不重建整索引，也不写 kb_meta.json。"""
  faiss_index, _ = load(out_dir)
  rows=np.stack([faiss_index.reconstruct(i) for i in range(faiss_index.ntotal)])
  new_vec = np.array(embed([text]), dtype="float32")
  faiss.normalize_L2(new_vec)
  rows[chunk_index] = new_vec[0]
  new_index = faiss.IndexFlatIP(EMBED_DIM)
  new_index.add(rows)
  faiss.write_index(new_index, str(out_dir / "kb.faiss"))

def delete_vector(out_dir: Path, chunk_index: int) -> None:
   """移除第 chunk_index 块的向量并重建索引（不调用 embed）；后续块号前移由调用方同步 kb_meta.json。"""
   faiss_index, _ = load(out_dir)
   rows = np.stack([faiss_index.reconstruct(i) for i in range(faiss_index.ntotal) if i != chunk_index])
   new_index = faiss.IndexFlatIP(EMBED_DIM)
   new_index.add(rows)
   faiss.write_index(new_index, str(out_dir / "kb.faiss"))