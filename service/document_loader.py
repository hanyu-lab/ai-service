# 多格式文档加载：按文件扩展名分派加载器（支持 txt / md / pdf / docx）。
# - load(path): 返回完整文本；格式与分页边界信息需在上层通过 suffix / load_pages 获取。
# - docx 正文由段落拼接，不含表格内容；pdf 按页提取文本，扫描页兜底为空串。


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


