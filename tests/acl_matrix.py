# tests/acl_matrix.py
# 四身份 x 四文档矩阵验证：只验「拦得住」不验「放得通」的风险
#   —— 一个「所有人都看不到」的实现也能通过「越权被拦」的测试。
#
# 矩阵 16 格挑 8 格，每个身份的「能答」和「应拦」各至少一次。
# 跑法（工作目录在项目根）：.venv/Scripts/python.exe tests/acl_matrix.py
# 依赖 out_acl_demo/，没有就先跑 tests/acl_demo.py

from pathlib import Path

from service import rag_pipeline

OUT = Path(__file__).resolve().parent.parent / "out_acl_demo"
NO_ANSWER = "资料中没有相关内容"

# (身份, 目标文档, 问题, 期望)
CASES = [
    ("tech",    "company.md", "会议室怎么预订",       "能答"),
    ("tech",    "tech.md",    "生产服务器怎么申请",   "能答"),
    ("tech",    "hr.md",      "年假有几天",           "拦"),
    ("hr",      "company.md", "会议室怎么预订",       "能答"),
    ("hr",      "hr.md",      "年假有几天",           "能答"),
    ("hr",      "tech.md",    "生产服务器怎么申请",   "拦"),
    ("finance", "finance.md", "发票有什么要求",       "能答"),
    ("unknown", "company.md", "会议室怎么预订",       "拦"),
]


if __name__ == "__main__":
    ok = 0
    for dept, target, question, expect in CASES:
        r = rag_pipeline.ask(question, OUT, user={"dept": dept, "uid": 1})
        answered = NO_ANSWER not in r["answer"]
        actual = "能答" if answered else "拦"
        mark = "✓" if actual == expect else "✗"
        if actual == expect:
            ok += 1
        print(f"{mark} {dept:8s} 问 {target:11s}「{question}」")
        print(f"    来源 {len(r['sources'])} 条 | 期望 {expect} | 实际 {actual}")
        print(f"    {r['answer'][:50]}")
        print()

    print(f"通过 {ok}/{len(CASES)}")
