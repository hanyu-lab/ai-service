# tests/ 脚本说明

跑法：项目根目录、venv 已激活时 `python tests/<脚本名>.py`。
**例外**：`test_pipeline.py` 是 pytest 用例，跑法 `.venv\Scripts\python -m pytest tests/test_pipeline.py -v`，`-v` 逐条列名字，不加只给一行 `4 passed`。
⚠️ 用 `python -c` 从项目根跑时，`tests/` 下的模块不在可编辑安装的那 6 个包里，要先补 `sys.path` 才能 import。反过来是通的：`tests/` 里的脚本 import `service.*` 不需要补路径（`service` 在 `pyproject.toml` 的 `packages` 里）。
下面「实测结果」都是本机跑出来的数，跨请求会有 ±0.002 的浮点波动，看前两位小数和排序就够。

## 脚本清单

| 脚本 | 做什么 | 实测结果 | 依赖 |
|---|---|---|---|
| `test_guard.py` | 验证 `/analyze` 两道防线：`Literal` 拦非法 severity、空内容 / 坏 JSON / 非法字段重试 | 4 个场景全过 | `service.analyzer`、`service.llm_client` |
| `rag_probe.py` | RAG 对比实验：裸问 vs 把 README 全文拼进 prompt | 裸问答「无法访问代码库」；塞全文当时列出 8 条路由；`prompt` 28 → 1906（约 68 倍） | `service.llm_client` |
| `chunk_probe.py` | 按字符切块 + overlap，三组参数、三个边界、两条自检（函数本体已于 11-19 搬到 `service/text_splitter.py`） | 11-12 旧版 README（4182 字符）→ `(500,0)=9`、`(500,100)=11`、`(200,50)=28` 块 | `service.text_splitter` |
| `chunk_md.py` | 按 `##` / `###` 切块（函数本体已搬到 `service/text_splitter.py`） | 11-14 修好开头覆盖后 **13 块**（按 11-24 之前那版 README；现版已扩到 18 块），首块「（开头）」186 字符含项目简介；content 合计 5055，原文 5177，差 122 是 13 行标题被抽成 `title` | `service.text_splitter` |
| `pdf_probe.py` | pypdf 抽本地 PDF 文本，喂给 `split_text` | 261 页 / 全文 28403 字符 / `(500,100)` 切出 72 块 | `pypdf`、`service.text_splitter` |
| `retrieval_probe.py` | 关键词检索对照：问题1「启动命令是什么」、问题2「怎么把服务跑起来」 | 问题1 命中字符块 4 / 标题块 5；问题2 **0 命中** | `service.text_splitter` |
| `embed_probe.py` | 余弦相似度 + 四组文本对；提供 `cosine_similarity`（带 `__main__` 守卫） | `0.6339 / 0.5044 / 1.0 / 0.8402`；「苹果手机 vs 苹果一斤」字面像、意思不同反而最高 | `service.embed_client`、`numpy` |
| `semantic_search.py` | 向量检索最小内核：问题 + 10 个标题一次批处理转向量，余弦降序取 top3 | 「三、启动」**0.6381 排第一**（同一问题关键词法 0 命中）；全塞正文时只排第 8 | `service.text_splitter`、`embed_client`、`embed_probe` |
| `faiss_probe.py`（已移除） | A 块曾用于零消耗验证 `IndexFlatL2` / `xb[:1]` 自查 / 存盘读回 | 15:13 实测：`D` 升序 `[0.3026, 0.3210, 0.3945]`（L2 越小越像）、自查 top1=0 / D=0.0、读回 `ntotal=100` 且结果一致；文件现已不在项目里，记录见 `memory/2026-11-14.md` | — |
| `knowledge_base.py` | W10 任务4 主体：13 块 `title+content` 一次 embed → 归一化 → `IndexFlatIP` 入库 → 双文件存盘 → 读回 → 查询 top3 → 按行号取回原文 | `(13, 1024) 13 1.0`；`读回 13 13`；问「怎么把服务跑起来」top3 = `[0,10,1]`，问「这个服务怎么开起来」top3 = `[3,1,0]` | `service.text_splitter`、`embed_client`、`numpy`、`faiss`、`json` |
| `rag_chain.py` | RAG 链路总装：`retrieve(question, k)` 接 `kb_store.search`，`ask(question)` 拼 prompt → `chat()` → `{answer, sources}` | 问「怎么把服务跑起来」top3 `0.5656 / 0.5368 / 0.5221`；k=13 时「三、启动」排 11/13（0.4567）；问「明天天气怎么样」答「资料中没有相关内容」 | `service.kb_store`、`service.llm_client` |
| `kb_store_probe.py` | 服务层验证：README → `load()` → `split_by_heading()` → 补元数据 → `build()` → `load()` → `search()` 串一遍 | 首跑 `新建 13 13`，再跑 `读回 13 13`（第二次零 API）；检索 `0.5656 （开头）` | `service.text_splitter`、`service.document_loader`、`service.kb_store` |
| `format_compare.py` | 四格式对照：同一份 README 存 md / txt / pdf / docx，各 `load()` + `split_by_heading()`，比块数与首尾边界 | 四份**都 13 块**；pdf 的 4 个页脚落进 二、配置 key / POST /analyze / 五、日志 / 已知限制，末块尾部带 `2026/11/17 12:56 file:///...4/4` | `service.text_splitter`、`service.document_loader` |
| `acl_demo.py` | 块级 acl 验证库：4 个来源 / 20 块，主题故意交叉。不用 README + 操作手册是因为那两个来源没有「同一主题、不同部门」的对照，测出来只能证明「hr 看不到整本手册」 | 产物 `out_acl_demo/`（**12-05 已删，重跑要先建库**）；三身份各能看「公司 + 本部门」共 10 块，实筛 **tech 10 / finance 9 / hr 6** ⇒ hr 有 4 块有权却压根没进候选池 | `service.rag_pipeline`、`service.kb_store` |
| `acl_matrix.py` | 四身份 × 四文档矩阵验证，16 格挑 8 格，每个身份的「能答」和「应拦」各至少一次（只验「拦得住」不验「放得通」，一个全拦死的实现也能通过） | **8/8 全通**（11-23）。⚠️ 依赖 `out_acl_demo/`，该目录 12-05 已删，直接跑会失败 —— 先跑 `acl_demo.py` 重建 | `service.rag_pipeline`；依赖 `out_acl_demo/` |
| `acl_split.py` | 分库值不值：宽召回 + 后过滤 vs 按部门分库。必须把 `search` 三步拆开报，因为它最后一步 `return results[:k]` 会把中间数全盖住 | 9 格对比，分库与否 **top1 差 ≤0.001** ⇒ 分库不改变排序、只改变「能不能被看到」；产物 `out_tech/` `out_hr/` `out_finance/`（各 10 块） | `service.kb_store`、`service.embed_client` |
| `acl_narrow.py` | 可见占比 → 「拿不满 k 条」的概率。每档 500 种随机权限配置；不建库、不调模型，只 embed 5 次 | `10%→100%`｜`15%→62.3%`｜`20%→25.6%`｜`30%→1.2%`｜`50%→0%` ⇒ **安全线 30%**，20% 只是期望刚好够 | `service.embed_client`、`numpy` |
| `test_pipeline.py` | **pytest 用例**（跑法见上，不是 `python tests/xxx.py`）：空文件 / 不支持格式 / 越权返回空 / acl 过滤双向 | **4 passed in 2.50s**；`monkeypatch` 替换 `kb_store.embed` 不联网、`tmp_path` 每例一个临时库 | `pytest`、`service.rag_pipeline`、`service.kb_store` |
| `rag_demo.py` | 手工看 `ask()` 的完整输出：答案 + 来源列表，`★` 标出真正被引用的块。原 `service/rag_pipeline.py` 里的 `print_result`，0 调用点，11-24 搬到这里（服务层不 print） | 跑一次花一次 chat；改文件顶部三行换库和问题 | `service.rag_pipeline` |
| `agent_graph.py` | 图版 Agent：`AgentState` / `llm_node` / `tool_node` / `confirm_node` / `should_continue` / `build_graph`，被 `test_agent_graph.py` 通过 `sys.path` 引入 | 带 `__main__` 守卫（原来顶格执行，会一 import 就跑一次 API） | `langgraph`、`service.tools`、`service.llm_client` |
| `checkpoint_probe.py` | 最小落盘探针：`SqliteSaver` + `get_state()` 读 `values` / `next` / `checkpoint_id`。带 `read` 参数时**只读不 invoke** | 两次进程 `checkpoint_id` 完全一样（`1f1eebe0-…`）、`next` 都是 `('confirm',)` ⇒ 状态从磁盘读回 | `langgraph.checkpoint.sqlite`、`service.agent_graph` |
| `resume_across_process.py` | 跨进程恢复：`start` 起一次停在 interrupt，**另开进程**跑 `confirm` 续上；后端由 `CHECKPOINT_BACKEND` 决定 | sqlite：`start` → `pending`；新进程 `confirm` → `done` + `tags.get(7)==['config']`；换错 `thread_id` → 接不上。Redis：`c1` 同样跑通 | `service.agent_graph` |
| `redis_restart_probe.py` | Redis 后端的容器重启验证：`c2` 停在 pending → `docker restart` → 新进程 confirm | 重启前 `c2` 14 键 / `DBSIZE=17`；挂 volume + AOF 重启后键和 `checkpoint_latest:c2` 都在；confirm → `done` + `tags[8]==['redis-restart']`。⚠️ 不挂 `/data`、不开 AOF 时重启后 `DBSIZE=0` | `service.agent_graph`、Docker `redis-stack` |
| `token_probe.py` | 用 `sign_token` 生成三个假用户 token：普通用户 / 编辑 / 系统管理员 | 输出 `NORMAL_TOKEN=...`、`EDITOR_TOKEN=...`、`ADMIN_TOKEN=...`；后续 curl 或 `TestClient` 用 `X-User-Token` 带 | `service.auth` |
| `perm_probe.py` | 四组越权验证走 HTTP 全链路：editor 本部门写 / editor 跨部门写 / admin 跨部门写 / user 被路由门挡 | 第 7 块 `acl` 临时改成 `["finance"]` 才有跨部门靶子；结果 `pending→done` / `no-confirm` 且 md5 不变 / `pending→done` / `403` | `app.main`、`service.auth` |
| `eval_set.py` | 30 条评测问题集：A 模糊检索 8 / B 精确读节 7 / C 不需工具 8（`now` 4 + `[]` 4）/ D 写操作 7。每条带 `expect_tools` 和 `note` | 不是脚本，被 `eval_run.py` import | 无（纯数据） |
| `eval_run.py` | 跑 30 条评测算四个指标：准确率 / 平均步数 / P95 / 单次成本。A/B/C 走 `agent.run`，D 走 `agent_graph.start`（判 `pending` + 块号） | **27/30 = 90%**（严格）、30/30（包含式）｜步数 1.80｜P95 3400ms｜0.001985 元/次；30 条约 0.06 元 | `service.agent`、`service.agent_graph`、`service.ai_call_log` |
| `idempotency_probe.py` | 幂等三场景手验：同 key 两次 / 换 key，看 `tags.get_write_count()` 的增量 | 计数 `0→1→1→2`，块 8 命中幂等后仍是 `[]` | `service.agent_graph`、`service.tags` |
| `test_checkpoint_factory.py` | **pytest**：默认后端返回 `SqliteSaver`、Redis 后端返回 `RedisSaver`、`setup()` 建两个索引 | **3 passed**；Redis 没起时后两条自动 skip，不影响第一条 | `pytest`、`service.checkpoint_factory`、`redis` |
| `test_agent_graph.py` | **pytest**：只调 `start()` 不确认，断言 `tags.json` 一个字节没动 | 1 passed | `pytest`、`service.agent_graph` |
| `test_idempotency.py` | **pytest**：同 key 不重复写（1→1）、换 key 会再写（1→2） | 2 passed；`tmp_path` 隔离临时库 + `monkeypatch` 换 `idempotency.conn` | `pytest`、`service.idempotency`、`service.tags` |
| `test_fail_modes.py` | **pytest**：工具抛非 `ToolError` / 超时 / 工具名不存在 / 坏 JSON，四种都不崩 | 4 passed；前两条要假工具（要进 `TOOLS` **和** `SCHEMA_BY_NAME`），后两条不要 | `pytest`、`service.agent_graph`、`service.tools` |

