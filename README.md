# ai-service

基于 FastAPI 构建的企业知识库问答与智能体服务，提供结构化代码分析、无框架手写全链路 RAG 以及双轨 ReAct / LangGraph Agent 编排能力。

- **对话与推理**：OpenAI 兼容协议接入 DeepSeek（`service/llm_client.py`）
- **文本向量化**：硅基流动 `BAAI/bge-m3` 1024 维向量模型（`service/embed_client.py`）
- **检索与持久化**：FAISS `IndexFlatIP`、SQLite（状态快照 / 幂等表 / 调用审计）、可选 Redis Stack

---

## 目录结构

```text
ai-service/
├─ app/main.py                应用入口：路由装配、请求耗时日志与统一异常处理
├─ controller/
│  ├─ chat.py                 GET /history/{session_id}、POST /chat
│  ├─ analyze.py              POST /analyze
│  └─ agent.py                POST /agent（只读）、POST /agent/write（两阶段写操作）
├─ service/
│  ├─ schemas.py              请求/响应 Pydantic 模型与字段约束
│  ├─ prompts.py              场景化提示词模板
│  ├─ analyzer.py             代码缺陷分析编排与结构化输出校验重试
│  ├─ chat_session.py         多轮对话历史会话管理
│  ├─ llm_client.py           DeepSeek 客户端封装与异常映射
│  ├─ embed_client.py         bge-m3 Embedding 客户端封装
│  ├─ document_loader.py      多格式文档加载（txt / md / pdf / docx）
│  ├─ text_splitter.py        文本切块（按标题切分 / 定长滑动窗口切分）
│  ├─ cleaner.py              跨页高频模板行（页眉页脚）清洗
│  ├─ kb_store.py             FAISS 索引与 JSON 元数据双文件存储、宽召回 ACL 过滤与噪声统计
│  ├─ rag_pipeline.py         RAG 服务编排（ingest 建库 / ask 检索问答与引用溯源）
│  ├─ tools.py                工具声明、只读函数表、写工具注册表（schema/propose/commit）与参数校验闸
│  ├─ agent.py                只读问答 Agent：手写 ReAct 循环与四层预算上限
│  ├─ answer_cache.py         Redis 答案缓存：键生成、读写、写前准入与库版本号维护
│  ├─ agent_graph.py          写操作 Agent：LangGraph 状态图、人工确认中断与状态恢复
│  ├─ checkpoint_factory.py   Checkpointer 工厂（按配置切换 SQLite / Redis Stack）
│  ├─ auth.py                 HMAC-SHA256 签名 Token 签发、验签与 FastAPI 鉴权依赖
│  ├─ permissions.py          工具级与块级 ACL 权限判定（fail-closed）
│  ├─ tags.py                 文档块标签管理（独立持久化于 tags.json）
│  ├─ idempotency.py          写操作幂等键存储与去重校验
│  ├─ ai_call_log.py          AI 调用审计日志持久化（独立 ai_call_log.db）
│  └─ ttl.py                  SQLite Checkpoint 活跃记录与过期清理
├─ config/settings.py         集中式配置管理（基于 pydantic-settings 读取 key.env）
├─ utils/logger.py            按体积轮转日志器（logs/ai-service.log）
├─ docs/设计决策.md           核心架构决策记录（ADR）
├─ docs/接入指南.md           面向接入方：Token 契约、角色与 ACL、错误码、联调步骤
├─ demo/index.html            API 接入示例页（挂载于 /demo/，原生 HTML + fetch）
├─ tests/                     单元测试（pytest）、评测集与机制验证脚本，详见 tests/README.md
├─ Dockerfile                 容器镜像定义（python:3.12-slim + libgomp1）
├─ compose.yaml               AI 服务与 Redis Stack 容器编排
├─ pyproject.toml             可编辑安装与包发现配置
└─ requirements.txt           Python 运行与测试依赖清单
```

---

## 核心架构

