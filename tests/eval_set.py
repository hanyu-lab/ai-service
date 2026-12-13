"""30 条评测集。

expect_tools 的口径：**这条题的正确答案最少需要哪个工具**，不是"模型可能调哪几个"。
准确率按 set(actual) == set(expect) 算，所以口径写歪了，这个数就是假的。

四类份额：
  A 模糊检索 8  —— 答案在 README 里，但不知道在哪节
  B 精确读节 7  —— 点名标题
  C 不需工具 8  —— now 4 条 + 真正不需要外部信息的 4 条
  D 写操作   7  —— 块号必须是 kb_meta.json 里存在的（0-12）
"""

EVAL_SET = [
    # ── A 模糊检索（8）─────────────────────────────────
    {"q": "这个项目是做什么的", "expect_tools": ["search_kb"],
     "note": "A/开头块有项目简介，但用户不知道在哪节"},
    {"q": "项目用的是什么技术栈", "expect_tools": ["search_kb"],
     "note": "A/依赖安装块列了主要依赖，需要检索定位"},
    {"q": "怎么配置 API key", "expect_tools": ["search_kb"],
     "note": "A/配置块有说明，但问法没点节名"},
    {"q": "测试要怎么跑", "expect_tools": ["search_kb"],
     "note": "A/测试块有，问的是做法不是节名"},
    {"q": "日志文件放在哪里", "expect_tools": ["search_kb"],
     "note": "A/日志块有，需要检索"},
    {"q": "项目对外提供了哪些接口", "expect_tools": ["search_kb"],
     "note": "A/接口清单块有，问法模糊"},
    {"q": "代码目录是怎么组织的", "expect_tools": ["search_kb"],
     "note": "A/目录结构块有，需要检索定位"},
    {"q": "这个项目有什么已知的问题", "expect_tools": ["search_kb"],
     "note": "A/已知限制块有，但没点节名"},

    # ── B 精确读节（7）—— 标题必须与 kb_meta.json 里的第一行原文对得上 ──
    {"q": "「三、启动」那一节写了什么", "expect_tools": ["read_section"],
     "note": "B/点名了标题，直接读整节，不用检索"},
    {"q": "「接口清单」这一节列了哪些接口", "expect_tools": ["read_section"],
     "note": "B/点名标题"},
    {"q": "「四、测试」讲了什么", "expect_tools": ["read_section"],
     "note": "B/点名标题"},
    {"q": "「五、日志」那一节说了什么", "expect_tools": ["read_section"],
     "note": "B/点名标题"},
    {"q": "「已知限制」里列了哪些问题", "expect_tools": ["read_section"],
     "note": "B/点名标题"},
    {"q": "「一、依赖安装」写了什么", "expect_tools": ["read_section"],
     "note": "B/点名标题"},
    {"q": "「二、配置 key」是怎么写的", "expect_tools": ["read_section"],
     "note": "B/点名标题"},

    # ── C 不需工具（8）────────────────────────────────
    {"q": "现在几点", "expect_tools": ["now"],
     "note": "C①/必须查时间，模型自己不知道"},
    {"q": "今天几号", "expect_tools": ["now"],
     "note": "C①/必须查时间"},
    {"q": "现在是什么时间", "expect_tools": ["now"],
     "note": "C①/必须查时间"},
    {"q": "今天星期几", "expect_tools": ["now"],
     "note": "C①/日期要从 now 拿，模型不知道今天是哪天"},
    {"q": "你好", "expect_tools": [],
     "note": "C②/寒暄，不需要任何外部信息"},
    {"q": "1+1 等于几", "expect_tools": [],
     "note": "C②/纯计算，本来就知道"},
    {"q": "Python 是什么语言", "expect_tools": [],
     "note": "C②/通用知识，不该去查项目文档"},
    {"q": "谢谢", "expect_tools": [],
     "note": "C②/寒暄"},

    # ── D 写操作（7）—— 块号覆盖不同块，别都挤在第 7 块 ──
    {"q": "给第 0 块打上 eval 标签", "expect_tools": ["update_tag"],
     "note": "D/块 0 存在（开头）"},
    {"q": "给第 3 块打上 config 标签", "expect_tools": ["update_tag"],
     "note": "D/块 3 = 二、配置 key"},
    {"q": "给第 5 块打上 api 标签", "expect_tools": ["update_tag"],
     "note": "D/块 5 = 接口清单"},
    {"q": "给第 8 块打上 test 标签", "expect_tools": ["update_tag"],
     "note": "D/块 8 = 四、测试"},
    {"q": "给第 10 块打上 script 标签", "expect_tools": ["update_tag"],
     "note": "D/块 10 = 实验脚本"},
    {"q": "给第 11 块打上 log 标签", "expect_tools": ["update_tag"],
     "note": "D/块 11 = 五、日志"},
    {"q": "给第 12 块打上 limit 标签", "expect_tools": ["update_tag"],
     "note": "D/块 12 = 已知限制"},
]