## 存盘产物（不是脚本）

| 文件 | 装什么 | 大小 |
|---|---|---|
| `knowledge_base.faiss` | 13 行归一化向量 + 索引结构（二进制） | 53293 B |
| `knowledge_base.json` | 13 个块的标题、正文、顺序（文本） | 8564 B |
| `out_dir/kb.faiss` | `kb_store.build()` 写出的向量库，13 行归一化向量 + 索引头 | 53293 B |
| `out_dir/kb_meta.json` | 同一次 build 写出的块 + 元数据：`text` / `source` / `page` / `index` | 9022 B |
| `out_readme/` | **38 块，12-14 按 20657 字符的 README 重建**。重建前是 13 块（11-24 前那版），落后三天文档——工具级权限、评测指标、Docker 部署全都检索不到；`dropped: 2` 是清洗后不足 20 字符的空块 | `kb.faiss` 155693 = 38×1024×4+45；`kb_meta.json` 36492 B |
| `out_pdf/`（12-05 已删） | 261 页操作手册的库（按页切 272 块，`page` 1~261 全有值）。删是因为它是 W10 的实验产物、能重建，占 912K | — |
| `out_acl_demo/`（12-05 已删） | `acl_demo.py` 的产物（4 来源 / 20 块）。删同理，W12 实验已完成 | — |
| `agent_graph.mmd` | `app.get_graph().draw_mermaid()` 生成的图定义（纯文本）。`-->` 实线＝`add_edge`，`-.->` 虚线＝条件边 | ~700 B |

