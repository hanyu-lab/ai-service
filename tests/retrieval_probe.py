# 问题1「启动命令是什么」：字符块命中 4 / 标题块命中 5，多数只因含「启动」二字被召回
# 问题2「怎么把服务跑起来」：用「跑起来」匹配，两组块都是 0 命中；文档里写的是 uvicorn app.main:app
# 字面匹配只认相同的字，语义相同但用词不同就漏召回；uvicorn 是翻过文档才知道的词，真实提问不会带
# 要按意思找，得先把问题和块都变成向量，按距离排序 ⇒ W10 任务3 Embedding


from pathlib import Path
from service.text_splitter import split_text, split_by_heading
text = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")


char_chunks = split_text(text, 500, 100)
head_chunks = split_by_heading(text)
print("字符块:", len(char_chunks), "标题块:", len(head_chunks))

print("--- 问题1:启动命令是什么 ---")
for n in range(len(char_chunks)):
    if "启动" in char_chunks[n] or "uvicorn" in char_chunks[n]:
        print("字符块", n, char_chunks[n][:80])
for n in range(len(head_chunks)):
    c = head_chunks[n]["content"]
    if "启动" in c or "uvicorn" in c:
        print("标题块", n, head_chunks[n]["title"], c[:80])


print("--- 问题2:怎么把服务跑起来 ---")
hits = 0
for n in range(len(char_chunks)):
    if "跑起来" in  char_chunks[n]:
        print("字符块", n, char_chunks[n][:80])
        hits+=1
for n in range(len(head_chunks)):
    c = head_chunks[n]["content"]
    if "跑起来" in  c :
        print("标题块", n, head_chunks[n]["title"], c[:80])
        hits+=1
print("总命中块数:", hits)
