"""验证 analyze 链路的两道防线.

第 1 道: Literal 拦住非法 severity, 不让它进入业务逻辑.
第 2 道: 模型连续返回不合规内容时, analyze 会重试而不是直接崩.

跑法 (项目根目录):  .venv\\Scripts\\python.exe tests\\test_guard.py
全部打印 OK 即为通过; 任何一条失败会抛 AssertionError.
"""
import json
import sys
from pathlib import Path

# 从 tests/ 里跑时, 把项目根加入模块搜索路径, 否则 import service 会失败
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import ValidationError

from service import analyzer, llm_client
from service.schemas import AnalysisResult


def test_literal_rejects_bad_severity():
    """severity 只允许 高/中/低, 传 '严重' 必须被拦."""
    bad = {
        "issues": [
            {
                "line": "方法入口",
                "problem": "缓存读没有异常兜底",
                "severity": "严重",
                "suggestion": "try-catch 包住 get",
            }
        ]
    }

    try:
        AnalysisResult.model_validate(bad)
    except ValidationError as e:
        msg = str(e)
        assert "severity" in msg, f"报错里没定位到 severity: {msg}"
        assert "高" in msg, f"报错里没列出合法取值: {msg}"
        print("OK 1: Literal 拦住了非法 severity, 报错定位到 issues.0.severity")
        return

    raise AssertionError("没拦住: severity='严重' 居然通过了校验")


def test_retry_on_empty_content():
    """用假函数替换模型调用, 每次都返回空串, 期望重试 MAX_RETRY 次后抛 AnalysisError."""
    calls = []

    def fake_chat(messages, **kwargs):
        calls.append(1)
        return ""

    original = llm_client.chat
    llm_client.chat = fake_chat
    try:
        try:
            analyzer.analyze("public void f() { int a = 1; }")
        except analyzer.AnalysisError:
            expected = analyzer.MAX_RETRY + 1
            assert len(calls) == expected, (
                f"期望调用 {expected} 次 (1 次正常 + {analyzer.MAX_RETRY} 次重试), "
                f"实际 {len(calls)} 次"
            )
            print(f"OK 2: 空内容重试 {len(calls)} 次后抛 AnalysisError, 没有裸崩溃")
            return
        else:
            raise AssertionError("三次都没拿到 JSON, 却没有抛 AnalysisError")
    finally:
        # 恢复真实函数, 避免影响同进程后续调用
        llm_client.chat = original

def test_retry_on_bad_json():
    """用假函数替换模型调用, 坏 JSON"""
    calls = []

    def fake_chat(messages, **kwargs):
        calls.append(1)
        return "not json"

    original = llm_client.chat
    llm_client.chat = fake_chat
    try:
        try:
            analyzer.analyze("public void f() { int a = 1; }")
        except analyzer.AnalysisError:
            expected = analyzer.MAX_RETRY + 1
            assert len(calls) == expected, (
                f"期望调用 {expected} 次 (1 次正常 + {analyzer.MAX_RETRY} 次重试), "
                f"实际 {len(calls)} 次"
            )
            print(f"OK 3: 坏 JSON 重试 {len(calls)} 次后抛 AnalysisError")
            return
        else:
            raise AssertionError("三次都没拿到 JSON, 却没有抛 AnalysisError")
    finally:
        # 恢复真实函数, 避免影响同进程后续调用
        llm_client.chat = original

def test_retry_on_bad_schema():
    """用假函数返回合法 JSON 但 severity 非法, 期望重试 MAX_RETRY 次后抛 AnalysisError."""
    calls = []

    def fake_chat(messages, **kwargs):
        calls.append(1)
        return json.dumps({
        "issues": [
            {
                "line": "方法入口",
                "problem": "缓存读没有异常兜底",
                "severity": "严重",
                "suggestion": "try-catch 包住 get",
            }
        ]})

    original = llm_client.chat
    llm_client.chat = fake_chat
    try:
        try:
            analyzer.analyze("public void f() { int a = 1; }")
        except analyzer.AnalysisError:
            expected = analyzer.MAX_RETRY + 1
            assert len(calls) == expected, (
                f"期望调用 {expected} 次 (1 次正常 + {analyzer.MAX_RETRY} 次重试), "
                f"实际 {len(calls)} 次"
            )
            print(f"OK 4: 字段不合规重试 {len(calls)} 次后抛 AnalysisError ")
            return
        else:
            raise AssertionError("三次都没拿到 JSON, 却没有抛 AnalysisError")
    finally:
        # 恢复真实函数, 避免影响同进程后续调用
        llm_client.chat = original

if __name__ == "__main__":
    test_literal_rejects_bad_severity()
    test_retry_on_empty_content()
    test_retry_on_bad_json()
    test_retry_on_bad_schema()
    print("全部通过")
