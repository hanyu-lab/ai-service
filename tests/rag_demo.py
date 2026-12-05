# tests/rag_demo.py
# 手工看 ask() 的完整输出：答案 + 来源列表，★ 标出「真正被引用」的块。
#
# 为什么不在 service 里：service 层不 print，展示归调用方管。这个函数原来是
# service/rag_pipeline.py 里的 print_result，11-24 清理时发现 0 个调用点、
# 而且违反上面那条原则，搬到这里。
#
# 跑法（项目根目录、venv 已激活）：
#   .venv\Scripts\python.exe tests\rag_demo.py
# 换成自己的库和问题，改下面三行就够。
#
# ⚠️ 会真调一次 chat（花钱）。只想看检索结果、不想调模型的话，用 tests/rag_chain.py 的 retrieve()。
# ⚠️ OUT_DIR 指向的库里必须有 acl 字段（11-22 之后建的库才有，更早的读出来会 KeyError）。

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
