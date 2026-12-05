import json
import sys
import time
from service import agent_graph, tools
import pytest
from config.settings import settings


def test_tool_exception_is_caught(monkeypatch):
    def always_fail(user=None):
        raise RuntimeError("boom")
    schema={
                    "type": "object",
                    "properties": {},   
                    "required": []     
                }
            
        
    monkeypatch.setitem(tools.TOOLS,"always_fail",always_fail)
    monkeypatch.setitem(tools.SCHEMA_BY_NAME,"always_fail",schema)
    state={
      "messages": [
        {"role": "assistant", "content": "",
         "tool_calls": [
           {"id": "tc1", "type": "function",
            "function": {"name": "always_fail",
                         "arguments": "{}" }}
         ]}
      ],
      "tools_used": [],
      "user":{"dept": "tech"},
    }
    
    result=agent_graph.tool_node(state)
    content=result["messages"][0]["content"]
    assert "RuntimeError" in content
    assert "boom" in content

def test_tool_timeout(monkeypatch):
    def slow_tool(user=None):
        time.sleep(2)
        return "fake"
    schema={
                        "type": "object",
                        "properties": {},   
                        "required": []     
                    }
    monkeypatch.setitem(tools.TOOLS,"slow_tool",slow_tool)
    monkeypatch.setitem(tools.SCHEMA_BY_NAME,"slow_tool",schema)
    monkeypatch.setattr(settings,"tool_timeout",0.5)
    state={
          "messages": [
            {"role": "assistant", "content": "",
             "tool_calls": [
               {"id": "tc1", "type": "function",
                "function": {"name": "slow_tool",
                             "arguments": "{}" }}
             ]}
          ],
          "tools_used": [],
          "user":{"dept": "tech"},
        }
    time1=time.time()
    result=agent_graph.tool_node(state)
    time2=time.time()
    content=result["messages"][0]["content"]
    assert "超时" in content
    assert time2-time1<1

def test_not_exist_tool(monkeypatch):
    state={
              "messages": [
                {"role": "assistant", "content": "",
                 "tool_calls": [
                   {"id": "tc1", "type": "function",
                    "function": {"name": "delete_all",
                                 "arguments": "{}" }}
                 ]}
              ],
              "tools_used": [],
              "user":{"dept": "tech"},
            }
    result=agent_graph.tool_node(state)
    content=result["messages"][0]["content"]
    assert "UNKNOWN_TOOL" in content
    assert "delete_all" in content

def test_bad_json(monkeypatch):
    state={
                  "messages": [
                    {"role": "assistant", "content": "",
                     "tool_calls": [
                       {"id": "tc1", "type": "function",
                        "function": {"name": "search_kb",
                                     "arguments": "{bad" }}
                     ]}
                  ],
                  "tools_used": [],
                  "user":{"dept": "tech"},
                }
    result=agent_graph.tool_node(state)
    content=result["messages"][0]["content"]
    assert "不是合法 JSON" in content