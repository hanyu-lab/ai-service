from pathlib import Path
from datetime import datetime
import re
from service import kb_store
from service import llm_client      # 第二步写循环时才用，可以先写上
import json

OUT_DIR = Path(__file__).resolve().parent.parent / "out_readme"
SYSTEM = """
你有两个工具：
- search_kb(query)：查项目知识库
- now()：查当前时间
需要工具时，只输出下面两行，不要有其他文字：
Action: 工具名
Action Input: 参数
不需要工具时直接回答，不要出现 Action
你会看到 Observation: 开头的内容 —— 那是工具返回的结果，不是用户在跟你说话
"""

MAX_STEPS = 5

def run(question: str) -> str:

  messages=[{"role":"system","content":SYSTEM},{"role":"user","content":question}]
  for step in range(1, MAX_STEPS + 1):
        reply = llm_client.chat(messages)
        print(f"第 {step} 轮 · 观察" +reply)
        m = re.search(r"Action:\s*(\w+)", reply)#从回复里抓出 now
        if m is None:
            print("没有 Action")
            print(json.dumps(messages, ensure_ascii=False, indent=2))
            return reply
        else:
            print("解析到工具名："+ m.group(1))    
            match= re.search(r"Action Input:\s*(.*)", reply)#从回复里抓出 now
            parms= match.group(1).strip() if match else ""#取括号里抓到的部分 → "now"
            fun= TOOLS.get(m.group(1))#从表里取到 now 函数本身
            result= fun(parms) if fun else "没有这个工具：" + m.group(1)#真的执行 → 拿到 2026-11-25 14:48:03
            print("  选择：", m.group(1), parms)
            print("  结果：", result[:60])
            messages.append({"role": "assistant", "content": reply})
            messages.append({"role": "user", "content": "Observation: " + result})#把这一轮的过程记进聊天记录
  return("已达最大步数（5），未得到最终答案")





def now(_: str = "") -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def search_kb(query: str) -> str:
    hits = kb_store.search(query, 3, OUT_DIR, {"dept": "tech"})
    if not hits:
        return("知识库没有检索到相关内容")
    text="\n\n".join(f"[#{h['index']}] {h['text']}" for h in hits)
    if(len(text)>300):
        return (text[:300]+"已截断...")
    return text
TOOLS = {"search_kb": search_kb, "now": now}

if __name__ == "__main__":
    # print("now →", now())
    # print("kb  →", search_kb("怎么把服务跑起来"))
    # print("run →",run("现在几点"))
    print("=== 2 知识库 ===")
    print("run →", run("怎么把服务跑起来"))
    # print("\n=== 3 无关问题 ===")
    # print("run →", run("明天天气怎么样"))
    # print("\n=== 4 多步 ===")
    # print("run →", run("把当前时间追加到知识库检索结果后面"))