```mermaid
flowchart TD
    A["Client / API Caller"] --> B["FastAPI Entrypoint (Auth / Pydantic / Error Handlers)"]
    B --> C{"Read or Write"}
    C -->|"POST /agent"| D["agent.run (ReAct Loop)"]
    C -->|"POST /agent/write"| E["agent_graph.start (LangGraph)"]
    D --> F["llm_node"]
    E --> F
    F -->|"tool_calls"| G["tool_node"]
    F -->|"finish"| Z["Response"]
    G --> H["execute (Whitelist / Required / Type Check)"]
    H --> I{"Tool Dispatch"}
    I -->|"search_kb"| J["kb_store.search"]
    I -->|"read_section"| K["kb_meta.json"]
    I -->|"update_tag / update_chunk"| L["confirm_node"]
    J --> M["Embedding API"]
    M --> N[("FAISS + kb_meta.json")]
    K --> N
    L --> O["interrupt(diff) -> Human Confirm"]
    O -->|"confirm = true"| P["Check idempotency -> commit"]
    O -->|"confirm = false"| Q["Rejected (No Write)"]
    P --> R[("tags.json / kb_meta.json / kb.faiss / idempotency")]
    G --> F
    F -.-> S[("Checkpoint Store (SQLite / Redis)")]
```

### 答案缓存（`/agent`）

只读问答结果按请求维度缓存在 Redis 中，命中时直接返回，跳过检索与模型调用：

- **缓存键**：`ans:{settings.kb_version}.{n}:{dept}:{role}:{sha256(规范化问题)[:16]}`。规范化仅去除首尾空白并折叠连续空白；部门、角色参与键，避免跨权限复用。
- **版本号与自动失效**：`n` 取自 Redis 计数器 `kb:version`（缺失按 `0` 处理），`kb_version` 配置只作前缀命名空间。`update_chunk` 落盘成功后与 `rag_pipeline.ingest()` 重建成功后各自 `INCR` 一次，缓存即整体失效（不按前缀扫描删键）。`update_tag` 不影响回答，不递增。Redis 不可用时递增降级为告警，不阻塞写盘与建库。
- **写入准入**：本轮工具调用包含 `now`（时间敏感）或答案为「资料中没有相关内容」时不写入；命中返回前会重新生成 `trace_id`。
- **过期与失效**：TTL 由 `cache_ttl_minutes` 控制，Redis 自动过期；命中与未命中均记入 `logs/ai-service.log`，命中请求不写 `ai_call_log`（无模型调用）。
- **适用边界**：精确匹配，同义词或不同问法不共享缓存；`/chat`（多轮会话）与 `/agent/write`（两阶段状态机）不接入；评测脚本通过 `use_cache=False` 关闭缓存。

---

## 环境要求与配置

### 1. 本地安装（Python 3.12+）

```bash
python -m venv .venv
.venv\Scripts\activate      # Linux / macOS: source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

### 2. 配置文件

在项目根目录创建 `key.env`（已加入 `.gitignore`，切勿提交）：

```env
DEEPSEEK_API_KEY=sk-your-deepseek-key
SILICONFLOW_API_KEY=sk-your-siliconflow-key
AUTH_SECRET=your-64-char-hex-secret
```

> `AUTH_SECRET` 仅用于签发与校验 `X-User-Token`，需与外部模型 API Key 严格隔离。

`config/settings.py` 支持通过环境变量或 `key.env` 覆盖以下运行时参数：

| 参数 | 默认值 | 说明 |
|---|---|---|
| `rag_chunk_size` | `500` | 定长切块最大字符数 |
| `rag_overlap` | `100` | 相邻分块重叠字符数 |
| `rag_top_k` | `3` | 送入生成阶段的片段数量 |
| `rag_candidate_factor` | `5` | 宽召回倍数（`candidates = k * factor`） |
| `rag_min_z` | `None` | 可选 Z-score 门禁阈值，低于该值直接拒答（默认关闭） |
| `tool_timeout` | `5.0` | 单次工具执行超时时间（秒） |
| `checkpoint_backend` | `sqlite` | Checkpoint 存储后端：`sqlite` 或 `redis` |
| `checkpoint_db` | `checkpoints.db` | SQLite 状态库文件路径 |
| `redis_url` | `redis://localhost:6380` | Redis Stack 连接地址 |
| `checkpoint_ttl_minutes` | `1440` | Redis Checkpoint 过期时间（分钟，`-1` 为永不过期） |
| `cache_ttl_minutes` | `60` | 答案缓存过期时间（分钟） |
| `kb_version` | `v1` | 知识库版本前缀（缓存键命名空间；运行期序号由 Redis `kb:version` 自动递增，无需手动修改） |

