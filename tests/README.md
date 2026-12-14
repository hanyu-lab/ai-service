# tests/ 脚本说明

这个目录放两类东西：**实验脚本**（跑给人看输出）和 **pytest 用例**（跑给机器判断对错）。另外有几个履约用的探针，专门验证某个机制真的成立（跨进程、容器重启、越权拦截）。

## 跑法

**实验脚本 / 探针**：项目根目录、venv 已激活时

```bash
.venv\Scripts\python.exe tests\<脚本名>.py
```

**pytest**：

```bash
.venv\Scripts\python -m pytest tests/ -v
```

⚠️ `service` 在 `pyproject.toml` 的 `packages` 里，所以 `tests/` 里的脚本 import `service.*` 不用补路径。反过来不行——`tests` 不在 `packages`，`service` 不能 import `tests` 里的任何东西。

**pytest 文件名必须 `test_*.py`、函数名必须 `test_*`**，否则静默不收集（显示 `collected 0 items`，不报错）。这是最容易把"没测"当成"测过了"的地方。

## 脚本清单

### 检索与切块

| 脚本 | 做什么 | 输出 / 注意 | 依赖 |
|---|---|---|---|
| `rag_probe.py` | 对比实验：裸问 vs 把整份 README 拼进 prompt | 裸问会答「无法访问代码库」；整份塞进去 prompt 从 28 token 涨到约 1900（≈68 倍），说明这条路不可扩展 | `service.llm_client` |
| `chunk_probe.py` | 按字符切块 + overlap，三组参数、三个边界、两条自检 | 步长 = `chunk_size - overlap`；`overlap >= chunk_size` 抛 `ValueError` | `service.text_splitter` |
| `chunk_md.py` | 按 `##` / `###` 切块 | 当前 README（20815 字符）切出约 40 块，`ingest` 再过滤不足 20 字符的空块后用 38 块；首块收第一个 `##` 之前的内容，标题抽出成 `title` | `service.text_splitter` |
| `pdf_probe.py` | `pypdf` 抽 PDF 文本，喂给 `split_text` | 默认读 `tests/samples/readme.pdf`；要看自己的 PDF 就把路径当参数传 | `pypdf`、`service.text_splitter` |
| `format_compare.py` | 同一份内容存 md / txt / pdf / docx，各 `load()` + `split_by_heading()` | 比块数和首尾边界；pdf 会带页脚（`file:///...` 那行），其余格式不带 | `service.text_splitter`、`service.document_loader` |
| `retrieval_probe.py` | 关键词检索对照，证明字面匹配的天花板 | 写的是 `uvicorn app.main:app`，问「怎么把服务跑起来」用「跑起来」去匹配 → **0 命中** | `service.text_splitter` |

### 向量与嵌入

| 脚本 | 做什么 | 输出 / 注意 | 依赖 |
|---|---|---|---|
| `embed_probe.py` | 余弦相似度 + 四组文本对 | 「苹果手机 vs 苹果一斤」字面像、意思不同，分数反而高——字面相似不等于语义相似；带 `__main__` 守卫 | `service.embed_client`、`numpy` |
| `semantic_search.py` | 向量检索最小内核：问题 + 标题一次批处理转向量，余弦降序取 top3 | 同一个「怎么把服务跑起来」，关键词法 0 命中，「三、启动」向量排第一（0.6381） | `service.text_splitter`、`embed_client` |
| `knowledge_base.py` | 知识库主体：切块 → 一次 embed → 归一化 → `IndexFlatIP` 入库 → 双文件存盘 → 读回 → 查 top3 | 证明「向量和原文分开存」可行：`.faiss` 只存数字，原文在 `.json` | `service.text_splitter`、`embed_client`、`numpy`、`faiss` |
| `kb_store_probe.py` | 服务层验证：README → `load()` → 切块 → 补元数据 → `build()` → `load()` → `search()` 串一遍 | 第一次「新建」、第二次「读回」——`load()` 不调 embed，省一次 API | `service.kb_store`、`service.document_loader` |

### 权限过滤

| 脚本 | 做什么 | 输出 / 注意 | 依赖 |
|---|---|---|---|
| `acl_demo.py` | 建一个 4 来源 / 20 块的验证库，主题故意跨部门交叉 | 产物 `out_acl_demo/`。`acl_matrix.py` 和 `acl_split.py` 依赖它，**跑之前先跑这个建库** | `service.rag_pipeline` |
| `acl_matrix.py` | 四身份 × 四文档，16 格挑 8 格，每个身份的「能答」和「应拦」各验一次 | 只验「拦得住」不验「放得通」的话，一个全拦死的实现也能通过；所以要成对验 | `service.rag_pipeline`；依赖 `out_acl_demo/` |
| `acl_split.py` | 宽召回后过滤 vs 按部门分库，哪个好 | 分库不改变排序（top1 差 ≤0.001），只改变「能不能被看到」；产物 `out_tech/` `out_hr/` `out_finance/` | `service.kb_store`、`service.embed_client` |
| `acl_narrow.py` | 可见占比 → 「拿不满 k 条」的概率，每档 500 种随机权限配置 | `10%→100%`｜`15%→62.3%`｜`20%→25.6%`｜`30%→1.2%`｜`50%→0%` ⇒ 可见占比低于 30% 就会频繁取不满 k 条 | `service.embed_client`、`numpy` |

