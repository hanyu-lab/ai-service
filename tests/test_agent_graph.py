from test_agent import make_choice, make_tc
import sys
from types import SimpleNamespace
sys.path.insert(0, ".")

import pytest

from service import tags
from service import agent_graph


def test_write_requires_confirm(monkeypatch,tmp_path):

  monkeypatch.setattr(tags, "TAGS_FILE", tmp_path / "tags.json")

  def fake_chat(messages, tools=None, raw_message=False, return_usage=False):
    
    return (
        make_choice("tool_calls", tool_calls=[
            make_tc("c1", "update_tag", '{"index": 7, "tag": "config","action":"add"}')
        ]),
        SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
    )
  monkeypatch.setattr(agent_graph.llm_client,"chat",fake_chat)
  r = agent_graph.start("给第 7 块打个 config 标签", {"role": "admin", "dept": "tech"}, "w-test","w-test-key")
  assert r["status"]=="pending"
  assert r["diff"]["after"]==["config"]
  assert tags.get(7)==[]



