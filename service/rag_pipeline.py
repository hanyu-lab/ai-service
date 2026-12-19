# service/rag_pipeline.py
# RAG 服务层编排：ingest 负责离线建库，ask 负责在线检索与引用溯源回答。
#
# 六步闭环：
#   1. 解析：按扩展名读取全文或逐页文本
#   2. 切块：md / docx 按 ## 标题切分；pdf / txt 逐页定长滑窗切分
#   3. 清洗：移除跨页高频重复模板行并过滤极短噪声块
#   4. 入库：批处理 Embedding → L2 归一化 → FAISS IndexFlatIP + kb_meta.json 落盘
#   5. 检索：k * factor 宽召回 + acl 过滤，可选 top1 Z-score 门禁拦截跑题提问
#   6. 回答：强制句末 [#块号] 引用，经 cited_hits 校验无有效引用时强制拒答
#
# 三层防线分工：
#   - Z-score 门禁：识别明显跑题请求（省开销，不替代相关性判断）
#   - 引用标记校验：拦截模型脱离检索结果编造答案
#   - 模型语义判断：判断候选块是否真正足以回答当前问题

import re
from pathlib import Path
from service import document_loader, kb_store
from service.text_splitter import split_text, split_by_heading
from service import llm_client,answer_cache
from service import cleaner
from config.settings import settings
import time
from utils.logger import logger

class RagError(Exception):
    """RAG 链路的可预期错误：调用方传的东西不对，不是服务坏了。"""
    def __init__(self, code: str, message: str):
      super().__init__(message)
      self.code=code
      self.message=message

# out_dir 是什么
# 它是一个文件夹路径，用来指定「建好的库要写到哪里」。
def ingest(path, out_dir, chunk_size: int | None = None, overlap: int | None = None) -> dict:
    """把一份文档吃成向量库，返回 {source, chunks, chars} 供调用方打印。"""
    t0 = time.perf_counter()

    # 签名留 None 是给单次覆盖留口：不传就用全局配置，传了只影响这一次调用
    if chunk_size is None:
        chunk_size = settings.rag_chunk_size
    if overlap is None:
        overlap = settings.rag_overlap

    p = Path(path)
    out_dir = Path(out_dir)
    # 提前保留原始后缀：load() 返回纯文本后将丢失格式与分页上下文
    suffix = p.suffix
    try:
        text = document_loader.load(p)
    except ValueError as e:
        raise RagError("UNSUPPORTED", str(e)) from e
    if not text.strip():
        raise RagError("EMPTY_DOC", "文档没有可提取的文本")

    # 按格式分派切块策略：带标题文档保留结构，无结构文档逐页滑窗切分
    if suffix in (".md", ".docx"):
        blocks = [(None, b["title"] + "\n" + b["content"]) for b in split_by_heading(text)]
    else:
        blocks = []
        for page_no, page_text in document_loader.load_pages(p):
            for s in split_text(page_text, chunk_size, overlap):
                blocks.append((page_no, s))

    # 归一化为统一 chunk 结构并附加块级部门 acl
    def acl_for(source_name):
        if source_name.endswith(".md"):
            return ["tech", "hr"]
        return ["tech"]

    chunks = []
    for i, (page, b) in enumerate(blocks):
        chunks.append({
            "text": b,
            "source": p.name,
            "page": page,
            "index": i,
            "acl": acl_for(p.name),
        })

    # 清洗跨页模板行并移除极短噪声块
    patterns = cleaner.detect_boilerplate(chunks)
    cleaned = cleaner.strip_boilerplate(chunks, patterns) if patterns else 0
    before = len(chunks)
    chunks = [c for c in chunks if len(c["text"].strip()) >= 20]
    # 重新编号，保证 index 与列表下标一致
    for i, c in enumerate(chunks):
        c["index"] = i
    dropped = before - len(chunks)

    # 写入 FAISS 索引与元数据文件
    out_dir.mkdir(parents=True, exist_ok=True)
    kb_store.build(chunks, out_dir)
    answer_cache.bump_kb_version()
    logger.info(f"ingest | src={p.name} | chunks={len(chunks)} | chars={len(text)} | cleaned={cleaned} | dropped={dropped} | dir={out_dir.name} | {round((time.perf_counter()-t0)*1000)}ms")
    return {"source": p.name, "chunks": len(chunks), "chars": len(text),
            "cleaned": cleaned, "dropped": dropped}




