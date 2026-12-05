# ai-service

基于 FastAPI 的 AI 服务后端，三个能力：

- `POST /chat`：多轮问答，按 `session_id` 攒对话历史
- `POST /analyze`：接收 Java 代码，返回结构化的问题清单（JSON，可被程序直接消费）
- **RAG 检索问答**：把文档建成向量库，按问题检索相关块再让模型作答。目前是**服务层能力，还没开 HTTP 接口**

模型分工：对话走 DeepSeek（`service/llm_client.py`），Embedding 走硅基流动 `BAAI/bge-m3`（1024 维，`service/embed_client.py`）。DeepSeek 本身不提供 Embedding 接口。

## 目录结构

```
ai-service/
├─ app/main.py                启动入口：装配路由 + 中间件 + 全局异常处理器
├─ controller/
│  ├─ chat.py                 /ping /pingtest /history /chat
│  ├─ analyze.py              POST /analyze
│  └─ agent.py                POST /agent（只读）/ POST /agent/write（写，两阶段）
├─ service/
│  ├─ schemas.py              所有请求/响应模型（Pydantic）
│  ├─ prompts.py              五个场景的提示词模板（当前只有 code_review 接线）
│  ├─ analyzer.py             代码分析编排：填模板 → 调模型 → 校验 → 重试
│  ├─ chat_session.py         ChatSession：按会话攒对话历史
│  ├─ chat_service.py         业务层（当前仅 /ping 使用）
│  ├─ llm_client.py           唯一与 DeepSeek 通信的地方，含异常处理
│  ├─ embed_client.py         Embedding 客户端：硅基流动 bge-m3，1024 维
│  ├─ text_splitter.py        切块：split_text 定长切 / split_by_heading 按 ## 切
│  ├─ document_loader.py      读文件：按后缀分派 txt / md / pdf / docx
│  ├─ cleaner.py              清洗：找出并删掉多数块里重复的模板行（页眉页脚）
│  ├─ kb_store.py             向量库：build 建 / load 读 / search 检索（含 acl 过滤）
│  ├─ rag_pipeline.py         RAG 总装：ingest 建库 / ask 检索+作答
│  ├─ tools.py                工具表 + 声明 + execute（三道闸：白名单/必填/类型）
│  ├─ agent.py                只读 Agent：手写 ReAct 循环（/agent 用）
│  ├─ agent_graph.py          写操作 Agent：LangGraph 图 + interrupt + checkpoint
│  ├─ tags.py                 文档块标签：tags.json 读写 + 写入计数 + update_tag
│  └─ idempotency.py          幂等表：get / put（与 checkpoint 同库不同表）
├─ config/settings.py         运行时配置，启动时从 key.env 读 key 与 RAG 参数
├─ utils/logger.py            日志：轮转文件 + 统一格式
├─ apps/app02.py              /jobs 接口所在模块（FastAPI 参数类型练习，非业务）
├─ tests/                     实验脚本 + pytest 用例，逐项说明见 tests/README.md
├─ out_readme/ out_tech/ …    build() 写出的向量库（kb.faiss + kb_meta.json）+ tags.json，可重建，不进 Git
├─ checkpoints.db             LangGraph 状态快照 + idempotency 表（不进 Git）
├─ key.env                    API key（不进 Git）
├─ logs/                      运行日志（不进 Git）
├─ pyproject.toml             可编辑安装配置（packages 决定 `import service` 能不能用）
└─ requirements.txt
```

## 一、依赖安装

