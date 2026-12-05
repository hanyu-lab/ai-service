import pytest
from service import tools
from service.tools import execute, ToolError


def test_bad_args_missing_required(monkeypatch):
    # 造记录器 → 换 TOOLS["search_kb"] → with pytest.raises → 断言 code
    called = []
    def fake_search(query=None, user=None):
        called.append(query)
        return "假结果"
    monkeypatch.setitem(tools.TOOLS,"search_kb",fake_search)
    with pytest.raises(ToolError) as e:
      execute("search_kb", {})
    assert e.value.code == "BAD_ARGS"
    assert called==[]



def test_bad_args_wrong_type(monkeypatch):
    called = []
    def fake_search(query=None, user=None):
        called.append(query)
        return "假结果"
    monkeypatch.setitem(tools.TOOLS,"search_kb",fake_search)
    with pytest.raises(ToolError) as e:
        execute("search_kb", {"query": 123})
    assert e.value.code == "BAD_ARGS"
    assert called==[]


def test_bad_args_extra_key(monkeypatch):
    called = []
    def fake_search(query=None, user=None):
        called.append(query)
        return "假结果"
    monkeypatch.setitem(tools.TOOLS,"search_kb",fake_search)
    with pytest.raises(ToolError) as e:
        execute("search_kb", {"query": "启动", "dept": "hr"})
    assert e.value.code == "BAD_ARGS"
    assert called==[]


def test_unknown_tool(monkeypatch):
    called = []
    def fake_search(query=None, user=None):
        called.append(query)
        return "假结果"
    monkeypatch.setitem(tools.TOOLS,"search_kb",fake_search)
    with pytest.raises(ToolError) as e:
        execute("delete_all", {})
    assert e.value.code == "UNKNOWN_TOOL"
    assert called==[]