---

## 启动方式

### 本地运行

```bash
uvicorn app.main:app --reload
```

从项目根目录启动，默认监听 `http://127.0.0.1:8000`，交互式 OpenAPI 文档地址为 `http://127.0.0.1:8000/docs`。

### Docker Compose 部署

`compose.yaml` 一键编排 `ai` 服务与 `redis/redis-stack-server`（支持 RediSearch + RedisJSON 与 AOF 持久化）：

```bash
# 首次启动前确保挂载的 SQLite 空文件已在宿主机存在，避免被 Docker 挂载为目录
touch checkpoints.db ai_call_log.db
docker compose up -d
docker compose ps
curl http://localhost:8000/health
```

- 容器内服务通过内部网络主机名 `redis:6379` 通信（`REDIS_URL=redis://redis:6379`）。
- 宿主机通过 `./out_readme`、`./checkpoints.db`、`./ai_call_log.db` 挂载持久化向量索引、断点快照与调用日志；`.dockerignore` 已排除 `.venv`、`key.env`、`tests` 及本地库文件。

---

## API 接口说明

| 方法 | 路径 | 鉴权 | 用途 |
|---|---|---|---|
| `GET` | `/health` | 公开 | 服务健康检查，返回 `{"status": "ok"}` |
| `POST` | `/chat` | 公开 | 多轮对话问答（按 `session_id` 维护上下文） |
| `GET` | `/history/{session_id}` | 公开 | 查询指定会话最近 `limit` 条历史消息（默认 `5`） |
| `POST` | `/analyze` | 公开 | Java 代码缺陷分析，返回严格约束的结构化 JSON |
| `POST` | `/agent` | `X-User-Token` | 只读文档问答 Agent（手写 ReAct 循环） |
| `POST` | `/agent/write` | `X-User-Token` | 写操作两阶段编排入口（LangGraph + 人工确认） |

完整契约、角色与 ACL、错误码与联调步骤见 [docs/接入指南.md](docs/接入指南.md)；浏览器里的接入示例见 `/demo/`（本地 `http://localhost:8000/demo/`）。

### 身份认证与角色权限

`/agent` 与 `/agent/write` 必须携带请求头 `X-User-Token: <token>`。Token 由 `service/auth.py` 签发，格式为：

```text
base64url(payload).HMAC-SHA256(AUTH_SECRET, payload)
```

- **不可伪造**：验签采用 `hmac.compare_digest` 恒定时间比对，且仅在验签通过后解析 JSON。用户角色与部门完全以服务端验签结果为准，不信任请求体传参。
- **角色分级**：
  - `user`：仅可使用只读工具（`search_kb`、`read_section`、`now`），调用 `/agent/write` 返回 `403`。
  - `editor`：只读工具全部可用；写工具仅限本部门可见块（`dept in chunk["acl"]`）：增删标签（`update_tag`）、修改正文或删除块（`update_chunk`）；修改块可见范围（`acl`）不可操作。
  - `admin`：全局读写权限，含修改块可见范围（`acl`）与删除块。