两个 `.faiss` 大小完全一样不是巧合：`13 × 1024 × 4 字节 = 53248`，加 45 字节文件头正好 53293。换句话说向量文件里**一个字符都没存**，`source` / `page` / `index` 全在 json 里 —— 拿 `open('out_dir/kb.faiss','rb').read().count(b'README')` 去数，结果是 `0`。json 比 W10 那份大 458 字节，就是多出来的三个字段。

两份靠行号对齐：FAISS 只存数字，`search` 返回的 `I` 是行号，原文要按同一个下标去 json 里取。两个文件都在且非空时，脚本直接读回，不再重新 embed。

## 被其它脚本复用的函数

| 函数 | 位置 | 形状 |
|---|---|---|
| `split_text(text, chunk_size, overlap)` | `service/text_splitter.py`（不在 tests/） | `list[str]`，步长 = `chunk_size - overlap`；`overlap >= chunk_size` 抛 `ValueError` |
| `split_by_heading(text)` | `service/text_splitter.py`（不在 tests/） | `list[dict]`，每块 `{"title", "content"}`；首块「（开头）」收第一个 `##` 之前的内容，最外层 `#` 不单独成章节；文本里没有 `##` 行时只产出 1 块 |
| `cosine_similarity(a, b)` | `embed_probe.py` | `float`，`np.dot / (norm(a) * norm(b))` |
| `load(path)` | `service/document_loader.py`（不在 tests/） | `str`，按后缀分派 txt / md / pdf / docx，未知后缀抛 `ValueError`；实测 `md/txt 5177 · pdf 5407 · docx 5122` —— 这组数是 11-17 那版样本的，`tests/samples/` 里三份仍是旧拷贝；根 `README.md` 已于 11-24 扩写到 **8421** 字符 |
| `load_pages(path)` | `service/document_loader.py`（不在 tests/） | `list[tuple[int, str]]`，pdf 逐页返回、其它格式返回 `[(1, 全文)]`；页号 **1-based**，扫描页兜成 `""`；实测 `readme.pdf → 4 页`、真手册 `→ 261 页 / 页号 1~261` |
| `embed(texts)` | `service/embed_client.py`（不在 tests/） | `list[list[float]]`，一次请求批处理多条，每条 1024 维；异常转 `EmbedError` |
| `detect_boilerplate(chunks, threshold=0.5, max_len=40)` | `service/cleaner.py`（不在 tests/） | `list[str]`，返回归一化后的噪声模式。判据是「出现在超过 50% 的块里」而不是「等于某个特定串」，数字先抹成 `#` 再统计；超过 40 字的行不参与（正文里恰好重复的长句不是页眉）。实测 261 页手册 → `['用户操作手册', '第 # 页/共 # 页']` |
| `strip_boilerplate(chunks, patterns)` | `service/cleaner.py`（不在 tests/） | `int`，返回删掉的行数，**原地改 `c["text"]`**。删除时用同一套 `re.sub(r"\d+", "#", ...)` 归一化，否则「第 63 页/共 260 页」匹配不上「第 # 页/共 # 页」 |

