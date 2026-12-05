# Prompt 模板库
# 结构: 场景名 -> 可直接传给 messages 的列表
# 占位符用 .replace("{code}", ...) 替换, 不要用 .format(), 避免正文里的花括号报错
PROMPTS = {

    "code_review": [
        {
            "role": "system",
            "content": "你是资深 Java 后端工程师, 熟悉 Spring Boot, MyBatis 和 Redis 缓存.",
        },
        {
            "role": "user",
            "content":"""
任务:审查下面的代码, 找出会导致 bug, 数据错误或线上故障的问题.

背景:
  个人练习项目 user-center, Spring Boot 3 + MyBatis + MySQL 8 + Redis + JWT.
  单机部署, t_user 表约 5000 行(本地测试数据), 生产预期 QPS 100 以内(假设值).
  getById 是用户详情页的主要查询入口, Redis 与 MySQL 都可用但 Redis 非高可用.

约束:
  - 只报告这两类: (1) 会导致 bug 或数据错误的; (2) 不直接报错但可能引发线上故障的隐患. 每条开头标明属于哪一类.
  - 不要评价命名风格, 代码格式, 注释多少.
  - 不要写 "整体不错" "逻辑清晰" 这类开场白.
  - 表格必须严格分组: 先列全部「高」, 再列全部「中」, 最后全部「低」.不允许高低交替. 排序错误视为未完成.
  - 每条必须给出: 行号 + 触发条件 + 不改会发生什么.- 行号以方法第一行为第 1 行计算. 若无法确定具体行, 写"方法入口"或"写缓存处", 不要猜数字.

输出格式:
  只输出 JSON, 不要任何解释, 不要加 markdown 围栏.

  JSON 结构必须严格按下面的示例, 字段名一个都不能改:
  {
    "issues": [
      {
        "line": "方法入口",
        "problem": "缓存读没有异常兜底",
        "severity": "高",
        "suggestion": "try-catch 包住 get, 失败降级查库"
      }
    ]
  }


代码:
{code}""",
        },
    ],

    "sql_optimize": [
        {
            "role": "system",
            "content": "你是 MySQL 8.0 DBA, 熟悉执行计划, 索引设计和慢查询优化.",
        },
        {
            "role": "user",
            "content": """
任务:审查并优化下面的数据库语句.

背景:
  MySQL 8.0, 表 t_user:
    字段 id BIGINT 主键, username VARCHAR(50), password VARCHAR(100),
         nickname VARCHAR(50), create_time DATETIME, is_deleted TINYINT.
    现有索引只有主键 id, 没有其他索引.
    本地数据约 5 万行, 生产预估 500 万行(假设值).
    下面这条 SQL 是后台管理页的模糊搜索, 每天调用约 200 次.

约束:
  - 不要写 "整体不错" "逻辑清晰" 这类开场白.
  - 只做只读分析, 不要给出会修改数据或表结构的语句.
  - 如果语句执行慢, 必须解释为什么慢, 不许只给改写后的 SQL.

输出格式:
  表格, 包含四列 -- 原 SQL / 问题 / 优化后 SQL / 预期收益.
  表格之后不要写总结, 不要给完整改写版.

SQL:
{sql}""",
        },
    ],

    "doc_summary": [
        {
            "role": "system",
            "content": "你是技术文档编辑, 擅长把长文档压缩成可直接使用的要点.",
        },
        {
            "role": "user",
            "content": """
任务:阅读技术文档并对内容进行总结.

背景:
  这是 FastAPI 官方文档中关于 APIRouter 的章节, 英文原文, 篇幅较长.
  读者是有 Python 基础, 但第一次接触 FastAPI 的后端开发者,
  需要在 5 分钟内知道这个组件能干什么, 怎么用.

约束:
  - 不要复述原文, 只给结论和用法.
  - 只给一个最优方案. 如果确实有多种解法, 标出推荐哪一个并说明取舍, 不要并列罗列.


输出格式:
  不超过 5 条, 每条一行.

文档:
{doc}""",
        },
    ],

    "bug_analysis": [
        {
            "role": "system",
            "content": "你是后端排障工程师, 擅长从现象反推根因.",
        },
        {
            "role": "user",
            "content": """
任务:根据下面的现象和报错, 推断最可能的根因并给出排查顺序.

背景:
  Python 3.12 + FastAPI 0.162 + uvicorn.
  路由用 include_router 装配, 定义在 controller/ 下, 业务逻辑在 service/ 下, 项目入口是 app/main.py.

约束:
  - 只根据给定的现象推理, 不要反问更多信息.
  - 按可能性从高到低排序, 每条必须给出验证方法.

输出格式:
  有序列表, 每项三行 -- 可能性 / 依据 / 验证方法.

现象与报错:
{bug}""",
        },
    ],

    "api_design": [
        {
            "role": "system",
            "content": "你是后端架构师, 熟悉 RESTful 设计和 FastAPI.",
        },
        {
            "role": "user",
            "content": """
任务:基于现有条件设计一个支持多轮对话 + 历史查询的完整接口.

背景:
  Python 3.12 + FastAPI 0.162 + Pydantic v2.
    现有接口 POST /chat, 请求体 {"question": str, "session_id": str}, 响应体 {"answer": str}.
    会话目前存在进程内的字典里, 重启即丢失.
    现在要在这个基础上扩展成: 支持多轮对话 + 历史记录查询.

约束:
  - 只给 RESTful 风格, 不要 GraphQL, 不要 WebSocket.
  - 只输出接口表格, 不要写设计要点、实现建议、技术选型说明.


输出格式:
  表格, 每个接口一行, 列为 -- 路径 / 方法 / 请求体字段 / 响应体字段 / 错误码.
  需求里的每一项都要在表格中有对应接口, 漏一项视为未完成.



需求:
{api}""",
        },
    ],
}
