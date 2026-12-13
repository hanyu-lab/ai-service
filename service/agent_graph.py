"""ReAct 图版（写操作专用）。只读问答仍在 service/agent.py 的手写循环里，两条路并存。

四个标识，按生命周期从长到短。每个都标清「串什么 / 谁生成 / 存哪」：

conversation_id（就是 thread_id，同一个东西的两个叫法，别去代码里另找一个）
  · 串什么：整个会话的多轮
  · 谁生成：客户端（POST /agent/write 请求体里传，如 "c1"）
  · 存哪：checkpoint 存储（sqlite 的 thread_id 列 / Redis 的 key），跨多次请求、跨进程复用
  · ⚠️ 不是操作系统线程；也不是某一条记录的 id —— 一个 thread 下挂着多条 checkpoint

checkpoint_id
  · 串什么：一份状态快照（也就是一个断点）
  · 谁生成：LangGraph 每执行完一个节点写一条，
            形如 1f1eebe0-383b-6e18-8001-5288646c0762
  · 存哪：checkpoint 存储。同一个 thread 里有多个，get_state() 拿最新那条

trace_id
  · 串什么：一次请求的整条链路
  · 谁生成：服务端 uuid4().hex[:8]（如 da6e2d3d）
  · 存哪：日志。⚠️ 不进数据库 —— 库里存的是状态，不是执行记录
  · ⚠️ 跟 thread_id 最容易混：一个会话有多个 trace_id，
    一个 trace_id 只属于一个会话中的一次请求

idempotency_key
  · 串什么：一次写操作
  · 谁生成：客户端 UUID
  · 存哪：sqlite 的 idempotency 表主键。它不跟着 checkpointer 换后端
  · ⚠️ 客户端责任：同一个操作重试必须复用同一个 key，不同操作必须用新 key。
    用错了会命中上一次的结果，表现为「返回说改了 A，但实际请求的是 B」

一句话：conversation_id 管「哪段对话」、trace_id 管「哪次请求」、
checkpoint_id 管「哪个断点」、idempotency_key 管「哪次写」。

存档后端由 settings.checkpoint_backend 决定（sqlite / redis），
具体造哪个 saver 在 service/checkpoint_factory.py，业务代码不感知后端差异。
两种后端实现同一套 BaseCheckpointSaver 接口，start / resume 不需要改。
"""
import json
import re
import time
import uuid

from typing import TypedDict, Annotated
from langgraph.graph import StateGraph, START, END

import operator
from service import llm_client,ai_call_log
from service.tools import TOOLS_SCHEMA, execute, ToolError,OUT_DIR
from config.settings import settings
from service import tags,ttl
from service.permissions import can_use_tool,can_write_chunk
from langgraph.types import Command, interrupt     
from service.checkpoint_factory import get_checkpointer
from service import idempotency as idem
from concurrent.futures import ThreadPoolExecutor, TimeoutError



SYSTEM = "你是项目文档助手。只依据工具返回的结果回答，不要使用训练数据里的知识补充。工具查不到相关内容时，直接回答「资料中没有相关内容」。凡是依据资料内容得出的结论，在句末标出所依据的块号，格式是方括号加井号加数字，例如 [#4]。一句都没用到资料时，不要标任何块号。"
_EXECUTOR = ThreadPoolExecutor(max_workers=4)
MAX_STEPS = 5

class AgentState(TypedDict):
    messages: Annotated[list,  operator.add]  #Annotated[list, add_messages]
                                                    #   └┬──┘ └────┬────┘
                                                    #  真实类型   附加说明

    steps: int
    tools_used: list[str]
    user: dict
    idempotency_key: str
    pt: int
    ct: int


