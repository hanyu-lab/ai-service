# 把 README 变成一个能按相似度查的向量库，并把它存到磁盘上。
# 第一次运行建库并存盘；之后运行直接读回，不再重新转向量。

# 拼文件路径用的工具
from pathlib import Path
# 把 README 按标题切成一块一块
from service.text_splitter import split_by_heading
# 把文字转成向量；EMBED_DIM 是每条向量的维度，1024
from service.embed_client import embed, EMBED_DIM
# 把 Python 列表变成 FAISS 要的二维数组
import numpy as np
# 向量索引：归一化、建库、存盘、读回都靠它
import faiss
# 把块的标题和正文存成文本文件
import json


# 向量库写在哪个文件，和本脚本同目录
faiss_path=Path(__file__).parent / "knowledge_base.faiss"
# 块原文写在哪个文件
json_path=Path(__file__).parent / "knowledge_base.json"
# 两个文件都在、且不是空文件，说明上次已经建过库
if Path(faiss_path).exists() and Path(json_path).exists() and faiss_path.stat().st_size>0 and json_path.stat().st_size>0:
  # 把上次的向量库读回来，不用重新转向量
  index=faiss.read_index(str(faiss_path))
  # 以只读方式打开块原文文件，f 是文件句柄
  with open(json_path, "r", encoding="utf-8") as f:
    # 读回 13 个块，顺序和向量库的行号一致
    blocks=json.load(f)
  # 打印库里向量条数和块数，确认读回成功
  print("读回", index.ntotal, len(blocks))

# 文件不在或是空的，就从头建一次库
else:
    # 读 README 全文
    text = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    # 按标题切成 13 块，每块有 title 和 content
    blocks = split_by_heading(text)
    # 把每块的标题和正文用换行拼成一条完整文本
    docs = [b["title"] + "\n" + b["content"] 
            for b in blocks]
    # 一次请求把 13 条文本全转成向量，不循环发 13 次
    vectors=embed(docs)
    # 转成 13 行 1024 列的 float32 二维数组
    arr=np.array(vectors, dtype="float32")
    # 原地归一化：每行长度变 1，方向不变
    faiss.normalize_L2(arr)
    #归一化把每个向量的模长固定成 1，让内积分数只反映方向接近程度；方向承载语义，文本字数不直接参与打分。分数高 ≠ 业务上正确。
    # 造一个 1024 维、按内积打分的空索引
    index=faiss.IndexFlatIP(EMBED_DIM)
    # 把 13 行向量塞进去，按行编号 0 到 12
    index.add(arr)
    # 打印形状、库里条数、第一行长度，确认建库没问题
    print(arr.shape,index.ntotal,np.linalg.norm(arr[0]))    
    # 把索引写成二进制文件，下次直接读回
    faiss.write_index(index, str(faiss_path)) #写向量库
    # 以写入方式打开块原文文件
    with open(json_path, "w", encoding="utf-8") as f:
      # 把 13 个块写成 JSON，ensure_ascii=False 让中文保持原样
      json.dump(blocks, f, ensure_ascii=False) #写块列表

question = "这个服务怎么开起来"
res=embed([question])
q=np.array(res, dtype="float32")
faiss.normalize_L2(q)
D, I = index.search(q, 3)
print(D,I)
for j in range(3):
    i = I[0][j]
    score=D[0][j]
    b = blocks[i]
    print(score, b["title"], b["content"][:80])
