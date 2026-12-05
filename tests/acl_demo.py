# tests/acl_demo.py
# 块级 acl 过滤的验证库：四个来源、20 块、主题故意交叉。
#
# 为什么不用 README + 操作手册：那两个来源没有「同一主题、不同部门」的对照，
# 测出来只能证明「hr 看不到整本手册」，换成一个不存在的部门结果一样 ——
# 证明不了 acl 真的在逐块筛选。
#
# 这里的设计：问「服务器怎么申请」，tech 和 finance 各有一段相关内容、hr 没有；
# 问「年假怎么请」，只有 hr 有。过滤生效时，不同身份看到的块应该明显不同。
#
# 跑法（工作目录在项目根）：.venv/Scripts/python.exe tests/acl_demo.py
# 产物：out_acl_demo/（删了重跑即可再建）

from pathlib import Path

from service import kb_store

BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "out_acl_demo"

# (来源文件名, 可见部门, 块列表)
DOCS = [
    ("company.md", ["tech", "hr", "finance"], [
        "公司组织架构\n技术部、人力资源部、财务部三个一级部门，另有法务与行政直属总经理办公室。",
        "考勤制度\n上班时间 9:30，弹性到 10:30，每日工时满 8 小时即可。迟到不扣款，月度累计超过 3 次计入绩效。",
        "会议室预订\n通过飞书日历预订，单次最长 2 小时。超过 2 小时需提前一天向行政报备。",
        "企业邮箱与 VPN\n入职当天由 IT 开通企业邮箱；VPN 需在自助门户提交申请，部门主管审批后 1 个工作日生效。",
        "工牌与门禁\n工牌遗失需当日挂失并缴纳 50 元补办费。门禁权限随离职自动回收。",
    ]),
    ("tech.md", ["tech"], [
        "生产服务器申请\n在工单系统（10.0.1.5）提交「资源申请」工单，注明用途、规格、使用期限。由运维组审批，2 个工作日内分配。",
        "数据库权限\n默认只授予只读账号。写权限需 DBA 审批并说明用途，审批通过后有效期 30 天，到期自动回收。",
        "代码发布窗口\n每周二、周四 20:00 至 22:00。发布前 CI 必须全绿，且需一名同组同事 code review 通过。",
        "生产环境 SSH\n统一经跳板机 10.0.1.9 登录，开启双因子认证。禁止本地直连生产机，操作留全程录屏。",
        "服务器配置基线\n新机器统一使用 base-v3 镜像，关闭 root 远程登录，时区固定 Asia/Shanghai，日志接入统一采集。",
    ]),
    ("hr.md", ["hr"], [
        "年假规则\n入职满 1 年享 5 天带薪年假，满 10 年 10 天，满 20 年 15 天。当年未休完可顺延至次年 3 月底。",
        "请假流程\n飞书提交申请，直属主管审批。连续 3 天以上需 HR 备案，5 天以上需部门负责人审批。",
        "薪酬结构\n基本工资 + 绩效工资 + 年终奖。绩效按季度评定，年终奖在次年 1 月发放。",
        "员工档案查阅\n本人可查自己的档案。他人档案仅 HR 部门与直属上级可查，且系统留存查阅记录。",
        "试用期管理\n试用期 6 个月，期满前 30 天启动转正评估，评估通过后次月生效。",
    ]),
    ("finance.md", ["finance"], [
        "报销流程\n当月票据于次月 5 日前在财务系统提交，超期需部门负责人书面说明。审核通过后 10 个工作日内到账。",
        "大额采购会签\n单笔金额超过 5 万元的采购，需财务会签后再执行。超过 50 万元需总经理审批。",
        "差旅标准\n一线城市住宿 500 元/晚，二线 350 元/晚。市内交通按实报销，需提供行程单。",
        "发票要求\n增值税专用发票需提供公司全称与税号。电子发票需上传 PDF 原件，截图不予受理。",
        "服务器采购预算\n技术部采购服务器走年度预算，超预算部分需专项审批。",
    ]),
]


def build_demo_kb() -> int:
    """把四份文档拼成一个库，返回总块数。"""
    chunks = []
    for source, acl, texts in DOCS:
        for text in texts:
            chunks.append({
                "text": text,
                "source": source,
                "page": None,
                "index": len(chunks),
                "acl": acl,
            })
    OUT.mkdir(parents=True, exist_ok=True)
    kb_store.build(chunks, OUT)
    return len(chunks)


if __name__ == "__main__":
    n = build_demo_kb()
    print(f"建库完成：{n} 块 -> {OUT}")

    questions = ["服务器怎么申请", "年假怎么请", "发票有什么要求"]
    users = [("tech", "tech"), ("hr", "hr"), ("finance", "finance")]

    for q in questions:
        print(f"\n=== {q} ===")
        for name, dept in users:
            hits = kb_store.search(q, 3, OUT, {"dept": dept, "uid": 1})
            shown = [(h["index"], h["source"], round(h["score"], 3)) for h in hits]
            print(f"  {name:8s} -> {shown}")