### RAG 链路

| 脚本 | 做什么 | 输出 / 注意 | 依赖 |
|---|---|---|---|
| `rag_chain.py` | `retrieve(question, k)` 接 `kb_store.search`，`ask()` 拼 prompt → `chat()` → `{answer, sources}` | 库里明确没有的问题（「明天天气怎么样」）答「资料中没有相关内容」，不编造 | `service.kb_store`、`service.llm_client` |
| `rag_demo.py` | 手工看 `ask()` 的完整输出：答案 + 来源列表，`★` 标出真正被引用的块 | 跑一次花一次 chat；改文件顶部三行换库和问题 | `service.rag_pipeline` |

### Agent 与 checkpoint

| 脚本 | 做什么 | 输出 / 注意 | 依赖 |
|---|---|---|---|
| `agent_graph.py` | 图版 Agent 的参考实现（`AgentState` / 各节点 / `build_graph`），被 `test_agent_graph.py` 通过 `sys.path` 引入 | 带 `__main__` 守卫，import 时不会自己跑一次 API | `langgraph`、`service.tools` |
| `checkpoint_probe.py` | 最小落盘探针：`SqliteSaver` + `get_state()` 读 `values` / `next` / `checkpoint_id` | 两次进程读到同一个 `checkpoint_id`、`next` 都是 `('confirm',)` ⇒ 状态确实从磁盘读回；带 `read` 参数时只读不 invoke | `langgraph.checkpoint.sqlite`、`service.agent_graph` |
| `resume_across_process.py` | 跨进程恢复：`start` 停在 interrupt，**另起一个 Python 进程**跑 `confirm` 续上 | 后端由 `CHECKPOINT_BACKEND` 决定；换错 `thread_id` 接不上 | `service.agent_graph` |
| `redis_restart_probe.py` | Redis 后端：停在 pending → `docker restart` → 新进程 confirm | 必须 `-v ...:/data` + `--appendonly yes`，否则重启后 `DBSIZE=0`、数据全丢 | `service.agent_graph`、Docker `redis-stack` |
| `idempotency_probe.py` | 幂等三场景手验：同 key 两次 / 换 key，看 `tags.get_write_count()` 的增量 | `tags.set` 天然幂等，**同 key 两次 md5 一样，光看 md5 验不出来**，必须看执行次数 | `service.agent_graph`、`service.tags` |

⚠️ **跨进程验证必须真的分两次启动 Python。** 同进程内 `MemorySaver` 也能「恢复」，因为状态一直在内存里——只有换进程才能证明真的落盘了。

### 鉴权与权限

| 脚本 | 做什么 | 输出 / 注意 | 依赖 |
|---|---|---|---|
| `token_probe.py` | 用 `sign_token` 生成三个假用户 token：普通用户 / 编辑 / 系统管理员 | 输出 `NORMAL_TOKEN=` / `EDITOR_TOKEN=` / `ADMIN_TOKEN=`，供 curl 或 `TestClient` 用 `X-User-Token` 带 | `service.auth` |
| `perm_probe.py` | 四组越权走 HTTP 全链路：editor 本部门写 / editor 跨部门写 / admin 跨部门写 / user 被路由门挡 | 跨部门那组需要目标块 `acl` 不含调用者部门；结果期望 `pending→done` / `no-confirm` 且 `tags.json` md5 不变 / `pending→done` / `403` | `app.main`、`service.auth` |

### 评测

| 脚本 | 做什么 | 输出 / 注意 | 依赖 |
|---|---|---|---|
| `eval_set.py` | 30 条评测问题集：模糊检索 8 / 精确读节 7 / 不需工具 8（`now` 4 + `[]` 4）/ 写操作 7 | 纯数据，被 `eval_run.py` import；每条带 `expect_tools` 和 `note` | 无 |
| `eval_run.py` | 跑 30 条算四个指标：工具调用准确率 / 平均步数 / P95 延迟 / 单次成本 | **会真调 30 次模型，约 0.06 元**，改一次跑一次。口径见根 README「八、评测与指标」 | `service.agent`、`service.agent_graph`、`service.ai_call_log` |

### pytest

