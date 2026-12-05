# service/rag_pipeline.py
# 一句话：ingest 把「文件」变成「可检索的库」，ask 把「问题」变成「答案」。
#
# 切块路线按扩展名近似判断（md/docx 有 ## 结构，pdf/txt 没有）：
#   有 ## 行（md / docx）→ split_by_heading，README 18 块（11-24 扩写前是 13），标题可用
#   没有（pdf / txt）    → 先 load_pages 逐页拿 (页号, 文本)，再对每页 split_text
#                          ⇒ 261 页手册出 272 块，清洗页眉 + 过滤空块后入库 205 块
#   ⚠️ 下面「参数实验」那组 72 / 143 / 95 块是 11-20 **整篇**切的数，当时还没分页。
#      改逐页切以后块数变了（页边界天然成了块边界），但那组结论照样成立 ——
#      三组块数差一倍多、top1 极差只有 0.034，粒度不是这里的瓶颈。
#
# ⚠️ document_loader.load() 返回 str 那一刻，格式与分页信息就丢了 —— 所以 suffix 必须提前取，
#    页码也只能在 _load_pdf 那一层拿（见 11-20 C 块）。

# ── 参数实验（11-20 · 261 页操作手册 28403 字符 · 问「怎么生成邀请链接」）──
#   500/100 步长400 →  72 块 · top1 0.6562（#68 推荐码）· 正确块 #28 排第 2（0.6172）
#   300/100 步长200 → 143 块 · top1 0.6584（「删除用户」）
#   500/200 步长300 →  95 块 · top1 0.6242（推荐码）
#   块数翻倍，分数极差只有 0.034 ⇒ 切块粒度不是这里的瓶颈
#
#   chunk_size / overlap 只动块数与边界：切太细会把一段完整操作劈成两半，
#     前半段单独成块后更聚焦、反而更容易抢 top1（300/100 就是这样丢掉 #28 的）
#   top_k 只动喂给模型几块：3 → 8 答案基本没变，多出的 5 块白烧 token
#
# ⚠️ sources 只说明「检索到了什么」，不说明「模型用了哪一块」：
#    #68 排第一但内容是推荐码，用户会以为答案出自那里。标出真正被引用的块是 11-21 补的
#    ——见 cited_hits / sources 里的 used 字段，不是这里要做的活。


# ── 六步闭环（改任何参数，先在这里定位它落在哪一步）──
#   步      输入                 输出                                         花钱
#   解析    文件路径             全文 str（格式与页码在这一步就丢了）             —
#   切块    全文 str             块列表 list[dict]：text/source/page/index      —
#   向量化  每块的 text 列表     float32 (n, 1024)                     embed ×1（建库时跑一次）
#   入库    向量 + 元数据        kb.faiss + kb_meta.json                        —
#   检索    问题 + k             top-k 块 + score                      embed ×1（每问一次）
#   回答    块 + 问题            答案字符串 + sources                    chat  ×1（每问一次）
#
#   两处花钱都在外部接口上，其余全是本地计算或读盘：
#     embed 出现在「向量化」和「检索」两处 —— 建库一次，之后每问一次
#     chat  只出现在「回答」

# ── 引用归属（11-21 任务2 B 块）──
#   弱引用 = sources 原样列出 top-k，只说明「检索到了什么」
#   强引用 = prompt 要求模型在答案里标 [#块号]，cited_hits 抽出来打 ★
#
#   实测 out_pdf·问「怎么生成邀请链接」：3 条来源只有 #73 带 ★
#     #257（推荐码）0.6039 / #256（密码规则）0.5818 —— 分数不低，模型一个字没用
#   实测 out_readme·问「怎么把服务启动起来」：
#     top-k 第 1 名 #1（目录结构）0.5887，引用 0 次
#     第 3 名 #4（三、启动）0.5522，引用 3 次
#   ⇒ 排序 ≠ 引用。分数只说明「字面像不像」，不说明「答案用没用它」。
#     #1 排第一是因为它含「main.py 启动入口」几个字，但那是目录清单，装不了答案。
#
#   ⚠️ 让人模型自报 = 让被告作证，三种错里只有一种能机械发现：
#     编造不存在的号 → 能挡（不在 hits 里就丢，见 cited_hits）
#     标了但没参与   → 只能抽查
#     该标却没标     → 只能抽查
#   ⚠️ snippet 的截窗（make_snippet）：按 4/3/2 字从长到短、每个长度从问题末尾倒着找锚点，
#     命中就围绕它取 120 字（前面留 30 字上下文）。解决「重点在块后半段」——
#     #73 现在直接截到「点击【生成邀请链接】按钮」那段，不再从「用户操作手册 第 63 页」起。
#     但解决不了「问法与文档用词不一致」：#127 用户问「新增赛事」、文档写「创建赛事」，
#     字面找不到锚点 ⇒ 退回从头截，操作步骤仍在窗口外。这类要靠语义，不是截窗能修的。

