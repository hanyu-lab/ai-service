# 昨天同一个问题「怎么把服务跑起来」用关键词法是 0 命中：文档里写的是 uvicorn app.main:app，字面一个字都不重合
# 向量法把问题和 10 个标题各转成 1024 维向量，按余弦排序，「三、启动」0.6381 排第一。关键词认字，向量认意思
# uvicorn 是翻过文档才知道的词，真实提问不会带；靠人提前猜中文档用词不算检索能力
# 这里只用标题转向量验证召回，答案还在正文里；命中标题后要把对应 content 取出来拼进 prompt


from pathlib import Path
from service.text_splitter import split_by_heading
from service.embed_client import embed
from embed_probe import cosine_similarity

text = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
blocks = split_by_heading(text)
question = "怎么把服务跑起来"
docs = [b["title"] + "\n" #+ b["content"] 
        for b in blocks]
inputs = [question] + docs
v = embed(inputs)
print("块数:", len(blocks), "向量数:", len(v))

scores = []
for i in range(len(blocks)):
    s = cosine_similarity(v[0], v[1 + i]) #v[0]是问题。
    scores.append((s, blocks[i]["title"]))

scores.sort(reverse=True)
# 元组写成 (分数, 标题)，分数放第一位 
# scores.sort(reverse=True) 默认按元组第一个元素比，正好是分数降序；
# 写成 (标题, 分数) 就变成按标题排了。分数相同时标题才当次级键，不影响看 top3。
for s, title in scores[:3]: 
    print(round(s, 4), title)#round作为取整函数

