import sqlite3
import sys

sys.path.insert(0, ".")

import pytest

from service import idempotency, tags,agent_graph


@pytest.fixture
def fake_env(monkeypatch, tmp_path):
    calls = []
    
    conn = sqlite3.connect(tmp_path / "t.db", check_same_thread=False)
    conn.execute(
    """CREATE TABLE IF NOT EXISTS idempotency (
    key     TEXT PRIMARY KEY,
    result  TEXT NOT NULL,
    created TEXT NOT NULL
)"""
)
    conn.commit()
    monkeypatch.setattr(idempotency, "conn", conn)
    monkeypatch.setattr(tags, "set", lambda i, t: calls.append(i))
    monkeypatch.setattr(agent_graph, "interrupt", lambda diff: True)
    return calls


def test_same_key_does_not_write_twice(monkeypatch,fake_env,tmp_path):
   # 同一个 key 走两次 confirm_node，tags.set 只被调一次
   monkeypatch.setattr(tags, "TAGS_FILE", tmp_path / "tags.json")
   state={
  "messages": [
    {"role": "assistant", "content": "",
     "tool_calls": [
       {"id": "tc1", "type": "function",
        "function": {"name": "update_tag",
                     "arguments": '{"index": 7, "tag": "config", "action": "add"}'}}
     ]}
  ],
  "tools_used": [],
  "user": {"role": "admin", "dept": "tech"},
  "idempotency_key": "k-test",
}

   agent_graph.confirm_node(state)     # 第一次
   assert len(fake_env) == 1

   agent_graph.confirm_node(state)     # 第二次，同一个 state
   assert len(fake_env) == 1  # 没变


def test_different_key_writes_again(monkeypatch,fake_env,tmp_path):
    #换一个 key，第二次会真的执行
     monkeypatch.setattr(tags, "TAGS_FILE", tmp_path / "tags.json")
     state1={
       "messages": [
         {"role": "assistant", "content": "",
          "tool_calls": [
            {"id": "tc1", "type": "function",
             "function": {"name": "update_tag",
                          "arguments": '{"index": 7, "tag": "config", "action": "add"}'}}
          ]}
       ],
       "tools_used": [],
       "user": {"role": "admin", "dept": "tech"},
       "idempotency_key": "k-test",
     }
     state2={
    "messages": [
      {"role": "assistant", "content": "",
       "tool_calls": [
         {"id": "tc1", "type": "function",
          "function": {"name": "update_tag",
                       "arguments": '{"index": 7, "tag": "config", "action": "add"}'}}
       ]}
    ],
    "tools_used": [],
    "user": {"role": "admin", "dept": "tech"},
    "idempotency_key": "k-other",
  }
  
     agent_graph.confirm_node(state1)     # 第一次
     assert len(fake_env) == 1
  
     agent_graph.confirm_node(state2)     # 第二次，换一个 state
     assert len(fake_env) == 2           #  ← 关键，换 key 就真的又写了一次
  