# ── 阈值为什么定不出来（11-23 实测，推翻 11-21 的 0.5）──
#   11-21 在 out_pdf 上测：有答案 0.678~0.790 / 无答案 0.440~0.455，间隙 0.223 ⇒ 定了 0.5。
#   11-23 用 estimate_stats 重测，发现那个间隙是巧合：
#     正确答案 #73 = 0.7234，而「库里随便两块无关内容」的 95 分位 = 0.734
#     ⇒ 正确答案比噪声地板还低，任何绝对阈值都会误拦。
#
#   根因：余弦分数衡量「像不像」，不衡量「能不能答」。
#     无关内容只要用词相近（都含「生成」「链接」）就能到 0.62；
#     正确答案因为块里混着别的内容，反被稀释到 0.72。两个分布是重叠的，切不开。
#
#   ⇒ 判据改成「答案有没有引用」：cited_hits 一条 [#N] 都抽不到 ⇒ 这句没有依据 ⇒ 判无答案。
#     这条同时挡住模型硬编 —— 编出来的话标不出块号，自动失效。
#     min_z 只作可选前置（省钱用），默认 None 不筛，不承担正确性。
#
#   换算成 z 之后才终于分得开（out_pdf 205 块 · mean 0.576 / std 0.074 · 11-23）：
#     问题                top1    z       第2条 z  第3条 z
#     怎么修改密码        0.7666  2.58    2.28     2.03
#     怎么新增赛事        0.7340  2.14    1.64     1.24
#     怎么生成邀请链接    0.7241  2.00    0.66     -0.21
#     明天天气怎么样      0.4176  -2.14   -2.19    -2.20
#     —— 随机块对 p95     0.6857  1.48
#   ⇒ 有答案最低 2.00σ、没答案最高 -2.14σ，中间空了 4.1σ。这是 0.5 从来没给过的余量。
#     但第 2/3 条一路滑到负值 ⇒ z 只判第一名，不逐条筛。
#
#   ⚠️ 但 z 也分不开「相关但答不了」—— 这是今天撞的第二次同一件事。
#     问「怎么新增赛事」，top1 #113 = 0.7334（z 2.13，比三个真答案都高），正文是
#     「2）在赛事列表点击【编辑】，上传封面、填写赛事链接，保存修改。」—— 讲的是**编辑**赛事，
#     问的是**新增**，字面全对得上，内容答不了。模型看了 113/114/125 三块后自己回
#     「资料中没有相关内容」，引用 0 条 ⇒ 判对。
#     第一次是 #1 目录结构排第一、模型引用 0 次（11-21）。
#   ⇒ 三层各管一段，谁也替不了谁：
#       分数 / z   管「字面像不像」        —— 拦跑题，判不了能不能答
#       引用标记   管「这句话有没有依据」  —— 拦编造，前提是模型老实
#       模型自己   管「这段内容能不能回答这个问题」—— 唯一能判这层的，但它会编，所以要引用标记盯着
#     所以别因为 min_z 在某次实验里「看起来拦对了」就以为它能替掉另外两层。

