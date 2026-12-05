# ai-service

基于 FastAPI 的 AI 服务后端，两个能力：

- `POST /chat`：多轮问答，按 `session_id` 攒对话历史
- `POST /analyze`：接收 Java 代码，返回结构化的问题清单（JSON，可被程序直接消费）

模型统一走 DeepSeek，通信集中在 `service/llm_client.py`。

## 目录结构

```
ai-service/
├─ app/
│  ├─ main.py                 启动入口：装配路由 + 中间件 + 全局异常
│  └─ __init__.py
├─ controller/
│  ├─ chat.py                 /chat /ping /history 等接口
│  └─ analyze.py              POST /analyze
├─ service/
│  ├─ schemas.py              所有请求/响应模型（Pydantic）
│  ├─ prompts.py              五个场景的提示词模板
│  ├─ analyzer.py             代码分析编排：填模板 → 调模型 → 校验 → 重试
│  ├─ chat_session.py         ChatSession：按会话攒对话历史
│  ├─ chat_service.py         业务层（当前仅 /ping 使用）
│  ├─ llm_client.py           唯一与 DeepSeek 通信的地方，含异常处理
│  └─ embed_client.py         Embedding 客户端：硅基流动 bge-m3，1024 维
├─ config/settings.py         运行时配置，启动时从 key.env 读 key
├─ utils/logger.py            日志：轮转文件 + 统一格式
├─ apps/app02.py              /jobs 接口所在模块
├─ tests/                     实验与回归脚本，逐项说明见 tests/README.md
├─ key.env                    API key（不进 Git）
├─ logs/                     运行日志（不进 Git）
├─ README.md
└─ requirements.txt
```

## 一、依赖安装

需要 Python 3.12+。

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

`requirements.txt` 是**依赖清单**：换电脑，或删掉 `.venv` 重建环境时，`pip install -r requirements.txt` 会照单把包装齐。本机已经装过的包，清单里少一行也照样能跑，但换机器就会在 import 时直接 `ModuleNotFoundError`。所以每装一个新依赖，都要同步往这个文件里加一行。

主要依赖：`fastapi`、`uvicorn`、`openai`、`pydantic-settings`。

## 二、配置 key

在项目根目录新建 `key.env`：

```
DEEPSEEK_API_KEY=sk-你的key
SILICONFLOW_API_KEY=你的key
```

- 由 `config/settings.py` 在项目启动时读取一次，**不要提交到 Git**
- 换 key 后需要重启服务才生效
- `SILICONFLOW_API_KEY` 只给 `service/embed_client.py` 用（硅基流动 `BAAI/bge-m3`，1024 维）；服务接口仍只走 DeepSeek

## 三、启动

```bash
uvicorn app.main:app --reload
```

从项目根目录执行。`python app/main.py` 不行 —— 那样模块搜索路径会变成 `app/`，`controller/`、`service/` 这些同级包就找不到了。

默认 `http://127.0.0.1:8000`，交互式文档 `http://127.0.0.1:8000/docs`。

### 接口清单

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/health` | 健康检查，返回 `{"status":"ok"}` |
| GET | `/ping` | 分层演示：路由 → service → 模型 |
| GET | `/pingtest/1` | 固定路径，演示「固定路径必须写在 `{id}` 之前」 |
| GET | `/pingtest/{id}` | 路径参数 + 类型校验，传非整数返回 422 |
| GET | `/history/{session_id}` | 按会话号查真实历史，`?limit=N` 控制返回最近 N 条（默认 5）；会话不存在返回空列表 |
| POST | `/chat` | 多轮问答 |
| POST | `/analyze` | 代码分析，返回结构化 JSON |
| GET | `/jobs/{kd}?xl=&gj=` | 来自 `apps/app02.py`，路径参数 + 两个可选查询参数 |

所有路径平铺在根上，`include_router` 未设 `prefix`，所以是 `/analyze` 而不是 `/chat/analyze`。

### POST /chat

请求：

```json
{"question": "我叫韩宇", "session_id": "t1"}
```

响应：

```json
{"answer": "你好，韩宇"}
```

同一个 `session_id` 连续调用会累积上下文；`session_id` 为必填，不传返回 422。会话存在进程内存，重启即清空。

### POST /analyze

请求：

```json
{"code": "public int divide(int a, int b) { return a / b; }"}
```

响应：

```json
{
  "issues": [
    {
      "line": "第 1 行",
      "problem": "b 为 0 时抛 ArithmeticException",
      "severity": "高",
      "suggestion": "调用前判断 b == 0，或改用浮点除法"
    }
  ]
}
```

字段约束：

- `severity` 只能是 `高` / `中` / `低`，由 `Literal` 强制，其他值会被 Pydantic 拒绝
- 代码没问题时返回 `{"issues": []}`
- 模型连续 3 次返回不合规内容时，接口返回 **503** 而不是把坏数据返回给调用方

代码片段较长时，JSON 里的双引号要转义成 `\"`、换行写成 `\n`。可以先用 Python 转一次：