`chunk_probe.py` / `chunk_md.py` / `embed_probe.py` 有 `__main__` 守卫，被 import 时不会跑自己的验证输出。

## 这一串脚本连起来在讲什么

`rag_probe` 说明「整份塞进去不可扩展」→ `chunk_probe` / `chunk_md` / `pdf_probe` 解决「怎么切」→ `retrieval_probe` 撞到关键词法的天花板（0 命中）→ `embed_probe` 建立「按意思比」的尺度 → `semantic_search` 用向量把那个 0 命中的块捞回来 → `knowledge_base` 把「切块 → Embedding → FAISS 保存 → 查询返回最相关文本」串成完整链路，并把向量和原文分开存盘。

W11 又往前推了一步：`document_loader` 把「读文件」统一成按后缀分派（同一份内容换格式读出来差多少，见 `format_compare`）；`kb_store` 把 `knowledge_base` 那套脚本沉淀成服务层的三个函数（`build` 花钱、`load` 免费、`search` 只调一次 embed）；`rag_chain` 的 `retrieve` 因此压成一行。核心变化是**「查询时重建索引」变成「离线建一次、在线只读盘」**。

A 块的 L2 度量方向、自查和存盘读回另有零消耗实测记录（脚本已移除）。

2026-11-14：W10 任务1–任务4 的脚本都在这里；任务4 完成标准「不用框架，可以自己完成简单 RAG 流程」已达成。验收方向 ①②③ 走验收区，不在本目录出题。

