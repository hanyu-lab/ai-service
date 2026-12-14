# ── RAG 检索链路对照实验：用于验证纯正文切片与标题召回对排序的影响 ──
# 对应 LangChain 组件映射关系：
#   PromptTemplate -> ask() 中的 system 约束与 context 拼接
#   Retriever      -> retrieve(question, k)
#   Chain          -> ask(question, k)
#   Memory         -> service/chat_session.py 中的会话上下文管理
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