```bash
.venv\Scripts\python.exe -c "import json,pathlib;print(json.dumps({'code':pathlib.Path('code.txt').read_text(encoding='utf-8')},ensure_ascii=False))"
```

## 四、测试

跑法：项目根目录、venv 已激活时 `python tests/<脚本名>.py`。每个脚本的实测数字和依赖关系见 `tests/README.md`。

### 回归测试

```bash
.venv\Scripts\python.exe tests\test_guard.py
```

覆盖四条：

1. `Literal` 拦住非法的 `severity`（传 `"严重"` 会抛 `ValidationError`）
2. 模型返回空内容时重试 3 次后抛 `AnalysisError`
3. 模型返回坏 JSON 时重试 3 次后抛 `AnalysisError`
4. 模型返回合法 JSON 但 `severity` 非法时重试 3 次后抛 `AnalysisError`

后三条用假函数替换 `llm_client.chat`，不发真实请求；全部打印 OK 即为通过。

### 实验脚本

| 脚本 | 做什么 | 是否真发请求 |
|---|---|---|
| `rag_probe.py` | 裸问 vs 把 README 全文拼进 prompt，`prompt` 从 28 涨到 1906 | DeepSeek |
| `chunk_probe.py` | 按字符切块 + overlap，三组参数、三个边界、两条自检 | 本地 |
| `chunk_md.py` | 按 `##` / `###` 切块，输出 10 个标题块 | 本地 |
| `pdf_probe.py` | pypdf 抽 261 页操作手册的文本，喂给 `split_text` 切出 72 块 | 本地 |
| `retrieval_probe.py` | 关键词检索：问题1 命中，"怎么把服务跑起来" 0 命中 | 本地 |
| `embed_probe.py` | 余弦相似度 + 四组文本对，自己跟自己是 1.0 | 硅基流动 |
| `semantic_search.py` | 问题 + 10 个标题一次转向量，余弦降序取 top3，「三、启动」排第一 | 硅基流动 |
| `test_guard.py` | 见上 | 假函数 |

复用关系：`chunk_probe.split_text`、`chunk_md.split_by_heading`、`embed_probe.cosine_similarity`、`service.embed_client.embed`。前三个脚本有 `__main__` 守卫，被 import 时不会跑自己的验证输出。

## 五、日志

`utils/logger.py` 用标准库 logging，日志落 `logs/ai-service.log`，单文件 1MB 轮转、保留 3 个备份；`logs/` 已加进 `.gitignore`。

三处自动记录：

- 每次模型调用的 token 用量（prompt / completion / total）
- JSON 解析失败或字段校验失败时的第几次重试，以及重试耗尽
- 每次请求耗时，由 `app/main.py` 的中间件统一记录，404 / 422 也记

请求耗时示例：

```
method=GET path=/health status=200 cost_ms=5.6
```

## 已知限制

- **会话不持久**：`sessions` 是模块级字典，进程重启即丢失。生产环境应存 Redis
- **单进程有效**：多 worker 启动时每个进程各有一份字典，会话不共享
- **思考模式默认关闭**：`llm_client.chat` 默认给 `extra_body={"thinking": {"type": "disabled"}}`，因为思考会让延迟和费用翻倍、且 `temperature` 失效。需要推理时传 `thinking=True`
- **`/analyze` 最坏会调 3 次模型**：`MAX_RETRY = 2`，格式一直不合规时会重试两次再报 503，耗时约为单次的 3 倍
- **`/analyze` 的 code 没有长度上限**：超长代码会直接撞上下文限制，需要调用方自己截断
- **`max_tokens` 设小了会截断**：响应里 `finish_reason=length` 表示回答被切断，HTTP 状态仍是 200
