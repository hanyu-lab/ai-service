# 多格式文档加载：按后缀分派，新增格式 = 表里加一行 + 写一个 loader。
#
# ── 11-17：load() 出来的字符数（样本同源于 README.md，5177 字符）
#   .md 5177 ｜ .txt 5177 ｜ .pdf 5407 ｜ .docx 5122
#   pdf 多 230 = 4 个页脚（日期 + "file:///...1/4"）约 +260，markdown 符号渲染后
#     不再以字符存在约 -30；页脚每页一个，夹在正文中间（第 1 个在第 1634 字符）
#   docx 少 55 = 换行符减少量：原文 198 行 198 个 \n（末行也带），滤掉 54 个空行
#     剩 144 段，"\n".join 只给 143 个 \n，198 - 143 = 55
#
# ── 11-18：四份切块对照（tests/format_compare.py）
#   .md 13 ｜ .txt 13 ｜ .pdf 13 ｜ .docx 13
#   块数只看标题行在不在，与空行、页脚无关（split_by_heading 判 line.startswith("##")）
#     pdf 的 ## 原样保留（Chrome 把 md 当纯文本打印）；docx 的 ## 是纯文本写进去的
#     ⚠️「pdf 渲染丢 ## ⇒ 切不出」只在 md→HTML→PDF 的真渲染样本上成立，这份不是
#   差异全在块内，不在块数：
#     pdf  末块直接接上 "2026/11/17 12:56 file:///...4/4"；另三个页脚落进
#          二、配置 key / POST /analyze / 五、日志 —— 位置由分页决定，换字号就换块
#     docx 每块少的字符 = 该节空行数（开头 186→182、POST /chat 169→163）
#          内容一字不差，只是 \n\n 变成 \n
#
# ── 通则（跨格式）
# ⚠️ docx 读回来没有 \n\n，段边界与段内换行同形；Word 分段靠段后间距，不敲空行
# ⚠️ doc.paragraphs 只有正文段落，表格文字不在其中（未实测）


from pathlib import Path
from pypdf import PdfReader
from docx import Document


BASE = Path(__file__).parent.parent        # 项目根，样本都相对这里取

def _load_text(p: Path) -> str:
    return p.read_text(encoding="utf-8")

def _load_pdf(p: Path) -> str:
    reader = PdfReader(str(p))                     # pypdf 只吃字符串路径
    parts = []
    for page in reader.pages:                      # 逐页
        parts.append(page.extract_text() or "")    # 扫描页返回 None，兜成空串
    return "\n".join(parts)

def _load_docx(p: Path) -> str:
    doc = Document(str(p))              # 打开文档（表格文字不在 paragraphs 里）
    parts = []
    for para in doc.paragraphs:         # doc.paragraphs 只含正文段落
        parts.append(para.text)         # 一段 → 一段纯文本
    return "\n".join(parts)             # 必须用换行连接，否则全粘成一行


HANDLERS = {
    ".txt": _load_text,
    ".md": _load_text,
    ".pdf": _load_pdf,
    ".docx": _load_docx,
}

def load(path) -> str:
    p = Path(path)
    handler = HANDLERS.get(p.suffix)
    # 按 p.suffix 从表里取
    if handler is None:
        raise ValueError(f"不支持的格式：{p.suffix}")
    return handler(p)

def load_pages(path) -> list[tuple[int, str]]:
    """按页读，返回 [(页号, 该页文本)]。非 pdf 返回 [(1, 全文)]。"""
    p = Path(path)
    if p.suffix == ".pdf":
        reader = PdfReader(str(p))
        page_texts = []
        for page_no,page in enumerate(reader.pages,start= 1):                      
            page_texts.append((page_no,page.extract_text() or "")) 
        return page_texts
    return [(1, load(p))]




if __name__ == "__main__":
    print(len(load(BASE / "README.md")))
    print(len(load(BASE / "tests/samples/readme.pdf")))
    print(len(load(BASE / "tests/samples/readme.txt")))
    print(len(load(BASE / "tests/samples/readme.docx")))
    r = load_pages(BASE / "tests/samples/readme.pdf")
    print(len(r), r[0][0], r[-1][0])


