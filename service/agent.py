import json
import re
import uuid,time
from service import llm_client
from service.tools import TOOLS_SCHEMA, TOOLS, execute, ToolError
from config.settings import settings
from utils.logger import logger

# 只剩行为约束。昨天文本版里那三段「工具清单 / Action 格式 / Observation 是谁说的」
# 今天全删了——工具由 tools 参数声明、格式由 API 层管、工具结果有专门的 role。
# 留下来的这句昨天漏了，代价是模型检索不到就用训练知识编了个 uvicorn main:app。
# 最后那句引用要求是今天加的：没有它，模型答完「资料中没有」还会接着编一大段。
SYSTEM = "你是项目文档助手。只依据工具返回的结果回答，不要使用训练数据里的知识补充。工具查不到相关内容时，直接回答「资料中没有相关内容」。凡是依据资料内容得出的结论，在句末标出所依据的块号，格式是方括号加井号加数字，例如 [#4]。一句都没用到资料时，不要标任何块号。"

# 四层预算，挡「模型一直要工具」和「工具一直失败」
MAX_STEPS = 5          # 最多几轮对话
MAX_TOOL_CALLS = settings.agent_max_tool_calls    # 单次提问内累计的工具调用个数（数个数不数轮数，一轮可能返回多个）
MAX_REGEN = settings.agent_max_regen        # 参数错误时让模型重新生成参数的次数
MAX_RETRIES =settings.agent_max_retries  # 工具执行抛异常时的重试次数


def _run_with_retry(name, args,user):
    """执行工具，非参数类失败自动重试 MAX_RETRIES 次。

    参数错误（ToolError）不重试——重试一百次参数还是错的，直接往上抛，
    由 run() 决定让模型改参数。
    这个函数只回答一个问题：这个工具能不能跑成功。它不知道 regen 是什么、
    也不碰 messages，所以才能跟循环控制分开。
    """
    for attempt in range(MAX_RETRIES + 1):
        try:
            return execute(name, args,user)
        except ToolError:
            raise                      # 参数错，往上抛给 run() 处理
        except Exception:
            if attempt == MAX_RETRIES:
                raise                  # 重试用完还是失败，往上抛


