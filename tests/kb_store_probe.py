from service.text_splitter import split_by_heading
from service import document_loader
from service import kb_store
from pathlib import Path

OUT_DIR = Path(__file__).parent / "out_dir"
OUT_DIR.mkdir(parents=True, exist_ok=True)      # 单独一行，不管返回值

README = document_loader.load(Path(__file__).parent.parent / "README.md")

blocks=split_by_heading(README)
chunks = []
for i, b in enumerate(blocks):        # enumerate 同时给下标和元素
    chunks.append({
        "text": b["title"] + "\n" + b["content"],   # 键: 值，冒号
        "source": "README.md",
        "page": None,
        "index": i,                                  # 这里的 i 是下标数字
    })



try:
    index, meta = kb_store.load(OUT_DIR)        # 有库就直接读
    print("读回", index.ntotal, len(meta))
except FileNotFoundError:
    kb_store.build(chunks, OUT_DIR)             # 没库才建
    index, meta = kb_store.load(OUT_DIR)
    print("新建", index.ntotal, len(meta))

hits = kb_store.search("怎么把服务跑起来", 3, OUT_DIR)
for h in hits:
    print(round(h["score"], 4), h["index"], h["text"][:40].replace("\n", " "))
