import json
import re

from typing import TypedDict, Annotated
from langgraph.graph import StateGraph, START, END

import operator
from service import llm_client
from service.tools import TOOLS_SCHEMA, execute, ToolError
from config.settings import settings
from langgraph.types import interrupt
from service import tags
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command, interrupt     



MAX_STEPS = 5

class AgentState(TypedDict):
    messages: Annotated[list,  operator.add]  #Annotated[list, add_messages]
                                                    #   └┬──┘ └────┬────┘
                                                    #  真实类型   附加说明

    steps: int
    tools_used: list[str]
    user: dict




def llm_node(state: AgentState) -> dict:
    choice,usage=llm_client.chat(messages=state["messages"],tools=TOOLS_SCHEMA, raw_message=True, return_usage=True)
    if(choice.finish_reason != "tool_calls"):
      msg_out={"role":"assistant","content":choice.message.content}
    else:
       msg_out={
            "role": "assistant",
            "content": choice.message.content,
            "tool_calls": [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in choice.message.tool_calls
            ]
        }
    return{"messages": [msg_out], "steps": state["steps"] + 1}


# 先取出 最后一条（一条消息）
# 如果 "tool_calls" 不在它身上 → 什么都不用做（理论上不会到这里，条件边会拦住）
# 否则：
#     for tc in 最后一条["tool_calls"]:          # 逐个调用
#         name = tc["function"]["name"]
#         args = json.loads(tc["function"]["arguments"])
#         ... 执行、拼结果消息 ...
def tool_node(state: AgentState) -> dict:
    msgs = []            # 这一轮产生的 tool 消息
    names = []           # 这一轮用到的工具名

    last = state["messages"][-1]
    if "tool_calls" not in last:
        return {"messages": [], "tools_used": state["tools_used"]}

    for tc in last["tool_calls"]:
        name = tc["function"]["name"]
        args = json.loads(tc["function"]["arguments"])

        try:
            result = execute(name, args, state["user"])
        except ToolError as e:
            result = f"参数错误（{e.code}）：{e.message}"

        msgs.append({
            "role": "tool",
            "tool_call_id": tc["id"],
            "content": result,
        })

        if name not in state["tools_used"] and name not in names:
            names.append(name)

    return {"messages": msgs, "tools_used": state["tools_used"] + names}

def confirm_node(state: AgentState):
    last = state["messages"][-1]
    for tc in last["tool_calls"]:
      if tc["function"]["name"] == "update_tag":
        args = json.loads(tc["function"]["arguments"])
        index = args["index"]
        tag = args["tag"]
    
        diff = tags.update_tag(index, tag)
        print(diff)
        answer = interrupt(diff)  
        used = list(state["tools_used"])          # 拷一份，别改原列表
        if "update_tag" not in used:
            used.append("update_tag")  
        if answer :
            tags.set(index, diff["after"])
            return {"messages": [{"role": "tool", "tool_call_id": tc["id"], "content": "已更新"}],"tools_used": used}

        return {"messages": [{"role": "tool", "tool_call_id": tc["id"], "content": "用户拒绝，未修改"}],"tools_used": used}

    return {"messages": []}

# 简化：假设模型一次不会同时调写工具和只读工具。
# 如果发生了，只读那个调用会没有结果，下一轮 400。
# 要修得让 confirm_node 也处理只读工具。


def should_continue(state: AgentState) -> str:
    last = state["messages"][-1]
    if "tool_calls" in last and state["steps"]<MAX_STEPS:
        for tc in last["tool_calls"]:
              if tc["function"]["name"] == "update_tag":
                  return "confirm"
        return "tools"
    return END

g=StateGraph(AgentState)
g.add_node("llm", llm_node)
g.add_node("tools", tool_node)
g.add_node("confirm", confirm_node)
g.add_edge(START, "llm")
g.add_edge("confirm", "llm")
g.add_edge("tools", "llm")
g.add_conditional_edges("llm", should_continue, {"tools": "tools", "confirm": "confirm", END: END})

app = g.compile(checkpointer=MemorySaver())

SYSTEM = "你是项目文档助手。只依据工具返回的结果回答，不要使用训练数据里的知识补充。工具查不到相关内容时，直接回答「资料中没有相关内容」。凡是依据资料内容得出的结论，在句末标出所依据的块号，格式是方括号加井号加数字，例如 [#4]。一句都没用到资料时，不要标任何块号。"

if __name__ == "__main__":
    question = "给第 7 个文档块打个 config 标签"
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": question},
    ]
    cfg = {"configurable": {"thread_id": "t1"}}
    state = app.invoke({"messages": messages, "steps": 0, "tools_used": [], "user": {"dept": "tech"}}, cfg)
    print(state)
    print("=== 恢复：确认 ===")
    state = app.invoke(Command(resume=False), cfg)
    print(state)
    print("tags.get(7) =", tags.get(7))