### `POST /analyze`（结构化输出与三层校验）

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
      "suggestion": "调用前校验 b == 0"
    }
  ]
}
```

通过 OpenAI `response_format`、Pydantic `Literal["高", "中", "低"]` 枚举校验与有限次自动重试保证输出可被下游程序直接消费；连续多次解析失败返回 `503`。

### `POST /agent/write`（两阶段人工确认）

第一阶段发起写请求（`confirm` 缺省为 `None`），图执行至 `confirm_node` 时挂起并预览变更 `diff`，磁盘文件（`kb_meta.json` / `kb.faiss` / `tags.json`）零修改：

```json
// Request
{"question": "给第 7 块打上 config 标签", "thread_id": "t-write-01", "idempotency_key": "<uuid>"}

// Response
{
  "status": "pending",
  "thread_id": "t-write-01",
  "diff": {"index": 7, "tag": "config", "action": "add", "before": [], "after": ["config"], "summary": "给第 7 块打上 config 标签"},
  "trace_id": "..."
}
```

第二阶段携带同一 `thread_id` 与三态确认值恢复执行：

```json
// Request
{"thread_id": "t-write-01", "confirm": true, "idempotency_key": "<同一个 uuid>"}

// Response
{"status": "done", "thread_id": "t-write-01", "answer": "..."}
```

- `confirm` 取值约定：`None`（首次发起并生成变更预览）、`true`（确认落盘并写入幂等表）、`false`（拒绝修改）。
- `status` 取值：`pending`（等待确认）、`done`（确认完成）、`rejected`（人工拒绝）、`no-confirm`（模型判定无需调用写工具直接回复）、`error`（无有效可恢复断点）。
- 写工具：`update_tag`（`action` 取 `add` / `remove`）；`update_chunk`（`text` 改正文、`text=""` 删除块、`acl` 改可见范围，`text` 与 `acl` 可同传）。二者统一走 `WRITE_TOOLS` 注册表（schema / propose / commit），确认前零落盘。
- `update_chunk` 落盘副作用：改正文只重算该块向量（单块重 embed）；改 `acl` 仅 admin；删除块会重排 `kb_meta.json` 块号、重建 `kb.faiss`、同步搬迁 `tags.json` 键。

### 统一错误响应

所有业务与模型异常均由全局异常处理器转为结构化 JSON：

| 异常类型 | HTTP 状态码 | 错误码 `code` |
|---|---|---|
| `RagError` | `400` | `EMPTY_DOC` / `UNSUPPORTED` |
| `ToolError` | `400` | `BAD_ARGS` / `UNKNOWN_TOOL` |
| `AuthError` | `401` | `AUTH_MISSING` / `AUTH_INVALID` |
| `ForbiddenError` | `403` | `FORBIDDEN_WRITE` |
| `LLMError` / `AnalysisError` / `EmbedError` | `503` | `LLM_ERROR` / `ANALYSIS_ERROR` / `EMBED_ERROR` |

---

## 服务层 RAG 能力

`service/rag_pipeline.py` 提供离线建库与在线带权限问答接口：

```python
from service import rag_pipeline

# 离线建库：解析 -> 切块 -> 页眉清洗 -> 向量化 -> FAISS + JSON 双文件落盘
rag_pipeline.ingest("README.md", "out_readme")