需要 Python 3.12+。

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -e .
```

`requirements.txt` 是**依赖清单**：换电脑，或删掉 `.venv` 重建环境时，`pip install -r requirements.txt` 会照单把包装齐。本机已经装过的包，清单里少一行也照样能跑，但换机器就会在 import 时直接 `ModuleNotFoundError`。所以每装一个新依赖，都要同步往这个文件里加一行。

直接依赖：`fastapi`、`uvicorn`、`openai`、`pydantic-settings`、`pypdf`、`python-docx`、`numpy`、`faiss-cpu`、`pytest`。

`pip install -e .` 是**可编辑安装**，做完之后在 `tests/` 下写脚本不用自己补 `sys.path` 就能 `import service`。`pyproject.toml` 的 `packages` 列了六个顶层包；**新增顶层包要往这里加一项再重装一次**，否则换个目录就 import 不到。

## 二、配置 key

在项目根目录新建 `key.env`：

```
DEEPSEEK_API_KEY=sk-你的key
SILICONFLOW_API_KEY=你的key
```

- 由 `config/settings.py` 在启动时读一次，**不要提交到 Git**（`.gitignore` 已忽略）
- 换 key 后需要重启服务才生效
- `SILICONFLOW_API_KEY` 只给 `service/embed_client.py` 用；对话接口仍只走 DeepSeek

RAG 的五个参数也在 `config/settings.py`，都有默认值，不配也能跑：

| 参数 | 默认 | 作用 |
|---|---|---|
| `rag_chunk_size` | 500 | 单块最多多少字符 |
| `rag_overlap` | 100 | 相邻块重复多少字符 |
| `rag_top_k` | 3 | 喂给模型几块 |
| `rag_candidate_factor` | 5 | 候选数 = `k × 这个值`，决定 acl 过滤的安全线 |
| `rag_min_z` | `None` | 门禁：top1 的 z 分数低于它就跳过模型直接返回空。默认不启用 |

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
| GET | `/history/{session_id}` | 按会话号查真实历史，`?limit=N` 控制最近 N 条（默认 5）；会话不存在返回空列表 |
| POST | `/chat` | 多轮问答 |
| POST | `/analyze` | 代码分析，返回结构化 JSON |
| GET | `/jobs/{kd}?xl=&gj=` | **教学示例**（`apps/app02.py`）：路径参数 + 查询参数的语法练习，返回假数据，不是业务接口 |
| POST | `/agent` | 只读问答的 Agent 入口：模型自己决定调哪个工具、调几次 |
| POST | `/agent/write` | 写操作的两阶段入口：第一次算 diff 停下等确认，第二次带 `confirm` 继续 |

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

### 错误响应格式

所有业务异常都转成结构化 JSON，不吐 traceback：

```json
{"detail": "文档没有可提取的文本", "code": "EMPTY_DOC"}
```

| 异常 | HTTP | code |
|---|---|---|
| `RagError`（空文件 / 格式不支持等问题） | 400 | `EMPTY_DOC` / `UNSUPPORTED` |
| `LLMError`（key 失效、限流、连不上） | 503 | `LLM_ERROR` |
| `AnalysisError`（模型反复返回不合规内容） | 503 | `ANALYSIS_ERROR` |
| `EmbedError`（向量服务不可用） | 503 | `EMBED_ERROR` |

400 和 503 的分界：**你传的东西不对给 400（改输入），我这边暂时不行给 503（可重试）**。key 失效不是调用方的错，所以是 503 不是 400。

## 四、RAG 检索问答（服务层）

### 怎么用

```python
from service import rag_pipeline

# 建库：离线跑一次，会调 embed（花钱），结果落盘
rag_pipeline.ingest("README.md", "out_readme")     # → {'source','chunks','chars','cleaned','dropped'}

# 提问：每问一次 = 一次 embed + 一次 chat
r = rag_pipeline.ask("怎么把服务跑起来", "out_readme", {"dept": "tech"})
print(r["answer"])
for s in r["sources"]:
    print(s["used"], s["score"], s["index"], s["snippet"][:40])
