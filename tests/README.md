# tests/ 测试与验证说明

本目录包含自动化单元测试（`pytest`）、指标评测脚本、机制验证探针以及切块/检索评估脚本。

## 一、运行约定

1. 建议在项目根目录激活虚拟环境并完成可编辑安装（`pip install -e .`），以确保脚本可直接 `import service.*`、`config.*`。
2. `pytest` 仅收集符合 `test_*.py` 命名且测试函数以 `test_*` 开头的用例。

---

## 二、测试与脚本清单

### 1. pytest 自动化测试套件（44 条，未启动 Redis 时跳过 2 条）

```bash
.venv\Scripts\python.exe -m pytest tests/ -v
```

绝大多数用例通过 `monkeypatch` 与 `tmp_path` 隔离外部模型 API 与文件系统离线运行；`test_checkpoint_factory.py` 中涉及 Redis 的 `2` 条用例在本地未启动 Redis Stack 时会自动 skip。

| 文件 | 用例数 | 覆盖范围 |
|---|---|---|
| `test_pipeline.py` | 4 | 空文件（`EMPTY_DOC`）、不支持后缀（`UNSUPPORTED`）、未知部门返回空、ACL 双向过滤 |
| `test_guard.py` | 4 | `/analyze` 的 `Literal` 枚举拦截及空输出/坏 JSON/非法字段三类重试 |
| `test_tools.py` | 4 | `execute()` 必填项缺失、参数类型错误、多余参数与未知工具拦截 |
| `test_agent.py` | 3 | ReAct 坏参数不触发调用、达最大步数终止、`search_kb` 部门过滤透传 |
| `test_agent_graph.py` | 1 | `start()` 未确认前不触发磁盘写入（`tags.json` 零改动） |
| `test_idempotency.py` | 2 | 同 `idempotency_key` 幂等跳过重复写入、换 key 正常执行 |
| `test_fail_modes.py` | 4 | 工具非预期异常、超时熔断、未知工具名、非法 JSON 参数降级处理 |
| `test_checkpoint_factory.py` | 3 | 默认 SQLite 后端、`CHECKPOINT_BACKEND=redis` 切换与 RediSearch 索引初始化 |
| `test_auth.py` | 7 | Token 签发/验签、401 拦截、角色边界、`user` 禁写、`editor` 本部门可写与跨部门拦截 |
| `test_update_chunk.py` | 9 | `update_chunk` 参数组合与字段级权限、改正文单块重 embed、只改 `acl` 不碰向量、真删同步重排 meta / faiss / tags |
| `test_answer_cache.py` | 3 | 内存假 Redis：收回 `acl` 后版本递增使同问题缓存 miss；Redis 异常时 `bump_kb_version` 降级返回 `None`；`ingest()` 建库后版本递增 |

### 2. 评测集与四指标统计

```bash
.venv\Scripts\python.exe tests/eval_run.py
```

- `eval_set.py`：包含 `30` 条评测问题（模糊检索 `8`、精确读节 `7`、通用问答与时间查询 `8`、写操作 `7`）。
- `eval_run.py`：调用 `agent.run` 与 `agent_graph.start`，按 `trace_id` 关联 `ai_call_log.db`，输出工具调用准确率（严格口径与包含式口径）、平均步数、P95 延迟与单次平均成本。（需配置有效 `key.env`，会发起真实模型调用。）

### 3. 机制验证探针

用于验证单进程内难以复现的跨进程、持久化与鉴权链路：

| 脚本 | 验证目标 | 说明 |
|---|---|---|
| `checkpoint_probe.py` | SQLite Checkpoint 落盘与 `get_state()` 读取 | 支持传入 `read` 只读检查 `checkpoint_id` 与 `next` |
| `resume_across_process.py` | 跨进程中断恢复（`start` / `confirm`） | 需分两次独立启动 Python 进程；支持 `CHECKPOINT_BACKEND` 切换后端 |
| `redis_restart_probe.py` | Redis Stack 容器重启后状态保留 | 需开启 AOF 与命名卷挂载 |
| `idempotency_probe.py` | 幂等键防重放计数验证 | 验证同 key 复用与换 key 增量写入 |
| `token_probe.py` | HMAC-SHA256 Token 签发与验签 | 生成不同角色测试 Token 验证 `401` / `403` |
| `perm_probe.py` | 工具级与块级越权拦截 | 验证越权请求在 `confirm_node` 算 diff 前拒绝 |

### 4. 切块与检索评估脚本

| 脚本 | 用途 | 外部依赖 |
|---|---|---|
| `chunk_probe.py` / `chunk_md.py` | 定长滑窗切块与按 `##` 标题切块边界对比 | 无 |
| `pdf_probe.py` / `format_compare.py` | PDF 分页抽取及 `txt/md/pdf/docx` 四格式切分对比 | `pypdf` / `python-docx` |
| `kb_store_probe.py` | 文档入库建索引、磁盘加载与检索端到端验证 | Embedding API |
| `retrieval_probe.py` | 关键词匹配检索对照 | 无 |
| `embed_probe.py` / `semantic_search.py` | 余弦相似度度量与语义向量排序验证 | Embedding API |
| `knowledge_base.py` / `rag_chain.py` / `rag_demo.py` | RAG 完整检索链与带来源引用输出验证 | Embedding + LLM API |
| `rag_probe.py` | 裸问与塞入全量上下文 token 对比 | LLM API |
| `acl_demo.py` / `acl_matrix.py` | 多部门测试库构建与权限矩阵隔离验证 | Embedding + LLM API |
| `acl_split.py` / `acl_narrow.py` | 宽召回后过滤 vs 分库对比，及 500 轮随机权限矩阵漏召回概率模拟 | Embedding API |
| `agent_graph.py` / `agent_loop.py` / `fc_loop.py` | 状态图导出、ReAct 原型与原生 Function Calling 验证 | LLM API |
| `test_guard.py` | `/analyze` 结构化校验与异常重试独立脚本 | 离线 mock + 1 条校验 |

---

## 三、目录内附属文件说明

- `tests/samples/`：多格式样本文件（`readme.txt` / `readme.pdf` / `readme.docx`），供离线格式对比与自动化测试读取。
- `tests/agent_graph.mmd` & `tests/architecture.mmd`：由工作流定义导出的 Mermaid 流程图源码。
- `tests/knowledge_base.faiss` / `tests/knowledge_base.json` / `tests/out_dir/`：离线脚本示例索引产物。