import re
from pathlib import Path
from service import document_loader, kb_store
from service.text_splitter import split_text, split_by_heading
from service import llm_client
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
    out_dir=Path(out_dir)
    # 空 0 —— 先定路线，并把理由写成注释（两行就够）
    # 路 A：在这行取 p.suffix，document_loader 一行不动。改动最小。
    suffix=p.suffix
    # 空 1 —— 读文本
    try:
        text =document_loader.load(p)
    except ValueError as e:
      raise RagError("UNSUPPORTED", str(e)) from e
    if not text.strip():
        raise RagError("EMPTY_DOC", "文档没有可提取的文本")

    # 空 2 —— 按格式选路线，拿到 blocks
    #   两条路返回的形状不一样，这点先想清楚再往下写
    if suffix in (".md", ".docx"):
      blocks=[(None,b["title"] + "\n" + b["content"]) for b in split_by_heading(text)]
    else:
      blocks=[]
      for page_no, page_text in document_loader.load_pages(p):# 外层遍历 load_pages 的每个 (页号, 页文本)，内层对该页调 split_text
         for s in split_text(page_text, chunk_size, overlap):
            blocks.append((page_no, s))
    
    # 空 3 —— 归一化成 chunks，四个键：text / source / page / index
    #   text 怎么拼，翻你昨天写的 kb_store_probe.py 第 15 行；
    #   只留 content 会丢标题语义
    #   在模块里加一个小函数 acl_for(source_name)，收文件名、返回这个列表
    #   在 ingest() 里拼 chunk 的时候，加一个 "acl" 字段，值用 acl_for(p.name)
    #   别忘了 ingest() 结束会调 kb_store.build()，那边不用你改
    def acl_for(source_name):
        
        if(source_name.endswith(".md")):
            return["tech", "hr"]
        else:
            return["tech"]
    chunks = []
    for i, (page,b) in enumerate(blocks):        # enumerate 同时给下标和元素
        chunks.append({
            "text": b,   # 键: 值，冒号
            "source": p.name,
            "page": page,
            "index": i,                                  # 这里的 i 是下标数字
            "acl":acl_for(p.name)
        })

    # 清掉模板行：页眉页脚这类「在多数块里重复出现」的内容会拉高所有块之间的相似度
    patterns = cleaner.detect_boilerplate(chunks)
    cleaned = cleaner.strip_boilerplate(chunks, patterns) if patterns else 0
    # 清洗后只剩页眉的块会变成空块 —— 向量完全相同，会污染检索和统计。过滤掉。
    before = len(chunks)
    chunks = [c for c in chunks if len(c["text"].strip()) >= 20]
    # 重新编号：kb_store.load() 里有 「index 必须等于列表下标」的断言
    for i, c in enumerate(chunks):
        c["index"] = i
    dropped = before - len(chunks)

    # 空 4 —— 建库 
    out_dir.mkdir(parents=True, exist_ok=True)
    kb_store.build(chunks, out_dir) # 每次重建：换文档必须重建，否则读到的是上一份的块
    # 空 5 —— 返回 {"source": ..., "chunks": ..., "chars": ...}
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

    # ── 门禁（可选）：top1 够不够格送模型 ──
    #   这不是判据，只是省钱开关。判「答案有没有依据」的是第 176 行 if not used。
    #   默认 None ⇒ 一个条件都不判，所有问题都送模型，靠引用标记兜——不筛也不会答错，只多花一次 chat。
    #
    #   为什么只判 hits[0]：z 只对「第一名」有意义。实测 out_pdf 三问的第 2/3 条能滑到
    #   z = 0.71 / -0.16 / 1.35，而真答案 #114 的 1.79 只比噪声 95 分位的 1.74 高 0.05σ ——
    #   逐条筛必然误伤真答案，所以不做。
    #
    #   为什么取 1.0 这种整数：分母 std 是 30 块采样估出来的（435 对），同一个库两次跑能有 9% 漂移
    #   （0.0681 / 0.0740），0.7241 的 z 跟着在 2.17 和 2.00 之间跳。写 1.3 是假装它很精确。
    #   实测余量：有答案 top1 最低 2.00σ / 跑题问题 -2.14σ ⇒ 取 1.0 各留 1.0σ 和 3.1σ。
    #
    #   与 min_score 的根本区别：0.5 那种绝对分数绑死本库水位（三个库实测 0.6947 / 0.7218 / 0.905），
    #   换库就得重测；z 用本库自己的 mean/std 归一化，换库自动跟着变，没人要跑第二遍。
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
    # 服务层模块不在这里跑实验。建库看 tests/kb_store_probe.py，
    # 看 ask() 的完整输出看 tests/rag_demo.py，acl 对照看 tests/acl_*.py。
    #
    # 原来这里留着一句 print(ingest(PDF, BASE / "out_pdf"))，PDF 还指着桌面某份手册的
    # 绝对路径 —— 谁在项目根跑一次 `python service/rag_pipeline.py`，就会重建 out_pdf
    # 库、真花 embed 额度。11-24 清理时改成零成本自检。
    print("chunk", settings.rag_chunk_size, "overlap", settings.rag_overlap,
          "top_k", settings.rag_top_k, "factor", settings.rag_candidate_factor,
          "min_z", settings.rag_min_z)
