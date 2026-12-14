# 语义检索对照脚本：验证关键词无字面重合时，向量检索仍能按语义匹配召回目标章节
# 仅使用标题做向量化召回验证；完整链路需结合正文 content 拼入 prompt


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