def run(question: str, user: dict) -> dict:
    # 放在函数里：每次调用要一份新的历史。复用模块级的那份，第二次跑会带着上一次的对话
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": question},
    ]
    t0 = time.perf_counter()
    trace_id = uuid.uuid4().hex[:8]
    total_tokens = 0
    calls = 0          # 累计工具调用个数
    regen = 0          # 参数错误次数
    tools_used = []    # 这轮用过哪些工具；收尾判引用时只看有没有 search_kb

    for step in range(1, MAX_STEPS + 1):
        # tools= 把工具声明发给模型；raw_message=True 要回整个 Choice，
        # 因为 finish_reason（判断要不要调工具）和 tool_calls（拿参数）都在 content 外面
        choice ,usage= llm_client.chat(messages, tools=TOOLS_SCHEMA, raw_message=True,return_usage=True)
        total_tokens += usage.total_tokens
       

        # ── 正常出口：模型不再要工具，这一轮的 content 就是最终答案 ──
        if choice.finish_reason != "tool_calls":
            answer = choice.message.content
            # 代码强制：prompt 让模型标 [#块号]，它不一定老实。只要这轮用过
            # search_kb、答案里又一个 [#N] 都抽不到，就判定这句没有资料依据，
            # 直接覆盖掉——prompt 是软约束，这里才是兜底，两者不是二选一。
            # ⚠️ 只在用过 search_kb 时才检查：问「现在几点」本来就不该有引用，
            #    无脑套用会把正确答案也覆盖掉。
            if "search_kb" in tools_used and not re.search(r"\[[#＃]\d+\]", answer):
                logger.info(
                  f"agent | trace={trace_id} | q={question[:30]} | tools={tools_used} | "
                  f"tok={total_tokens} | {round((time.perf_counter() - t0) * 1000)}ms | {"no-cite"}")
                return {"answer": "资料中没有相关内容", "tools_used": tools_used, "steps": step, "trace_id": trace_id}

            logger.info(
                        f"agent | trace={trace_id} | q={question[:30]} | tools={tools_used} | "
                        f"tok={total_tokens} | {round((time.perf_counter() - t0) * 1000)}ms | {"ok"}")
            return {"answer": answer, "tools_used": tools_used, "steps": step, "trace_id": trace_id}
            #trace_id一次请求一个，全程不变。

        # ── 第 1 件事：把「模型请求了什么」记进历史 ──
        # 必须带 tool_calls —— 下面那条 role:"tool" 要靠同一个 id 才认得上，
        # 少了这层凭据，下一次请求 API 直接 400。
        # 手写三个字段而不用 model_dump()：后者会带上 index / audio / annotations
        # 这类 API 不接受的字段。arguments 保持原样（字符串），它是发给 API 的，
        # 不是给你执行的。
        messages.append({
            "role": "assistant",
            "content": choice.message.content,
            "tool_calls": [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in choice.message.tool_calls
            ]
        })

        # ── 第 2 件事：逐个执行，把结果记进历史 ──
        # 一次响应可能返回多个 tool_calls（并行调用），所以是 for 不是 if
        for tc in choice.message.tool_calls:
            calls += 1
            if calls > MAX_TOOL_CALLS:
                logger.info(
                        f"agent | trace={trace_id} | q={question[:30]} | tools={tools_used} | "
                        f"tok={total_tokens} | {round((time.perf_counter() - t0) * 1000)}ms | {"max-steps"}")
                return {"answer": f"已达工具调用上限（{MAX_TOOL_CALLS} 次），本次未完成", "tools_used": tools_used, "steps": step, "trace_id": trace_id}


            name = tc.function.name
            
            if name not in tools_used:
                tools_used.append(name)
            # arguments 是 JSON 字符串（形如 "{}"），要 loads 成 dict 才能用
            args = json.loads(tc.function.arguments)

            # 两类失败分开处理：
            #   ToolError（参数错，工具一次没跑）→ 回填具体原因，让模型改参数
            #   其他异常（工具跑了但失败，已重试）→ 回填失败信息，循环不崩
            try:
                result = _run_with_retry(name, args,user)
            except ToolError as e:
                regen += 1
                if regen > MAX_REGEN:
                    logger.info(
                               f"agent | trace={trace_id} | q={question[:30]} | tools={tools_used} | "
                               f"tok={total_tokens} | {round((time.perf_counter() - t0) * 1000)}ms | {"bad-args"}")
                    return {"answer": f"参数连续非法超过 {MAX_REGEN} 次，终止：{e.message}", "tools_used": tools_used, "steps": step, "trace_id": trace_id}
                # 回填的必须是具体原因（缺哪个参数、哪个类型不对），
                # 只把原始参数丢回去模型改不了
                result = f"参数错误（{e.code}）：{e.message}，请修正后重新调用"
            except Exception as e:
                result = f"工具执行失败（已重试 {MAX_RETRIES} 次）：{e}"

            # 昨天的写法是 {"role":"user","content":"Observation: "+result}，借 user 的位置；
            # 今天有专门的 tool 角色，靠 tool_call_id 认领，也不用再加前缀
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})

    # ── 兜底出口：for 跑满还没拿到答案 ──
    # 说明模型一直在要工具、或者工具一直失败。跟 for step 平级，不在循环里
    logger.info(
    f"agent | trace={trace_id} | q={question[:30]} | tools={tools_used} | "
    f"tok={total_tokens} | {round((time.perf_counter() - t0) * 1000)}ms | {"max-steps"}"
)
    return {"answer": "已达最大步数（5），未得到最终答案", "tools_used": tools_used, "steps": step, "trace_id": trace_id}