# 在线检索问答：按用户部门过滤并强制校验 [#块号] 引用依据
result = rag_pipeline.ask("服务如何启动", "out_readme", {"dept": "tech"})
```

- **检索防误答与引用溯源**：System Prompt 约束模型在句末标注 `[#块号]`，`cited_hits()` 对引用编号做真实性校验；若未提取到有效引用则强制降级返回 `"资料中没有相关内容"`，`make_snippet()` 从问题词尾倒序锚点截窗生成 `120` 字证据摘要。
- **Z-score 门禁**：`kb_store.estimate_stats()` 采样计算库内无关文档对的余弦均值与标准差，将绝对得分转为无量纲 Z-score，用于消除不同知识库绝对相似度水位的差异。

---

## 评测与可观测指标

`ai_call_log.db` 以 `trace_id` 为主键独立持久化每次 Agent 调用的 `question`、`role`、`dept`、`tools_used`、`steps`、`prompt_tokens`、`completion_tokens` 与 `latency_ms`。

`tests/eval_set.py` 包含 `30` 条分级评测用例（模糊检索 `8` 条、精确读节 `7` 条、通用问答与时间查询 `8` 条、写操作 `7` 条），运行 `tests/eval_run.py` 回表统计四项核心指标：

| 指标 | 计算口径 | 当前基线 |
|---|---|---|
| 工具调用准确率（严格） | `set(actual) == set(expect)` 占比 | **27/30 (90.0%)** |
| 工具调用准确率（包含式） | `set(expect) ⊆ set(actual)` 占比 | **29/30 (96.7%)** |
| 平均执行步数 | `sum(steps) / 30` | **1.70** |
| P95 延迟 | 升序第 28 个样本耗时 | **2114 ms** |
| 单次平均成本 | `(prompt × 1 + completion × 4) / 1e6 / 30`（按空闲价折算） | **0.001811 元** |

> 注：30 条样本量用于快速验证版本迭代之间的相对变化趋势，不作为高并发线上 SLA 承诺。**P95 在 30 个样本下波动明显**（同一系统多次测量落在 2.1–6.3 s），仅适合同版本间横向对比。

> 严格口径与包含式的差异来自模型检索后又读整节补上下文：这类行为按严格口径算偏差，按包含式算通过。

运行评测脚本：

```bash
.venv\Scripts\python.exe tests/eval_run.py
```

---

## 测试运行

```bash
.venv\Scripts\python.exe -m pytest tests/ -v
```

测试套件共 `44` 条自动化用例（覆盖写工具协议与 `update_chunk` 落盘、答案缓存在写操作 / 重建后版本失效、RAG 异常与 ACL 过滤、`/analyze` 结构化输出校验、工具参数守卫、ReAct 四层预算、写前中断不落盘、幂等键防重放、四类工具异常降级、Checkpoint 工厂切换及越权拦截）。其中 `test_checkpoint_factory.py` 包含 `2` 条依赖本地 Redis Stack 的用例，未启动 Redis 时自动跳过。其余探针与实验脚本用法见 [tests/README.md](tests/README.md)。

---

## 已知限制与演进方向

- **会话存储**：`/chat` 当前使用进程内存字典保存会话，多 Worker 部署或服务重启会丢失历史，后续可统一接入 Redis。
- **鉴权增强**：当前 HMAC Token 暂未包含 `exp` 过期时间与主动吊销机制，生产接入需替换为带过期校验的标准 JWT；`/agent/write` 二阶段 `resume()` 当前沿用 `start()` 存入 State 的用户上下文，尚未对确认人身份二次鉴权。
- **RAG 过滤边界与接口暴露**：FAISS `IndexFlatIP` 采用 `k × factor` 宽召回 + 后过滤，可见块占比低于 `30%` 时存在漏召回概率，部门数较多或需复杂元数据过滤时应迁移至原生支持 Metadata Filter 的向量数据库（如 pgvector / Milvus / Qdrant）；`rag_pipeline` 目前仅作为服务层能力暴露，暂未挂载独立 HTTP 上传/问答端点。
- **状态库运维与幂等生命周期**：`idempotency` 表目前固定使用 SQLite 且暂无定时清理；SQLite 侧 Checkpoint 清理需显式调用 `service/ttl.py` 的 `cleanup()`（尚未挂载后台定时任务）；`start()` 复用已存在 `thread_id` 时暂未做冲突拦截。
- **答案缓存边界**：缓存键为规范化问题的精确哈希，语义相同但措辞不同的问题不会命中；`kb:version` 递增后旧键不再被读取，但仍在 Redis 中留存至 TTL 到期；写盘完成与 `INCR` 之间存在毫秒级窗口；仅 `/agent` 接入缓存，`/chat` 与 `/agent/write` 不缓存。
- **写操作编排边界**：`confirm_node` 按单轮至多一个写工具调用处理，同一条 assistant 消息包含多个 `tool_calls` 时仅处理首个；单次写请求只返回一个 `diff`。
