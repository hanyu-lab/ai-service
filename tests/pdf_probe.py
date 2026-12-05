# pdf 的页是排版单位，不是语义单位：页边界跟章节边界无关
# 换行断裂：一句说明被拆到两页，拼回来时中间夹着页眉页码
# 页眉页脚混入：本次 261 页里大量页只有 22/23 字符，多是页码或截图页；封面的公司名、日期也被当成正文
# 多栏乱序：左右两栏按视觉位置抽取时会交错，读出来不是原句顺序
# 扫描件无文字层：extract_text() 返回 None，本次用 or "" 兜住，这类页只能走 OCR

from pathlib import Path
from pypdf import PdfReader
from service.text_splitter import split_text
# 本机绝对路径，换机器要改成自己那份手册。这份 261 页 / 28403 字符，换了样本数字就变
pdf = Path("C:/Users/86186/Desktop/新建文件夹/07中国科学技术馆中国数字科技馆平台迁移项目_通用活动场景操作手册(1).pdf")
reader = PdfReader(str(pdf))

texts = []
for page in reader.pages:
    texts.append(page.extract_text() or "")

full_text = "\n".join(texts)
pdf_chunks = split_text(full_text, 500, 100)
print("PDF 全文字符数:", len(full_text))
print("按 (500,100) 切出的块数:", len(pdf_chunks))
