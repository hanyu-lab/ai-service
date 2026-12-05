# 为什么用余弦不用欧氏：余弦只看方向不看长度，文本长短差异大时欧氏会被长度带跑；向量归一化后余弦 ≡ 内积（有些库只算 np.dot）
# 判断依据：问「像不像」用余弦，问「数值差多少」用欧氏；两个向量必须同一个模型、同一维度才可比
# 苹果那对字面接近、意思不同却仍偏高：余弦反映用词与语境的接近，不等于业务意义正确

import numpy as np 
from service.embed_client import embed
#余弦相似算法
def cosine_similarity(a, b) -> float:
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
if __name__ == "__main__":
    texts = [
        "怎么把服务跑起来",
        "三、启动",
        "一、依赖安装",
        "苹果手机多少钱",
        "苹果多少钱一斤",
    ]
    v = embed(texts)#v里面5个向量值

    #调用判断各组文字余弦相似度
    pairs = [
        ("怎么把服务跑起来 vs 三、启动", 0, 1),
        ("怎么把服务跑起来 vs 一、依赖安装", 0, 2),
        ("怎么把服务跑起来 vs 怎么把服务跑起来", 0, 0),
        ("苹果手机多少钱 vs 苹果多少钱一斤", 3, 4),
    ]

    for name, i, j in pairs:
        print(name, round(cosine_similarity(v[i], v[j]), 4))#4是保留4位浮点数