def ask(question: str, out_dir, user: dict, k: int | None = None, min_z: float | None = None) -> dict:

    """问题 → 检索 → 拼 prompt → 出答案。返回 {answer, sources}。"""
    out_dir = Path(out_dir)
    t0 = time.perf_counter()   # 计时起点，用 perf_counter 不用 time.time（前者单调递增，不受系统改时间影响）
    stats = {}

    if k is None:
        k = settings.rag_top_k
    if min_z is None:
        min_z = settings.rag_min_z

    # 1 检索：一行，别重写
    hits =  kb_store.search(question, k, out_dir,user,stats)
    tag = (f"ask | q={question[:20]} | dept={user.get('dept')} | k={k} "
        f"| cand={stats.get('cand')} | vis={stats.get('visible')} | ret={stats.get('ret')} | top1={stats.get('top1')}")

    if not hits:
        logger.info(f"{tag} | cited=- | min_z={min_z if min_z is not None else 'off'} | tok=0 | {round((time.perf_counter()-t0)*1000)}ms | 空结果")
        return{"answer": "资料中没有相关内容", "sources": []}

    # 可选 Z-score 门禁：仅针对 hits[0] 拦截明显跑题的查询；单库噪声分布存在统计波动，阈值取整数即可
    if min_z is not None:
        noise= kb_store.estimate_stats(out_dir)
        z=(hits[0]["score"] - noise["mean"]) / noise["std"]
        if(z<min_z):
            logger.info(f"{tag} | cited=- | min_z={min_z} z={z:.2f} | tok=0 | {round((time.perf_counter()-t0)*1000)}ms | 门禁拦截")
            return {"answer": "资料中没有相关内容", "sources": []}

    # 2 拼 context：每块前面加标识，让模型和你都知道这块来自哪
    context ="\n\n".join(f"【{h['source']} #{h['index']}】\n{h['text']}"for h in hits)

    # 3 两条 messages：system 定约束 + user 放资料和问题
    messages=[{"role":"system",
            "content":"""
            你是项目文档助手。只依据用户提供的资料回答，不要使用资料以外的知识。如果资料里没有能回答问题的内容，直接回答「资料中没有相关内容」，
            不要推测，不要补充。另外你还要做三件事凡是从资料里得出的内容，在句末标出所依据的块号，格式就用方括号加井号加数字 eg:[#73].
            块号取自 user 资料里 【文件名 #块号】 那个 # 后面的数字，不是第几条
            一句都没用到资料时，不要标任何块号"""},
            {"role":"user","content":"资料：\n" + context + "\n\n问题:" + question}]

    # 4 出答案
    answer, usage = llm_client.chat(messages, return_usage=True)
    used = [h["index"] for h in cited_hits(answer, hits)]
    # 4.5 一句引用都没有 ⇒ 这答案在资料里找不到依据（多半是模型自己编的）
    if not used:
        answer = "资料中没有相关内容"
    # 5 返回，sources 的形状跟 rag_chain.ask() 不一样，见下
    outcome = "ok" if used else "ok-无引用"
    logger.info(f"{tag} | cited={used} | min_z={min_z if min_z is not None else 'off'} | tok={usage.total_tokens if usage else 0} | {round((time.perf_counter()-t0)*1000)}ms | {outcome}")


    return {"answer": answer, "sources": [
        {
            "source": h["source"],
            "page": h["page"],
            "index": h["index"],
            "score": round(h["score"], 4),
            "snippet": make_snippet(h["text"], question),
            "used":h["index"] in used,
        }
        for h in hits
    ]}
    

def cited_hits(answer: str, hits: list) -> list:
    """从答案里抠出 [#N] 的块号，返回 hits 里真被引用的那些块。"""
    raw = re.findall(r"\[#(\d+)\]", answer)
    ints = [int(n) for n in raw]
    cited = [h for h in hits if h["index"] in ints]
    return cited


def make_snippet(text: str, question: str, width: int = 120, lead: int = 30) -> str:
    """围绕问题在块里的命中位置截一段；找不到就从头截。

    text     : 块的完整正文（最长 500 字）
    question : 用户这一轮的问题
    width    : 一共截多少字
    lead     : 锚点前面留多少字当上下文，让人看得懂前因
    """
    anchor = -1                                  # 锚点在 text 里的下标；-1 表示没找到

    # 从长到短试问题里的子串：4 个字命中，比 2 个字命中可信得多
    for n in (4, 3, 2):
        # 从问题末尾倒着走：疑问词在句首，实体词在句尾
        for i in range(len(question) - n, -1, -1):#range(len(question) - n为起始, -1终止, -1步长每次减1)
            pos = text.find(question[i:i + n])   # 这一截在块里首次出现的位置，找不到返回 -1
            if pos != -1:
                anchor = pos
                break                            # 只跳出内层循环，外层还在换 n
        if anchor != -1:
            break                                # 这一档已经找到了，别让更短的子串覆盖它

    # 没找到锚点（块和问题没有字面交集）就从第 0 字开始；找到了就从锚点往前退 lead 个字
    # max(0, ...) 不能省：起点为负时切片会从末尾倒数，截出一段不相干的内容，而且不报错
    start = 0 if anchor == -1 else max(0, anchor - lead)
    end = start + width                          # 返回 len(text) 也没事，切片自动截到末尾

    # 只有真被裁掉的那一头才补省略号，两头都没裁时不该冒出「…」
    head = "…" if start > 0 else ""
    tail = "…" if end < len(text) else ""

    return head + text[start:end] + tail



if __name__ == "__main__":
    # 零副作用自检：仅打印当前 RAG 配置参数
    print("chunk", settings.rag_chunk_size, "overlap", settings.rag_overlap,
          "top_k", settings.rag_top_k, "factor", settings.rag_candidate_factor,
          "min_z", settings.rag_min_z)
