from types import SimpleNamespace

from service import agent, tools


def make_choice(finish_reason, content="", tool_calls=None):
    """造一个假的 Choice：代码只碰 finish_reason 和 message 这两个属性。"""
    return SimpleNamespace(
        finish_reason=finish_reason,
        message=SimpleNamespace(content=content, tool_calls=tool_calls or []),
    )


def make_tc(call_id, name, arguments):
    """造一个假的 tool_call：代码只碰 id 和 function.name / function.arguments。"""
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def test_bad_args_tool_not_called(monkeypatch):
# ① 把 TOOLS["search_kb"] 换成一个记账的假函数（记它被调了几次）
    called = []                    # 用列表，不用 num = 0

    def fake_search(query=None, user=None):
        called.append(query)       # 被调一次就记一笔
        return "假结果"
    #monkeypatch.setattr(要改的模块对象, "名字", 换成什么)
    monkeypatch.setitem(tools.TOOLS, "search_kb", fake_search)   # 换字典里的值
# ② 造假 chat：第一次返回带坏参数的 tool_calls，第二次返回 stop
    responses = [
    # 坏参数怎么造：make_tc("c1", "search_kb", "{}") —— arguments 是 "{}"，缺 query，execute 会抛 BAD_ARGS。
    make_choice("tool_calls", tool_calls=[make_tc("c1", "search_kb", "{}")]),   # 缺 query
    make_choice("stop", content="这是最终答案 [#2]"),

]

    def fake_chat(messages, tools=None, raw_message=False, return_usage=False):
        return responses.pop(0), SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)
    monkeypatch.setattr(agent.llm_client, "chat", fake_chat)     # 换模块里的函数
   
    r = agent.run("测试问题", {"dept": "tech", "role": "editor"}, use_cache=False)

    assert called == []                    # 坏参数下工具本体一次没跑
    assert r["answer"] == "这是最终答案 [#2]"  # 错误被回填后，模型重新生成，第二轮正常收尾



def test_reach_max_steps(monkeypatch):
    def fake_chat(messages, tools=None, raw_message=False, return_usage=False):
        return (
            make_choice("tool_calls", tool_calls=[make_tc("c1", "now", "{}")]),
            SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )

    monkeypatch.setattr(agent.llm_client, "chat", fake_chat)

    r = agent.run("测试问题", {"dept": "tech", "role": "editor"}, use_cache=False)

    assert r["steps"] == agent.MAX_STEPS
    assert "最大步数" in r["answer"]

def test_search_kb_respects_dept(monkeypatch):
    seen=[]
    def fake_search_kb(query, k, out_dir, user):
        seen.append(user["dept"])
        if(user["dept"]=="finance"):
            return[]
        return[{"text": "启动命令是 uvicorn", "index": 0,
                 "source": "README.md", "page": None}]
    monkeypatch.setattr(tools.kb_store, "search", fake_search_kb)
    assert tools.search_kb("怎么启动", {"dept": "finance"}) == "知识库没有检索到相关内容"
    assert "uvicorn" in tools.search_kb("怎么启动", {"dept": "tech"})
    assert seen == ["finance", "tech"]
        