2026-11-19：`split_text` / `split_by_heading` 从 `chunk_probe.py` / `chunk_md.py` 搬到 `service/text_splitter.py`，7 个脚本的 import 跟着改。原因是要写 `service/rag_pipeline.py` 的 `ingest()`，`service` 不能反过来依赖 `tests`（`tests` 没进 `packages`，换个目录或打镜像就 import 不到）。函数体一行没改，四个脚本实跑数字与搬迁前一致（`chunk_probe 5177` / `chunk_md 13 块` / `kb_store_probe 读回 13 13` / `format_compare 四份都 13`）。

2026-11-24：`service/cleaner.py` 接进 `ingest()`（`detect_boilerplate` → `strip_boilerplate`），它属 W12 任务4 之前的台账外改动。⚠️ 首版把 Markdown 代码围栏当重复页眉删掉了 —— 7 个代码块 × 2 个围栏 = 14 行，`cleaned: 14` 出现在一个只有 13 块的库上明显不合理，修法是统计前跳过 ` ``` ` / `~~~` 开头的行，修后 `patterns []` / `cleaned: 0`。**「13 块删 14 行」这个比例本身就是信号**，以后看到 `cleaned` 大于块数就该查。

同一天 `tests/test_pipeline.py` 上线，这是本目录第一个 pytest 文件而不是脚本。两者分工不同：**脚本跑给人看输出，测试跑给机器判断对错**。脚本错了靠人眼盯，测试错了立刻红并指出期望什么、实际什么。四条用例分别盯：空文件 → `RagError("EMPTY_DOC")`｜`.xyz` → `RagError("UNSUPPORTED")`｜越权身份 → 平静返回空而不是 500｜acl 过滤双向（不泄露 + 不误杀共享块）。

2026-12-05：W13/W14 的脚本进来后，本目录分三类了：

| 类型 | 例子 | 跑法 |
|---|---|---|
| 实验脚本（跑给人看） | `chunk_probe` / `retrieval_probe` / `acl_narrow` | `python tests/xxx.py` |
| 评测（量指标） | `eval_run`（配 `eval_set`） | `python tests/eval_run.py`，30 条真调模型，约 0.06 元 |
| 探针（验一个机制） | `checkpoint_probe` / `resume_across_process` / `idempotency_probe` / `token_probe` | `python tests/xxx.py [参数]` |
| pytest（跑给机器判断） | 9 个 `test_*.py` 共 **26 条** | `pytest tests/ -v` |

⚠️ **文件名必须是 `test_*.py`、函数名必须是 `test_*`**，否则 pytest 静默不收集（`collected 0 items`，不报错）。这条踩过两次：`tools_guard.py`（12-01）、`fail_modes.py`（12-05）。

⚠️ 跨进程验证（`resume_across_process.py`）**必须真的分两次启动 Python**。同进程内 `MemorySaver` 也能「恢复」，因为状态一直在内存里 —— 只有换进程才能证明真的落盘了。

2026-12-09：补 Redis 后端。`checkpoint_probe.py` 仍只测 sqlite；`resume_across_process.py` 已能靠 `CHECKPOINT_BACKEND` 切后端；`redis_restart_probe.py` 专门测容器重启；新增 `test_checkpoint_factory.py` 3 条，总数 22 → **25**。⚠️ Redis 容器必须 `-v redis-stack-data:/data` + `--appendonly yes`，否则 `docker restart` 后数据清零，探针会失败。

2026-12-10：加 W15 身份来源。`token_probe.py` 用 `service/auth.py` 的 `sign_token` 生成普通用户 / 管理员 token；鉴权链路用 `TestClient` 手工验证（无 token 401、改签名 401、普通用户写接口 403、普通用户只读 200），暂未进 pytest。⚠️ token payload 是明文 base64，只防篡改不加密，也没有过期时间。

2026-12-11：加 W15 工具级权限。新建 `service/permissions.py`（`can_use_tool` / `can_write_chunk`）；`agent_graph.llm_node` 按角色过滤 `TOOLS_SCHEMA`（`user` 只给 3 个只读工具），`confirm_node` 在算 diff 之前做二道校验。`perm_probe.py` 四组越权全过；`test_auth.py` 1 条进 pytest，总数 25 → **26**（Redis 未起时 24 passed / 2 skipped）。`token_probe.py` 增 `EDITOR_TOKEN`。

2026-12-12：加 W15 日志与指标。新建 `service/ai_call_log.py`（`log` / `recent`，**独立 `ai_call_log.db`**）、`tests/eval_set.py`（30 条）、`tests/eval_run.py`（四指标）。`agent_graph` 补 `pt` / `ct` 状态字段 + `start()` 记账。实测 **27/30 = 90%**（严格）/ 30/30（包含式）、步数 1.80、P95 3400ms、0.001985 元/次。pytest 仍是 26 条。
⚠️ 今天踩了三个连着的坑：① `ai_call_log` 的 `conn.commit()` 缩进跑出 `log()` 函数体 → 写事务永不提交 → 另一个连接写 checkpoint 时 `database is locked`，而且同连接 `recent()` 能读到未提交数据，**看着成功其实没落盘**；② `INSERT` 的列/值写成了 `(...)` 占位符，语法错被 `except` 接住，静默一条都写不进；③ 两个连接写同一个 sqlite 文件，WAL 也救不了写-写冲突 ⇒ 记账挪到独立库。
⚠️ `tests/eval_run.py` 会真调 30 次模型（约 0.06 元），改一次跑一次，别刷。
⚠️ 新增的两处依赖：① `test_idempotency.py` 和 `test_agent_graph.py` 的 state / user 都补了 `role` 字段，缺了就 `KeyError: 'user'` 或被判无权限；② 这两条测试仍读**真实** `out_readme/kb_meta.json`，改库内容会让它们跟着红，后续应改成自带临时库。
