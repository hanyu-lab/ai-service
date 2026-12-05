# 切块层：把一整篇文本变成「块」列表，交给 kb_store.build() 向量化。
#
# 两条路线，判据是「文本里有没有 ## 行」：
#   split_by_heading —— 有 ## 标题行（md / docx）⇒ README 18 块（11-24 扩写前 13），标题可用，语义边界天然对齐
#   split_text       —— 没有结构标记（pdf / txt）⇒ 定长切，261 页手册切出 72 块
# ⚠️ 调用方是拿扩展名**近似**判断的（`rag_pipeline.ingest()` 里 `if suffix in (".md", ".docx")`），
#    不是真的扫全文去找 ##。这两种格式与结构恰好一一对应，省一次全文扫描；
#    以后接 .rst / .html 这类「看扩展名猜不准」的格式，才需要改成真探测。
# ⚠️ 真实 pdf 文本里没有 ## 行，拿 split_by_heading 去切只会得到 1 块（标题仅「（开头）」）
#     实测：03 操作手册 28403 字符 → split_text 72 块 / split_by_heading 1 块

# 返回类型不同，调用方要跟着变：
#   split_text        → list[str]，每块是裸字符串
#   split_by_heading  → list[dict]，每块 {"title": ..., "content": ...}（字段名不是 text）


# chunk_size 管单块最多多少字符，决定一次召回能带多少信息
# overlap 管相邻块重复多少字符，防止知识点被切在边界上
# 切太大：混进无关内容，token 涨回去，退化成全塞
# 切太小：语义被切碎，回答要拼好几块
#
# overlap=0：步长等于 chunk_size，天然支持，块之间不重复
# 尾块不足 chunk_size：切片越界自动截到末尾，不写 if；三组末块都到 README 结尾
# overlap>=chunk_size：步长<=0 会死循环，这里选择报错（参数写死在代码里，错配应立刻暴露）
def split_text(text, chunk_size, overlap) -> list[str]:
    if(overlap>=chunk_size):
        raise ValueError("overlap 必须小于 chunk_size")

    start=0
    chunks=[]
    while start < len(text):
        a=start
        b=start+chunk_size
        start+=chunk_size - overlap
        chunks.append(text[a:b])
    return chunks


# 定义函数根据标题拼接对应内容，确保每一级标题下的内容与标题一一对应
# 判据是行首的 ##，与空行、页脚无关；文本里一个 ## 都没有时只会产出「（开头）」一块
def split_by_heading(text) -> list[dict]:
    blocks = []
    current = {"title": "（开头）", "content": ""}
    for line in text.splitlines():
        if line.startswith("##"):
            if current is not None:
              blocks.append(current)

            current = {"title": line.lstrip("# "), "content":""}

        elif current is not None:
            current["content"] += line + "\n"

    if current is not None:
      blocks.append(current)

    return blocks