| 文件 | 条数 | 盯什么 |
|---|---|---|
| `test_pipeline.py` | 4 | 空文件 → `RagError("EMPTY_DOC")`、`.xyz` → `UNSUPPORTED`、越权返回空而不是 500、acl 过滤双向（不泄露 + 不误杀共享块） |
| `test_guard.py` | 4 | `/analyze` 的 `Literal` 校验 + 三种重试（空内容、坏 JSON、非法字段） |
| `test_tools.py` | 4 | `execute` 三道闸：缺必填、类型错、多传键、工具名不存在 |
| `test_agent.py` | 3 | 手写循环：坏参数时工具不被调、撞 `MAX_STEPS`、`search_kb` 按 dept 过滤 |
| `test_agent_graph.py` | 1 | 只 `start` 不确认时 `tags.json` 一个字节没动 |
| `test_idempotency.py` | 2 | 同 key 不重复写、换 key 会再写 |
| `test_fail_modes.py` | 4 | 工具抛非 `ToolError` / 超时 / 工具名不存在 / 坏 JSON，四种都不崩 |
| `test_checkpoint_factory.py` | 3 | 默认后端是 `SqliteSaver`、Redis 后端是 `RedisSaver`、`setup()` 建两个索引（Redis 没起时后两条自动 skip） |
| `test_auth.py` | 1 | editor 写别的部门的块：不进 `pending`、`tags.json` 根本没生成 |

合计 26 条。

## 存盘产物

| 路径 | 装什么 | 大小 |
|---|---|---|
| `out_readme/` | 当前 README 的向量库：**38 块**（0 = 开头，1 = 目录结构，…，37 = 已知限制） | `kb.faiss` 155693 B = 38×1024×4+45；`kb_meta.json` 36492 B |
| `out_readme/tags.json` | 块标签：`{"7": ["config"]}`，块号存成字符串 | 随标签增长 |
| `out_acl_demo/` | `acl_demo.py` 的产物（4 来源 / 20 块），`acl_matrix` / `acl_split` 依赖它 | 需先跑 `acl_demo.py` 重建 |
| `out_tech/` `out_hr/` `out_finance/` | `acl_split.py` 的分库产物（各 10 块） | 需先跑 `acl_split.py` |
| `agent_graph.mmd` | `app.get_graph().draw_mermaid()` 生成的图定义。`-->` 实线＝`add_edge`，`-.->` 虚线＝条件边 | ~700 B |

`.faiss` 和 `.json` 为什么必须分开：向量文件里**一个字符都没存**，只存 1024 维 float32；`source` / `page` / `index` / `acl` 全在 json 里。拿 `open('out_readme/kb.faiss','rb').read().count(b'README')` 去数，结果是 `0`。

两份靠行号对齐：FAISS 只存数字，`search` 返回的 `I` 是行号，原文要按同一个下标去 json 里取。

## 被 service 层复用的函数

| 函数 | 位置 | 形状 |
|---|---|---|
| `split_text(text, chunk_size, overlap)` | `service/text_splitter.py` | `list[str]`，步长 = `chunk_size - overlap` |
| `split_by_heading(text)` | `service/text_splitter.py` | `list[dict]`，每块 `{"title", "content"}`；最外层 `#` 不单独成章节；没有 `##` 行时只产出 1 块 |
| `cosine_similarity(a, b)` | `embed_probe.py` | `float`，`np.dot / (norm(a) * norm(b))` |
| `load(path)` | `service/document_loader.py` | `str`，按后缀分派 txt / md / pdf / docx，未知后缀抛 `ValueError` |
| `load_pages(path)` | `service/document_loader.py` | `list[tuple[int, str]]`，pdf 逐页返回、其它格式返回 `[(1, 全文)]`；页号 **1-based**，扫描页兜成 `""` |
| `embed(texts)` | `service/embed_client.py` | `list[list[float]]`，一次请求批处理多条，每条 1024 维；异常转 `EmbedError` |
| `detect_boilerplate(chunks, threshold=0.5, max_len=40)` | `service/cleaner.py` | `list[str]`，返回归一化后的噪声模式。判据是「出现在超过 50% 的块里」，数字先抹成 `#` 再统计；超过 40 字的行不参与 |
| `strip_boilerplate(chunks, patterns)` | `service/cleaner.py` | `int`，返回删掉的行数，**原地改 `c["text"]`**。删除时用同一套 `re.sub(r"\d+", "#", ...)` 归一化，否则具体页码匹配不上归一化后的模式 |

`chunk_probe.py` / `chunk_md.py` / `embed_probe.py` 有 `__main__` 守卫，被 import 时不会跑自己的验证输出。

## 两条使用上的约定

**`eval_run.py` 会真调模型。** 30 条约 0.06 元（空闲价），改一次跑一次，别反复跑刷数据。

**Redis 容器必须持久化。** `docker run` 或 compose 里少了 `-v ...:/data` + `--appendonly yes`，`docker restart` 之后 `DBSIZE=0`，所有 checkpoint 消失，`redis_restart_probe.py` 会失败。
