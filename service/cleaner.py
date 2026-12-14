# service/cleaner.py
# 文档清洗：识别并移除在多数文档块中重复出现的模板行（如页眉、页脚、水印）。
# 统计前将数字归一化为 #，以覆盖带动态页码的模板行（如「第 # 页/共 # 页」）。
# 清洗的主要收益在于减少无效上下文 Token 消耗、避免证据摘要被模板行占据。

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
