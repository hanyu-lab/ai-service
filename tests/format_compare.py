# 实测样本同源于 README.md（5177 字符），四格式各跑一次：
#   load() 长度   .md 5177 ｜ .txt 5177 ｜ .pdf 5407 ｜ .docx 5122
#   切块数        .md  13   ｜ .txt  13   ｜ .pdf  13   ｜ .docx  13
#
# 块数一样，因为 split_by_heading 判的是 line.startswith("##")：
#   pdf 的 ## 原样保留（Chrome 把 md 当纯文本打印，不是渲染成 HTML），
#   docx 的 ## 是纯文本写进去的。⚠️ 只有 md→HTML→PDF 的真渲染样本才会丢 ##。
#
# 差异全在块内：
#   pdf  4 个页脚（日期 + file:///...n/4）夹在正文中间，分别落进 二、配置 key /
#        POST /analyze / 五、日志 / 已知限制 —— 位置由分页决定，换字号就换块
#   docx 每块少的字符 = 该节空行数（如 POST /analyze 638→629），内容一字不差；
#        读回来没有 \n\n，段边界与段内换行同形（Word 靠段后间距分段，不敲空行）
#
# ⚠️ doc.paragraphs 只有正文段落，表格文字不在其中。


from pathlib import Path
from service.text_splitter import split_by_heading
from service.document_loader import load

ROOT = Path(__file__).parent.parent
SAMPLES = Path(__file__).parent / "samples"

FILES = {
    "md":   ROOT / "README.md",
    "txt":  SAMPLES / "readme.txt",
    "pdf":  SAMPLES / "readme.pdf",
    "docx": SAMPLES / "readme.docx",
}

for tag, p in FILES.items():
    text = load(p)                                    # 1 出文本
    blocks = split_by_heading(text)                   # 2 切块
    print(tag, len(text), len(blocks))                # 3 字符数 + 块数
    print(blocks[0]["title"], blocks[0]["content"][:80].replace("\n", " "))
    print(blocks[-1]["title"], blocks[-1]["content"][-80:].replace("\n", " "))

    # 4 首块：标题 + content 前 80 字
    # 5 末块：标题 + content 末 80 字
