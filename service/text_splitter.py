# 文本切块层：将原始文档切分为语义块列表，供向量化入库。
# - split_by_heading: 按 ## 标题行切分，适用于 Markdown / Word 等带层级结构的文档。
# - split_text: 定长滑动窗口切分，适用于 PDF / 纯文本等无显式标题标记的文档。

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
