# service/cleaner.py
# 文档清洗：找出并删掉「在多数块里重复出现」的模板行（页眉、页脚、水印文字）。
#
# 判据是频率而不是内容 —— 换任何文档都能用，不需要预先知道页眉长什么样。
# 数字先归一化成 # 再统计，否则「第 63 页/共 260 页」每页都不一样，永远抓不到。
#
# ⚠️ 实测（11-23 · 261 页手册 · 272 块）：抓到 ['用户操作手册', '第 # 页/共 # 页']，
#    删 520 行（261 块 x 2 行 —— 只有每页第一块带页眉，另 11 块是切块产生的后续块）。
#    噪声基线 0.905 → 0.7336，但检索分数和排名几乎没动（#73 仍是第一，0.7586 → 0.7234）。
#
# ⚠️ 为什么清洗提不了分：检索算的是 query↔block，而 query 里没有页眉，
#    所以页眉对所有候选是一个相同的常数，**只抬高绝对水位，不改相对排序**。
#    清洗的真实收益是省 prompt token、让 snippet 不被页眉占掉开头，不是提升检索。
#
# ⚠️ 真正会破坏检索的是「重复内容」：同一段话出现几十次，那些块向量几乎重合，
#    会霸占整个 top-k 把正确答案挤出去。这函数也能抓，看输出里有没有大段文本就够。

from collections import Counter 
import re

def detect_boilerplate(chunks, threshold: float = 0.5, max_len: int = 40) -> list[str]:
    """找出在多块里重复出现的短行模式，返回归一化后的模式列表。

    判据是「出现在超过 threshold 比例的块里」，不是「等于某个特定字符串」——
    所以换任何文档都能用，不需要预先知道页眉长什么样。
    数字先抹成 # 再统计，否则带页码的行每页都不同，永远抓不到。
    """
    counter = Counter()
    for c in chunks:
        seen = set()
        for line in c["text"].split("\n"):
            line = line.strip()
            if not line or len(line) > max_len:
                continue
            if line.startswith("```") or line.startswith("~~~"):
                continue
            seen.add(re.sub(r"\d+", "#", line))   # 数字归一化，一行在一块里只算一次
        counter.update(seen)

    n = len(chunks)
    return [pat for pat, cnt in counter.items() if cnt / n >= threshold]

def strip_boilerplate(chunks: list[dict], patterns: list[str]) -> int:
    """按检测到的模式清掉每块里的噪声行，返回删掉的行数。"""
    del_cnt = 0
    for c in chunks:                          # 外层：每块都要留下来
        kept = []
        for line in c["text"].splitlines():   # 内层：块里的每一行
            # 删除时用和检测时同一套归一化，否则「第 63 页/共 260 页」永远匹配不上「第 # 页/共 # 页」
            if re.sub(r"\d+", "#", line.strip()) in patterns:
                del_cnt += 1
            else:
                kept.append(line)
        c["text"] = "\n".join(kept)           # 拼回去，写回原块
    return del_cnt
