# pdf 的页是排版单位，不是语义单位：页边界跟章节边界无关
# 换行断裂：一句说明被拆到两页，拼回来时中间夹着页眉页码
# 页眉页脚混入：本次样本里大量页只有 22/23 字符，多是页码或截图页；封面的公司名、日期也被当成正文
# 多栏乱序：左右两栏按视觉位置抽取时会交错，读出来不是原句顺序
# 扫描件无文字层：extract_text() 返回 None，本次用 or "" 兜住，这类页只能走 OCR

import sys
from pathlib import Path
from pypdf import PdfReader
from service.text_splitter import split_text
# 默认使用 tests/samples/readme.pdf；如需测试指定文档，可通过命令行参数传入路径：
#   python tests/pdf_probe.py "./path/to/your.pdf"
pdf = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "samples" / "readme.pdf"
reader = PdfReader(str(pdf))

texts = []
for page in reader.pages:
    texts.append(page.extract_text() or "")

full_text = "\n".join(texts)
pdf_chunks = split_text(full_text, 500, 100)
print("PDF 全文字符数:", len(full_text))
print("按 (500,100) 切出的块数:", len(pdf_chunks))
