# tests/rag_demo.py
# 手动验证 ask() 的完整输出：回答正文 + 来源列表（★ 标出被回答引用的文档块）。
#
# 运行方式（项目根目录、虚拟环境已激活）：
#   .venv\Scripts\python.exe tests\rag_demo.py
#
# 注意：本脚本会发起真实模型调用；目标索引需包含 acl 元数据字段。

from pathlib import Path

from service import rag_pipeline

BASE = Path(__file__).resolve().parent.parent
OUT_DIR = BASE / "out_readme"
Q = "怎么把服务跑起来"
USER = {"dept": "tech"}          # acl 按这个部门筛；换 "hr" / "finance" 能看出差异


def print_result(result: dict) -> None:
    """把 ask() 的返回值打成人能读的形式。只负责显示，不改数据。"""
    print("答案：")
    print(result["answer"])
    if not result["sources"]:
        print("\n来源：（无）—— 一条都没检索到 / 全被权限筛掉 / 被 min_z 门禁拦掉")
        return
    print("\n来源：")

    if not any(s["used"] for s in result["sources"]):
        print("  （本轮无引用：下列块被检索到，但答案一个都没用）")

    for i, s in enumerate(result["sources"], start=1):
        page = f"PDF 第 {s['page']} 页" if s["page"] is not None else "无页码"
        one_line = " ".join(s["snippet"].split())
        mark = "★" if s["used"] else "  "
        print(f"  {mark} {i}. {s['source']} · {page} · #{s['index']} · 相似度 {s['score']}")
        print(f"     {one_line}")


if __name__ == "__main__":
    print_result(rag_pipeline.ask(Q, OUT_DIR, USER))