def llm_node(state: AgentState) -> dict:
    use_tools=[]
    for t in TOOLS_SCHEMA:
        if(can_use_tool(state["user"],t["function"]["name"])):
            use_tools.append(t)
    choice,usage=llm_client.chat(messages=state["messages"],tools=use_tools, raw_message=True, return_usage=True)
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
    return{"messages": [msg_out], "steps": state["steps"] + 1,
           "pt": state["pt"] + usage.prompt_tokens,
           "ct": state["ct"] + usage.completion_tokens}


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
        try:
            args = json.loads(tc["function"]["arguments"])
        except json.JSONDecodeError:
            msgs.append({"role": "tool",
                        "tool_call_id": tc["id"], "content" :"参数不是合法 JSON,请重新给出合法的参数"})
            continue                    # ← 跳过 submit 那段
        
        future = _EXECUTOR.submit(execute,name, args, state["user"])
        try:
            result =  future.result(timeout=settings.tool_timeout)
        except TimeoutError :
            result = "工具执行超时，未拿到结果"
        except ToolError as e:
            if(e.code=="BAD_ARGS"):
              result = f"参数错误（{e.code}）：{e.message}" 
            else:
              result=f"({e.code}){e.message}"
        except Exception as e:
            result = f"工具执行异常：{type(e).__name__}：{e}"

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

        if(can_use_tool(state["user"], "update_tag")):
            meta = json.loads((OUT_DIR / "kb_meta.json").read_text(encoding="utf-8"))  
            chunk=None  
            for b in meta:
                if(b["index"] == index):
                    chunk=b
            if(chunk==None):
                return {"messages": [{"role": "tool", "tool_call_id": tc["id"], "content": "无权修改该块，本次操作未执行，请勿重试。"}],"tools_used": state["tools_used"]}

            if(can_write_chunk(state["user"], chunk)):


                diff = tags.update_tag(index, tag)
                
                answer = interrupt(diff)  
                used = list(state["tools_used"])          # 拷一份，别改原列表
                if "update_tag" not in used:
                    used.append("update_tag")  
                if answer :
                    key=state["idempotency_key"]
                    lastresult= idem.get(key)
                    if lastresult:
                        return {"messages": [{"role": "tool", "tool_call_id": tc["id"], "content": lastresult}],"tools_used": used}
                    else:
                        tags.set(index, diff["after"])
                        content=diff["summary"]
                        idem.put(key, content)
                        return {"messages": [{"role": "tool", "tool_call_id": tc["id"], "content": content}],"tools_used": used}

                return {"messages": [{"role": "tool", "tool_call_id": tc["id"], "content": "用户拒绝，未修改"}],"tools_used": used}
            else:
                return {"messages": [{"role": "tool", "tool_call_id": tc["id"], "content": "无权修改该块，本次操作未执行，请勿重试。"}],"tools_used": state["tools_used"]}

        else:
            return {"messages": [{"role": "tool", "tool_call_id": tc["id"], "content": "无权修改该块，本次操作未执行，请勿重试。"}],"tools_used": state["tools_used"]}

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

            
def build_graph():
    g = StateGraph(AgentState)
    g.add_node("llm", llm_node)
    g.add_node("tools", tool_node)
    g.add_node("confirm", confirm_node)
    g.add_edge(START, "llm")
    g.add_edge("tools", "llm")
    g.add_edge("confirm", "llm")
    g.add_conditional_edges("llm", should_continue, {"tools": "tools", "confirm": "confirm", END: END})
    return g             

# 模块级单例，不能每次请求新建：start 存进实例 A、resume 在实例 B 里找不到快照，
# 会从 START 重跑一遍、interrupt 又停一次，且不报任何异常。
# 具体后端由 get_checkpointer() 按 settings.checkpoint_backend 选择：
# sqlite 手工建连接（from_conn_string 是 context manager，出来就关，没法当单例）；
# redis 手工建 client 并调 setup() 建索引。两者都实现 BaseCheckpointSaver 接口。
# 注意：_APP 在模块导入时编译，切后端要重启进程，改环境变量对已运行进程无效。
# checkpoint 保留期：Redis 走 RedisSaver(ttl=...) 由 Redis 自己过期；sqlite 的表里
# 没有时间列，靠 service/ttl.py 的 thread_activity 记活跃时间，cleanup() 按 thread 整条删。
# 别在这里随手加删除逻辑——删中间一条会让 parent_checkpoint_id 的链条断掉。

_CHECKPOINTER = get_checkpointer()

_APP = build_graph().compile(checkpointer=_CHECKPOINTER)

def start(question, user, thread_id,idempotency_key):
    ttl.touch(thread_id)
    cfg = {"configurable": {"thread_id": thread_id}}
    t0 = time.perf_counter()
    trace_id = uuid.uuid4().hex[:8]
    messages = [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": question},
        ]
    state = _APP.invoke({"messages": messages, "steps": 0, "tools_used": [], "user":  user,"idempotency_key":idempotency_key, "pt": 0, "ct": 0}, cfg)
    answer = state["messages"][-1]["content"]

    # 两个出口都要记账，所以放在 if 之前一次搞定，不重复写
    ai_call_log.log(
        trace_id, question, user, state["tools_used"], state["steps"],
        state["pt"], state["ct"], round((time.perf_counter() - t0) * 1000),
    )

    if "__interrupt__"  not in state:
        return{"status": "no-confirm", "thread_id": thread_id, "answer": answer, "trace_id": trace_id}
    diff=state["__interrupt__"][0].value
    return{"status": "pending", "thread_id": thread_id, "diff": diff, "trace_id": trace_id}


def resume(thread_id, confirm):
    ttl.touch(thread_id)
    cfg = {"configurable": {"thread_id": thread_id}}
    snapshot = _APP.get_state(cfg)
    if not snapshot.values :
        return {"status": "error", "thread_id": thread_id, "message": "没有可恢复的会话或已完成"}
    
    state = _APP.invoke(Command(resume=confirm), cfg)
    answer = state["messages"][-1]["content"]
    status = "done" if confirm else "rejected"
    return{"status": status, "thread_id": thread_id, "answer": answer}