```

`ask()` 返回 `{"answer": str, "sources": list[dict]}`，每条 source 的字段：

| 字段 | 含义 |
|---|---|
| `source` / `page` / `index` | 来自哪个文件、第几页、第几块 |
| `score` | 余弦相似度 |
| `snippet` | 围绕问题命中位置截的 120 字（不是块开头） |
| `used` | **这一块是否真被答案引用**（模型在答案里标了 `[#块号]`） |

`used` 和 `score` 不是一回事：`score` 只说明「字面像不像」，`used` 才说明「答案用没用它」。实测经常出现 top1 分数最高、`used=False` 的情况。

### 权限过滤

`kb_meta.json` 里每块带 `acl` 字段（`["tech"]` / `["tech","hr"]`）。`ask(..., user={"dept": "tech"})` 时，`kb_store.search` 先按 `k × 5` 宽召回，再逐块比对 `acl`，最后取前 k 条。

⚠️ 宽召回 + 后过滤 ⇒ 可见占比低时会漏召回。老库（11-22 之前建的）没有 `acl` 字段，必须重建。

### 判「有没有答案」

不靠分数阈值（绝对余弦值不能跨库比较），靠**引用标记**：system prompt 要求模型在每句话末标 `[#块号]`，`cited_hits()` 一个都抽不到就直接返回「资料中没有相关内容」。

三层各管一段：分数拦跑题、引用标记拦编造、模型判断内容相关性。实测数据和推导过程见 [docs/设计决策.md](docs/设计决策.md)。

## 五、Agent（工具调用 + 人工确认）

两套实现并存，按「读」和「写」分：

| | 只读问答 | 写操作 |
|---|---|---|
| 入口 | `POST /agent` | `POST /agent/write` |
| 代码 | `service/agent.py`（手写循环） | `service/agent_graph.py`（LangGraph 图） |
| 能调的工具 | `search_kb` / `now` / `read_section` | 再加 `update_tag`（**必须人工确认**） |
| 工具失败 | `_run_with_retry` 自动重试 `MAX_RETRIES` 次 | 不重试，回填错误让模型自己改参数 |

### 两阶段调用

```bash
# 第一次：算 diff，停下等确认（tags.json 一个字节都没动）
POST /agent/write
{"question": "给第 7 块打上 config 标签", "thread_id": "w1", "idempotency_key": "<uuid>"}

→ {"status": "pending", "thread_id": "w1",
   "diff": {"index": 7, "tag": "config", "before": [], "after": ["config"],
            "summary": "给第 7 块打上 config 标签"}}

# 第二次：带决定继续
POST /agent/write
{"thread_id": "w1", "confirm": true, "idempotency_key": "<同一个 uuid>"}

→ {"status": "done", "answer": "已给第 7 块打上 config 标签"}
```

`confirm` 是**三态**，不是 `bool`：

| 值 | 含义 |
|---|---|
| 不传（`None`） | 第一次调用，算 diff 就停 |
| `true` | 人点了确认，真写盘 |
| `false` | 人点了拒绝，什么都不写 |

写成 `bool` 再给默认 `False`，「没传」和「拒绝」就分不出来了。

四种可能的 `status`：`pending`（等确认）/ `done` / `rejected` / `no-confirm`（模型没打算改，直接回答了）。

### 请求字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `question` | string | 只有第一次用；resume 时可不传（默认空串） |
| `dept` | string | 默认 `tech`，决定检索走哪个库 |
| `thread_id` | string | 会话标识，同一次操作两次调用必须一致 |
| `confirm` | bool \| null | 三态：不传＝第一次，`true`＝确认，`false`＝拒绝 |
| `idempotency_key` | string | 客户端生成，一次写操作一个；重试时复用同一个 |

### 响应字段

| `status` | 带什么 |
|---|---|
| `pending` | `diff`（要改什么，人看的预览） |
| `done` / `rejected` | `answer`（模型的话） |
| `no-confirm` | `answer`（模型没打算改，直接回答了，不用再调 resume） |
| `error` | `message`（没有可恢复的会话 / 已完成） |

### 落盘与恢复

`checkpoints.db`（sqlite，路径由 `settings.checkpoint_db` 定）存状态快照。**进程重启后，同一个 `thread_id` 能接着上次的断点继续** —— `MemorySaver` 做不到，它一退就没了。

```bash
# 起一次，停在 interrupt
.venv\Scripts\python.exe tests\resume_across_process.py start
# 关掉窗口、新开一个，同一 thread_id 接着走
.venv\Scripts\python.exe tests\resume_across_process.py confirm
```

### 工具的四种失败

都不崩，降级成一句错误回填给模型：

| 失败 | 回填的内容 |
|---|---|
| 工具抛非 `ToolError` 异常 | `工具执行异常：RuntimeError：boom` |
| 超时（`settings.tool_timeout` 默认 5s） | `工具执行超时，未拿到结果` |
| 工具名不存在 | `没有这个工具：xxx` |
| `arguments` 不是合法 JSON | `参数不是合法 JSON...` |

### 设计理由与已知坑

为什么写操作单独一条路、`confirm` 为什么三态、四个标识为什么不合并、`interrupt` 为什么要小心副作用、超时为什么停不下来、两套实现差在哪 —— 都在 **[docs/设计决策.md](docs/设计决策.md)**。

## 六、测试

### pytest

```bash
.venv\Scripts\python -m pytest tests/ -v
```

**22 条，全部离线跑**（用 `monkeypatch` 替掉模型调用、embed、临时库、假工具，不发真实请求）：

| 文件 | 条数 | 盯什么 |
|---|---|---|
| `test_pipeline.py` | 4 | 建库/检索的边界：空文件、格式不支持、部门不存在、acl 双向过滤 |
| `test_guard.py` | 4 | `/analyze` 的 `Literal` 校验 + 三种重试（空内容、坏 JSON、非法字段） |
| `test_tools.py` | 4 | `execute` 的三道闸：缺必填、类型错、多传键、工具名不存在 |
| `test_agent.py` | 3 | 手写循环：坏参数时工具不被调、撞 `MAX_STEPS`、`search_kb` 按 dept 过滤 |
| `test_agent_graph.py` | 1 | 图版：只 `start` 不确认时 `tags.json` 一个字节没动 |
| `test_idempotency.py` | 2 | 同 key 不重复写（计数 1→1）、换 key 会再写（1→2） |
| `test_fail_modes.py` | 4 | 工具抛非 `ToolError` / 超时 / 工具名不存在 / 坏 JSON，四种都不崩 |

⚠️ 文件名必须是 `test_*.py`、函数名必须是 `test_*`，否则 pytest **静默不收集**（显示 `collected 0 items`，不报错）。

### 实验脚本

```bash
.venv\Scripts\python.exe tests\<脚本名>.py
```

每个脚本的实测数字、依赖关系、产物目录见 `tests/README.md`。其中 `test_guard.py` 是 `/analyze` 的回归测试（四条：`Literal` 拦非法 severity、空内容重试、坏 JSON 重试、非法字段重试），用假函数替换 `llm_client.chat`，不发真实请求。

## 七、日志

`utils/logger.py` 用标准库 logging，日志落 `logs/ai-service.log`，单文件 1MB 轮转、保留 3 个备份；`logs/` 已加进 `.gitignore`。

记录的内容：

- **每次模型调用**的 token 用量（prompt / completion / total）
- **每次建库**一行：`ingest | src= | chunks= | chars= | cleaned= | dropped= | dir= | Nms`
- **每次检索**一行：`ask | q= | dept= | k= | cand= | vis= | ret= | top1= | cited= | min_z= | tok= | Nms | 结果`
- JSON 解析失败或字段校验失败时的第几次重试，以及重试耗尽
- 每次请求耗时，由 `app/main.py` 的中间件统一记录，404 / 422 也记

请求耗时示例：

```
method=GET path=/health status=200 cost_ms=5.6
```

## 已知限制

**会话与部署**

- **会话不持久**：`sessions` 是模块级字典，进程重启即丢失。生产环境应存 Redis
- **单进程有效**：多 worker 启动时每个进程各有一份字典，会话不共享

**`/analyze`**

- **最坏会调 3 次模型**：`MAX_RETRY = 2`，格式一直不合规时重试两次再报 503，耗时约为单次的 3 倍
- **code 没有长度上限**：超长代码会直接撞上下文限制，需要调用方自己截断
- **`max_tokens` 设小了会截断**：响应里 `finish_reason=length` 表示回答被切断，HTTP 状态仍是 200

**模型调用**

- **思考模式默认关闭**：`llm_client.chat` 默认给 `extra_body={"thinking": {"type": "disabled"}}`，因为思考会让延迟和费用翻倍、且 `temperature` 失效。需要推理时传 `thinking=True`

**Agent**

- **checkpoint 用 sqlite 不是 Redis**：生态依赖不满足（`langgraph-checkpoint-redis` 要 Redis 8+ / Redis Stack）。单机满足「落盘 + 跨进程恢复」，但**不支持多实例共享**、**没有 TTL**
- **`checkpoints.db` / `idempotency` 两表会无限增长**，没有过期清理
- **超时后线程停不下来**：只是「不再等」，任务仍在后台跑。**写操作超时后不能假设它没执行过**
- **两套实现并存**：只读走 `agent.py` 手写循环，写操作走 `agent_graph.py` 图，工具失败策略不同
- **`start()` 用已存在的 `thread_id` 会硬续旧状态** → 多半 400。`resume()` 这边已有检查，`start()` 还没有
- **`idempotency_key` 服务端不校验**：唯一性是客户端责任，用错了会命中上次结果
- **`status: "no-confirm"` 要调用方处理**：模型没打算改、直接回答了，这时不该再调 `resume`

**RAG**

- **没有 HTTP 接口**：`ingest` / `ask` 只能在 Python 里调，对外服务还没做
- **漏召回**：宽召回 + 后过滤的老问题，可见占比 < 30% 时会取不满 k 条。彻底解决要么分库、要么换支持 metadata filter 的向量库（pgvector / Milvus / Qdrant）；FAISS 的 `IndexFlat.search()` 不支持带条件过滤
- **`min_z` 门禁只判 top1**：第 2、3 条的相关块 z 分数可能滑到负值，逐条筛必然误伤真答案，所以只判第一名
- **`estimate_stats` 采不出分布的情况**：库少于 3 块时直接 `raise`（样本对太少，std 会算出 0 或 nan，门禁会静默失效）
- **建库会覆盖**：`ingest` 每次都重建整库，不支持增量追加
