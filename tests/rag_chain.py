# ── 检索实测与诊断（README 5177 字符 / 13 块）──
# 【11-16 · k=3 实测】
#   问1「怎么把服务跑起来」   0.5658（开头）/ 0.5377 实验脚本 / 0.5225 目录结构
#   问2「这个服务怎么开起来」 0.5652 二、配置 key / 0.556 目录结构 / 0.554（开头）
#       下标 [3, 1, 0]，与 W10 knowledge_base.py 逐位一致
#
# 【11-17 · k=13 全量排名】问「怎么把服务跑起来」
#    1 0.5662（开头）      2 0.5369 实验脚本      3 0.5217 目录结构
#    4 0.5096 二、配置 key  5 0.5012 POST /chat    6 0.4867 五、日志
#    7 0.4863 接口清单      8 0.4828 POST /analyze 9 0.4671 四、测试
#   10 0.4605 已知限制     11 0.4573 三、启动     12 0.4453 回归测试
#   13 0.4180 一、依赖安装
#   ⇒ 含 uvicorn 的「三、启动」第 11 名，差 top3 八个位次、低 0.11 分：不是 k 太小，是排序错
#
# 【病因】11-16 是推测，11-17 由排名坐实：
#   ① 长块稀释——命令/代码多的块，向量被摊平，与任何具体问题的距离都拉近
#   ② 概览块吸走泛化问题——「（开头）」讲项目是什么，和「怎么跑起来」落在同一层语义
#   另澄清：0.6381 出自 semantic_search 的「问题 vs 10 个纯标题」实验，语料不同，不可直接比
#
# 【状态】11-17 ask() 跑通后，问1 实际答「资料中没有相关内容」——防编造生效、召回失败，
#        11-16 记的触发条件已达成。此处不调优，三条路留到 W12 之后：
#   切更小块（启动拆本地/Docker）→ 治长块稀释；代价：块数变多、上下文易断
#   标题与正文两路召回 → 治标题语义被冲淡；代价：两次检索 + 分数合并
#   BM25 混合 + rerank → 治「uvicorn」这类专有词被忽略；代价：新依赖、复杂度上一档

# ── LangChain 四组件对照：换成框架时，哪一步被哪个组件替掉 ──
# PromptTemplate → ask() 里的 system 字符串 + context 拼接那几行（手写字符串模板，没抽成独立对象）
# Retriever      → retrieve(question, k)
# Chain          → ask(question, k) 本身：把「检索 → 拼提示词 → 调模型」串成一次调用
# Memory         → 不在此文件：service/chat_session.py 按 session_id 回存 messages
#
# 为什么叫「组件」不叫「函数」：
#   函数按代码切，组件按职责切。判据是能不能单独换掉它、别人不用改：
#   换 retriever（向量→BM25）ask() 不动；换 memory（内存→Redis）prompt 和 retriever 都不动。
#   我自己写的 retrieve() 不是框架自带，照样是 Retriever 组件——所以「自带」不是判据。



from pathlib import Path
from service.llm_client import chat
from service import kb_store

OUT_DIR = Path(__file__).parent / "out_dir"     # 和 probe 指向同一个库

def retrieve(question: str, k: int = 3) -> list[dict]:
    return kb_store.search(question, k, OUT_DIR)
#切块、拼文本、embed、建索引、归一化、search —— 六步全在 kb_store 里了，这里只剩一次调用。

def ask(question: str, k: int = 3) -> dict:
    hits = retrieve(question, k) # 1 复用，不重写
    context = "\n\n".join(h["text"] for h in hits)#；列表变成字符串
                 # 2 三块 → 一段文本，每块前加【标题】
    #join 是字符串的方法：拿调用它的那个字符串当连接符，把括号里的每一项粘起来。三块之间就多了空行，块边界清楚。
    messages = [{"role":"system","content":"你是项目文档助手。只依据用户提供的资料回答，不要使用资料以外的知识。如果资料里没有能回答问题的内容，直接回答「资料中没有相关内容」，不要推测，不要补充。"}, {"role":"user","content":"资料：\n" + context + "\n\n问题:" + question}]                         # 3 两条：system 约束 + user 资料与问题

    answer = chat(messages)                   # 4 出答案

    return {"answer": answer, "sources": [h["text"].split("\n")[0]for h in hits]}    # 5 结构化返回

if __name__ == "__main__":
    for n, h in enumerate(retrieve("怎么把服务跑起来", k=13), 1):
      print(n, round(h["score"], 4), h["text"].split("\n")[0])

