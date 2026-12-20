# RAG 知识库

本项目基于配套的 agentic_RAG 源码与第 0～14 章教程整理。前端使用 React、TypeScript 和 Ant Design，后端使用 FastAPI、SQLAlchemy、LangGraph 和 Celery。PostgreSQL 同时提供 pgvector 和 zhparser。Redis Stack 用于队列、限流和语义缓存。

## 在本机运行

准备 Docker Desktop、uv、Python 3.12、Node.js 22.12+ 和 OpenSSL。在仓库根目录运行

```bash
./scripts/local.sh
```

脚本自动创建 .env.local，启动独立的 PostgreSQL 和 Redis Stack，安装依赖、执行迁移并启动 Worker、API 和 Vite。首次构建需要联网下载依赖和编译 zhparser。保留 .env.local，数据库密码和签名密钥在其中。

- 打开 [知识库](http://127.0.0.1:5173/)，账号为 admin，初始密码见本机 .env.accounts 文件内的 DEFAULT_ADMIN_PASSWORD。不要分享该文件。
- 在文档管理中上传 [guide.md](frontend/public/guide.md)，等状态变为 ready 后，进入知识问答，输入“会议室预约时间最长是多久？”并点引用查看原文。
- 在评测分析中选择 guide 运行两道可答题和一道拒答题。seed 和 smoke 的对应语料在 [demo_docs](backend/app/evaluation/datasets/demo_docs/)。
- [API 文档](http://127.0.0.1:8100/docs) 提供接口调试。MCP 地址为 http://127.0.0.1:8100/mcp/ ，Streamable HTTP 请求使用登录返回的 Bearer token。
- 前台按 Ctrl+C 停止应用进程，再执行 ./scripts/local.sh stop 停止本地容器并保留卷。数据库和 Redis 仅绑定本机 55432 和 56379 端口，原 5432 实例不参与。

本地模式把原文件放在 data/documents。Markdown 使用 UTF-8，PDF 文字层由 PDFium 提取，表格使用 pdfplumber，无文本图像页、DOCX 和 HTML 使用 Docling，首次解析 PDF 可能需要下载模型。离线向量基于中文二元组和英文单词的特征哈希，配合全文检索与 RRF，再按重合词筛选原文。回答展示带编号的摘录。此模式关闭模型改写、Agent 循环、云重排、答案核验、语义缓存和 LangSmith。评测计算引用命中及拒答正确性，模型裁判指标留空。

## 验证

在本地服务运行时另开终端执行

```bash
./scripts/local.sh test
(cd backend && .venv/bin/ruff check app ../scripts)
(cd frontend && npm run lint && npm run build)
```

测试会用演示账号创建临时用户、文档和会话，验证权限隔离、SSE、引用、拒答、片段重排与复用、MCP，并清理本次测试记录。若已修改密码，在运行测试前同步本机配置。当前端接口类型需要同步时，保持 8100 运行，在 frontend 下执行 npm run gen:api。

## 接入模型和云存储

完整模式使用根目录 .env 和 docker-compose.yml。保持本地演示库与模型库独立，两种向量不可混用。已有 .env 时按 [.env.example](.env.example) 补齐缺失项，保留现有数据库设置。首次建库前设好随机 JWT_SECRET、管理员强密码和数据库密码，并同步 DATABASE_URL。可用 openssl rand -hex 32 生成签名密钥。

配置 CHAT_API_KEY、EMBEDDING_API_KEY、COS_SECRET_ID、COS_SECRET_KEY、COS_BUCKET 和 COS_REGION。RERANK_API_KEY 可复用聊天密钥。默认嵌入维度为 1024。启用这些功能后，原文件会发送到 COS，检索和生成所需文本会发送给模型服务。LangSmith 按需开启。生产环境请先核对数据处理范围。

先退出本地应用以释放 8100、5173。默认 Compose 使用 rag-kb-postgres 和 5432，若已有同名实例，请先备份并确认卷映射，启动时可能替换容器。以下命令在根目录执行，每个长驻进程使用独立终端。

```bash
docker compose up -d --build --wait
(cd backend && uv sync --frozen && .venv/bin/alembic upgrade head)
(cd backend && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8100)
(cd backend && .venv/bin/celery -A app.celery_app worker -P solo -l info)
(cd frontend && npm ci && npm run dev)
```

完整模式支持多轮上下文、查询改写、HyDE、多查询、混合检索、Agent 迭代、重排与核验、RAGAS、权限标签、缓存、限流、异步增量索引与 MCP。部署模板见 [deploy](deploy/)，需按服务器修改路径、域名、服务账号、日志目录并配置 HTTPS。部署前运行前端构建，确认 Nginx 的 SSE 缓冲关闭及 MCP 路由可用。

## GraphRAG、LLM Wiki 与 PDF 原页溯源

在[图谱与 Wiki](http://127.0.0.1:5173/knowledge)中搜索实体、关系或摘要。选中节点可查看它的直接关系、反向引用和来源。图谱采用 PostgreSQL 的 knowledge_facts 表，每条边都绑定一个原始切片。问答先匹配实体，再沿入边和出边最多扩展两跳，按问题中涉及的关系筛选第二跳，与向量和全文候选做 RRF 融合。所有检索均受文档可见范围限制。

### 试用示例

1. 上传 [星桥架构.md](examples/knowledge/星桥架构.md) 和 [网关运维手册.pdf](examples/knowledge/网关运维手册.pdf)。本机演示库已导入这两份文件。
2. 进入[潮汐网关](http://127.0.0.1:5173/knowledge?topic=潮汐网关)，点击摘要里的引用或下方“定位原文”。在[问答页](http://127.0.0.1:5173/chat)提问“星桥系统依赖的网关由谁维护？”，检查从星桥系统到潮汐网关再到云杉团队的两跳证据。点击 PDF 引用编号能看到第 2 页金框。
3. 如需试用审批，用同一权限标签上传 [变更通知.md](examples/knowledge/变更通知.md)。管理员在“待审核”中比较当前值和候选值，可发布或驳回。在“已归档”中可以恢复仍有原文支持的旧值。每次变更都带修订号，过期提交返回 HTTP 409。

### 更新与边界

- 入库时从原始切片提取事实，主题页按需汇总至多 16 条当前可见事实，摘要中每条引用均指向原文。Redis 按主题、模型和可见事实版本缓存结果。Wiki 不作为新的原文递归入库。
- 完整模式下，抽取和综述调用 CHAT_MODEL 的结构化工具接口，会发送对应原文并产生模型费用。未配置模型的演示模式或调用失败时使用规则与摘录。规则支持“甲依赖乙”“甲由乙维护”等常见句式和“主体 | 关系 | 客体”三列文本。不自动合并同义实体。
- 单值事实按主体、属性和相同权限标签集合比较。明确早于当前事实的候选直接归档，其余冲突等待审核。多值关系允许并存。审批控制知识条目，用户仍可按原权限访问原文件。删除来源时同步删除相关条目，无法回滚到已删除的原文。
- PDF 文本页按句或行记录归一化矩形。无文本的图像页调用 Docling OCR，可能需要下载模型。原页按需渲染，用户可放大或关闭高亮。重新索引时，相同内容复用向量并更新页码和坐标，移除的切片不再提供定位。历史回答任一引用失效或不可见时，重新读取会话会隐藏该回答。

### 旧库升级与测试

执行 Alembic 迁移并重启 API 和 Worker 后，本地使用 `./scripts/local.sh backfill`。完整模式在 backend 目录执行 `.venv/bin/python -m app.ingestion.backfill`。补索引复用已有切片，仅缺页码的历史 PDF 需要重新解析，可能产生嵌入费用。

```bash
./scripts/local.sh knowledge-test
./scripts/local.sh boundary-test
./scripts/local.sh load-test
(cd backend && .venv/bin/python -m pytest -q tests)
```

集成测试使用运行中的本地服务和临时数据。单元测试覆盖旋转页面的实际像素位置、PDF 表格清洗、中文日期、逐句核验拆分、四档指标聚合及模型结构化输出，模型 HTTP 响应由内存模拟。

## 云端模型、多知识库、四档评测与监控大屏

复用本机 PostgreSQL / Redis 容器并连接 `.env` 中的云端对话、Embedding 与 Rerank 模型（数据独立存放在 `rag_cloud` 库）：

```bash
./scripts/cloud.sh
```

- **多知识库隔离**：顶部切换知识库并配置成员角色（`owner` / `manager` / `editor` / `reader`），所有文档、切片、会话、图谱事实与语义缓存均按 `X-KB-ID` 隔离，支持问答流式过程中实时撤权中断。
- **文档版本原子切换与回滚**：上传新版本在后台解析与校验，期间旧版本继续提供检索与下载；失败自动保留旧版，文档详情页支持查看版本记录并一键回滚。
- **实体别名统一**：在「管理知识库」抽屉内配置当前库的实体别名映射，图谱检索与双跳扩展自动展开同义实体。
- **监控大屏与检索透视**：首页 `/` 展示知识库资产、7 天问答量与 Token 趋势、平均/P95 延迟、拒答率、缓存命中率，管理员可点开任意问答查看各检索阶段（标题/正文/向量/图谱/RRF/重排/逐句核验）的候选切片排名与落选位置。
- **四档策略对比评测**：管理员访问 `/benchmark`，在同一知识库快照上自动对比 `vector`（纯向量）、`hybrid`（混合检索）、`graph`（图谱增强）、`agent`（智能体）四档策略的 Recall@5、MRR、拒答准确率、平均/P95 延迟与 Token 消耗。


## 当前版本验收

- [评测报告](reports/评测报告.md) 和 [逐题结果](reports/评测明细.csv) 记录了 80 个问题的 320 次全库问答，以及 50 个问题的 200 次配套复测。评测素材及模拟数据范围见 [语料说明](backend/app/evaluation/datasets/README.md)。
- 本机脚本创建权限为 600 的 .env.accounts，用于保存独立的管理员和部门演示密码，离线与云端演示库共用初始管理员密码。只在启用 setup_listed_company.py 的演示库创建部门演示账号。外部部署请阅读 [生产检查项](deploy/README.md)。
- 云端服务使用 .env 中的 CHAT_MODEL 和 EVAL_JUDGE_MODEL。前端选择“消融评测”，选择题集、题数、裁判开关和配套语料范围；题目按 JSONL 先后顺序选取。默认并发 4，本次基准并发 12。每次运行会调用云端接口并消耗额度。旧实验保留旧口径，新实验按文本生成和核验结果分别记录异常、误拒、裁判判断和引用命中。
- 图谱用权限过滤后全库的有效关系计算度数，按实体和关系分页，每页最多 100 条边，画布预览本页最多 20 个相邻节点。一个切片中同时存在有效和未发布事实时，整段从生成、图谱和 Wiki 隔离，可能暂时减少可见证据。授权用户仍可阅读原始文件。管理员应核对待审记录后再决定是否发布。
- 登录、SSE、图谱、文件与 MCP 使用同一库权限逻辑。监控显示近七天最近 1,000 次请求的实测值；无有效实验时不提供评分。跨库边界检查是独立脚本，不作为在线安全保证。完整测试需要本机已恢复的外部语料。

## 新版智能体复测

[复测说明](reports/新版智能体复测.md) 与 [80 题明细](reports/新版智能体明细.csv) 对应后续增加的工具调度、跨轮证据池和执行时间轴。新版只单独跑了智能体档，结果保存在报告文件中，不覆盖工作台历史四档实验。两次全库实验使用同一语料快照，运行并发不同。日常问题可优先使用图谱增强，需要跨文档规划或计算时切换智能体。
