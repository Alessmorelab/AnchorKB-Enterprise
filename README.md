<div align="center">

# ⚡ AnchorKB-Enterprise

### 企业级 Agentic RAG & GraphRAG 知识库

**多工具 ReAct 智能体 · 四路加权混合检索 · 每句话连到原文 · 海图式知识图谱 · 新旧说法并排审批 · 四档量化消融评测**

<p>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-Async%20SSE-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/LangGraph-5--Tool%20ReAct-10B981" alt="LangGraph" />
  <img src="https://img.shields.io/badge/React-19%20%2B%20AntD%206-61DAFB?logo=react&logoColor=black" alt="React 19" />
  <img src="https://img.shields.io/badge/PostgreSQL%2016-pgvector%20%2B%20zhparser-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL 16" />
  <img src="https://img.shields.io/badge/Redis%20Stack-Cache%20%2B%20Celery-DC382D?logo=redis&logoColor=white" alt="Redis Stack" />
  <img src="https://img.shields.io/badge/MCP-Streamable%20HTTP-8B5CF6" alt="MCP" />
</p>

[核心亮点](#-核心亮点) · [系统架构](#-系统架构) · [四档评测结果](#-四档评测结果) · [页面一览](#-页面一览) · [上线能力](#-上线所需的能力) · [快速开始](#-快速开始) · [上市公司演示库](#-上市公司全景演示库) · [测试与部署](#-工程验证与生产部署)

</div>

---

## ✨ 为什么做 AnchorKB-Enterprise？

市面上大多数 RAG Demo 停留在「上传 TXT → 向量 Top-K → 丢给大模型总结」阶段，一到真实企业落地就会暴露五大顽疾：**长文档表格切碎、跨文档多跳漏答、算术/财务比例幻觉、制度版本冲突失控、部门越权泄露**。

**AnchorKB-Enterprise** 是一套面向真实生产落地、全链路可观测的企业级 AI 知识库工作台，覆盖从 **多格式解析入库 → 四路融合检索 → 5 工具 ReAct Agent → 句级引用核验自修复 → 四档量化消融评测 → MCP 外部集成** 的完整工程闭环。

---

## 🚀 核心亮点

| 能力维度 | 工程落地实现 |
| :--- | :--- |
| **🤖 5 工具 ReAct 智能体与实时思维链** | 基于 LangGraph 实现任务拆解 Planner + 并发工具调度（`hybrid_search` / `graph_traverse` / `wiki_lookup` / `calculate` 纯 AST 沙箱计算器 / `global_summary` 全局社区摘要）+ **跨轮增量证据池**（永不覆盖前轮好证据）+ 语义级 Reflector + SSE 实时流式执行时间轴 |
| **🔍 四路加权融合检索与上下文精排** | **pgvector 向量 (1.0) + `zhparser` 去停用词 BM25 风格中文全文 (0.9) + 防污染标题路 (0.35) + 实体图谱路 (0.65)** RRF 融合 → 携带 `【文档】【章节】` 前缀的 `qwen3-rerank` 精排 → 多子目标均衡槽位 + 同页表格/邻段扩展 |
| **📄 PDF 原页溯源与切片微调工作台** | PDFium 句级归一化坐标 + pdfplumber 边框表格重建 + 可选 VLM 多模态图表/扫描页兜底（`VISION_MODEL`）；问答中指向任意一句，就有一条线连到右侧的出处并划出对应的那一行，点击 `[N]` 展开 PDF 原页高亮；Word、Excel、PPT 可直接在网页上阅读；文档详情页支持**在线微调切片并实时重算向量/全文索引** + **防 SSRF 外部 URL 同步**（校验后固定连接到已检查的 IP，逐跳复查重定向） |
| **🕸️ 海图式知识图谱与冲突审批** | 实体浮在等深线上，切换中心时海底随之变形；支持缩放、平移、拖拽，GraphRAG 标签传播**社区聚类**，任意两实体的**最短路径**画成航线，每一步都能翻到原文；日期、金额等取值不当作实体，不会让两份无关的文档因为同一天生效而“有关联”；不同文件之间的新旧制度冲突自动进入 Wiki 待审核队列（同一份文件分情况列出的多个值不算冲突），新旧说法并排比较、选哪边点哪边，修订号乐观锁防止并发误改（HTTP 409） |
| **🛡️ 逐句核验自修复与零泄露 RBAC** | 结构化逐句生成 + 独立 `AnswerVerifier` 逐句核引（支持最多 2 轮反思自修复与四舍五入容错，防止幻觉与误杀）；计算得出的数字由另一次调用独立列式、程序求值后比对；问题限定的分支机构、人员类别或制度版本在资料中没有对应内容时，不套用其他对象的规定；资料只是没有提到的事，不会说成“公司没有”；SQL 行级权限标签 + `X-KB-ID` 多知识库隔离 + 未审事实整片隔离（`_published()`）+ 流式输出中实时撤权中断；核验完成前页面只显示标注「核验中」的草稿，未通过即撤回 |
| **📊 四档量化消融评测** | 在同一知识库快照上自动对比 `vector / hybrid / graph / agent` 四档的**回答准确率、严格切片召回@5、文档命中@5、证据词覆盖@5、MRR、拒答准确率、P95 延迟、Token 与人民币单次均价（`¥`）**，支持结构化带理由裁判与一键管理历史实验 |

---

## 🏗️ 系统架构

```mermaid
flowchart TB
    User["👤 用户 / 外部 MCP Agent"] --> UI["🖥️ Web 前端 (React 19 + AntD 6 + Vite)"]
    UI -->|SSE 流式 / REST| API["⚡ FastAPI 网关 (JWT + RBAC + X-KB-ID + 登录与请求限流)"]
    User -->|Streamable HTTP| MCP["🔌 MCP Server (/mcp/)"]
    MCP --> API

    API --> Intent{"意图分流 / 答案缓存"}
    Intent -->|问候 / 目录盘点| FastReply["⚡ RBAC 实时目录引导 (<100ms)"]
    Intent -->|缓存命中| Redis[("🟥 Redis Stack<br/>答案缓存 / 限流 / Celery Broker")]
    Intent -->|知识问答| Graph["🧠 LangGraph Agentic RAG 引擎"]

    subgraph AgentLoop["5 工具 ReAct 智能体循环（SSE 实时推送执行时间轴）"]
        Plan["Planner 任务拆解<br/>(简单题直检快路径)"] --> Tools["并发工具调度"]
        Tools --> T1["🔍 hybrid_search"]
        Tools --> T2["🕸️ graph_traverse"]
        Tools --> T3["📚 wiki_lookup (冲突感知)"]
        Tools --> T4["🧮 calculate (AST 沙箱)"]
        Tools --> T5["🌐 global_summary (社区摘要)"]
        T1 & T2 & T3 & T4 & T5 --> Pool["📦 跨轮增量证据池"]
        Pool --> Reflect["🤔 语义级 Reflector<br/>(桥接实体多跳 / 陷阱识别)"]
        Reflect -->|缺证据或待计算| Plan
    end

    Graph --> AgentLoop
    Reflect -->|证据充分| Rerank["🎯 上下文精排 (qwen3-rerank)<br/>子目标均衡 + 同页表格扩展"]
    Rerank --> Gen["✍️ 结构化引用生成 + 逐句核验自修复"]
    Gen --> UI

    subgraph Storage["数据与离线编译层"]
        PG[("🐘 PostgreSQL 16<br/>pgvector HNSW + zhparser 全文 + KnowledgeFact 图谱")]
        Worker["⚙️ Celery Worker<br/>PDFium / pdfplumber / VLM / Docling / 增量向量化 / 图谱抽取"]
        OBJ["💾 本地存储 / 腾讯云 COS"]
    end

    T1 & T2 & T3 & T5 --> PG
    Worker --> PG
    Worker --> OBJ
    Redis --> Worker
```

---

## 📈 四档评测结果

### 当前版本

2026-12-30，默认的 87 份文档，全库检索。日常题按页面默认的自动策略运行，另两套使用智能体。回答 qwen4-35b-a3b，裁判 qwen-plus，每题一次。

| 题集 | 内容 | 可答题判对 | 误拒 | 应拒答题 | 切片召回@5 | 平均耗时 | 单次费用 |
|---|---|---:|---:|---:|---:|---:|---:|
| [company_daily](backend/app/evaluation/datasets/company_daily.jsonl) | 员工与客户的日常提问 | 14/16 | 0 | 3/4，另 1 道写明资料未提到 | 100% | 9.5s | ¥0.0125 |
| [agent_hard](backend/app/evaluation/datasets/agent_hard.jsonl) | 跨文档与计算难题 | 10/12 | 1 | 3/3 | 97.9% | 18.5s | ¥0.0236 |
| [scope_math](backend/app/evaluation/datasets/scope_math.jsonl) | 适用范围与算术 | 9/11 | 1 | 4/4 | 100% | 18.3s | ¥0.0242 |

同一套题重复运行会上下浮动一两道，单次成绩不能用来比较版本高低。重复运行的对比、修复前后的数据和尚未解决的问题见[误拒与误拦修复](reports/误拒与误拦修复.md)。费用只含回答模型。

### 2026-12-30 同快照复测（上一版）

在保留的 82 份文档快照上，运行 [agent_hard](backend/app/evaluation/datasets/agent_hard.jsonl) 全部 15 题。四档基线使用 `16fdbad`，新版只复测 Agent（`84a62f4`）。两边都使用 qwen4-35b-a3b 回答，qwen-plus 判分，并发 4，关闭配套语料限定。下表比较同一天的改前与改后，日常使用的 71 份主库未参与对比。

| 策略档位 | 切片召回@5 | 文档命中@5 | MRR | 回答准确率 | 陷阱拒答 | 平均耗时 | 单次费用 | 异常 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 原版 vector | 71.5% | 83.3% | 0.854 | 41.7% (5/12) | 3/3 | 8.95s | ¥0.0102 | 0 |
| 原版 hybrid | 78.5% | 88.9% | 0.903 | 75.0% (9/12) | 3/3 | 10.93s | ¥0.0118 | 0 |
| 原版 graph | 80.6% | 88.9% | 0.903 | 66.7% (8/12) | 3/3 | 13.05s | ¥0.0106 | 0 |
| 原版 agent | 87.5% | 95.8% | 0.958 | 83.3% (10/12) | 3/3 | 16.95s | ¥0.0215 | 0 |
| **新版 agent** | **97.9%** | **100.0%** | **0.958** | **91.7% (11/12)** | **3/3** | 19.38s | ¥0.0224 | 0 |

主测少误拒 1 题，仍有 1 题答错后发出。平均耗时增加 2.43 秒。附加题集 `scope_math` 从 9/11 提高到 10/11，4 道陷阱中 3 道直接拒答，另 1 道虽按规则通过，但仍有适用范围混用的风险。费用沿用项目回答模型估算价，未含另计的向量、精排和裁判。陷阱拒答按逐题判定，含明确说明资料缺失且通过核验的回答。每题只跑一次，题目在开发中已用于分析，结果仅作回归参考。

[完整报告与第二套题结果](reports/Agent分目标精排复测.md) · [各版本逐题指标](reports/Agent分目标精排逐题.csv)

### 2026-12-23 历史实验

在 **全库 82 份真实规模企业与法律文档**（40 份「星图数科」上市公司制度/PDF 财报/Runbook + 31 部中国国家核心法律法规 + 8 份通用制度 + 3 份演示资料，**关闭配套语料限定、在全库噪声下检索**）上，运行 **15 题无文件名剧透硬核题集**（[agent_hard.jsonl](backend/app/evaluation/datasets/agent_hard.jsonl)，覆盖隐式桥接两跳、跨 2~3 文档财务/股权/竞业计算、时间与范围陷阱）：

| 策略档位 | 切片召回@5 | 文档命中@5 | MRR | **回答准确率** | 陷阱拒答 (3 题) | 平均耗时 | 单次费用 | 异常 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **纯向量检索 (`vector`)** | 63.2% | 75.0% | 0.771 | 33.3% (4/12) | 3 / 3 | 9.90s | ¥0.0092 | 1 |
| **混合检索 (`hybrid`)** | 70.1% | 80.6% | 0.819 | 50.0% (6/12) | 3 / 3 | 12.41s | ¥0.0114 | 1 |
| **图谱增强 (`graph`)** | 80.6% | 88.9% | 0.903 | 66.7% (8/12) | 3 / 3 | 13.57s | ¥0.0126 | 0 |
| **智能体 (`agent`)** | **87.5%** | **95.8%** | **0.917** | **75.0% (9/12)** | 3 / 3 | 19.94s | ¥0.0215 | 0 |

测于 2026-12-23，在加入数值独立重算和适用范围核对之后。回答模型 qwen4-35b-a3b，裁判 qwen-plus，并发 4。每题只跑一次，可答题只有 12 道，相差一两题属于正常波动。费用只含回答模型。异常的题按零分计入各项指标。

与同日加入核对之前的结果相比（知识库快照、题集、模型、裁判和并发均相同）：

| 策略 | 准确率 | 陷阱拒答 | 可答题被拒答 | 答错仍发出（含报错） |
| :--- | :---: | :---: | :---: | :---: |
| `vector` | 6 → 4 / 12 | 3 → 3 / 3 | 3 → 5 | 3 → 3 |
| `hybrid` | 8 → 6 / 12 | 3 → 3 / 3 | 1 → 3 | 3 → 3 |
| `graph` | 7 → 8 / 12 | 3 → 3 / 3 | 3 → 3 | 2 → 1 |
| `agent` | 9 → 9 / 12 | 2 → 3 / 3 | 1 → 1 | 3 → 2 |

- 两个目标错误已消除：`agent` 不再算错作废股数，也不再用总部制度回答“东京研发中心”。
- 代价是误拒增加。另写的 15 道同类题（[scope_math.jsonl](backend/app/evaluation/datasets/scope_math.jsonl)，修复前写好）上，`hybrid` 从 7/11 变为 5/11，`agent` 从 7/11 变为 6/11；陷阱题前后都是 4/4，没有体现出提升。
- 部分误拒来自核对程序的缺陷，例如把“年费除以 12 个月”的 12 当成没有来源的数字。这些缺陷已修正并有单元测试，**但上述成绩测于修正之前，修正后尚未用真实模型复测**。
- 仍未解决：回答说明资料没有某子公司后，仍可能在另一句套用总公司的规定；同名制度并存时（两份福利手册），可能只检索到其中一份。涉及金额和数量的回答请核对原文。

> 更多大规模 80 题 / 320 路全库历史基准与逐题明细见：[评测报告](reports/评测报告.md) · [逐题明细](reports/评测明细.csv) · [新版智能体复测](reports/新版智能体复测.md) · [80 题复测明细](reports/新版智能体明细.csv)。

---

## 🖥️ 页面一览

界面借用了海图的语言：白与浅蓝的水面是界面和回答，沙色的陆地是原文，洋红只用来标引用。浅色与深色主题默认跟随系统，可在账号页固定，手机、平板和桌面宽度均可使用。任何页面按 `⌘K`（Windows 为 `Ctrl K`）都能提问、打开文档或词条、跳转页面。

| 路由 | 页面 | 谁能看到 | 内容 |
| :--- | :--- | :--- | :--- |
| `/` | **首页** | 全员 | 直接提问；背景是当前资料的海图，最近更新的资料是岛屿，点开即可阅读。管理员另外看到近 7 天用量、最近提问的处理过程和待办，其他人看到自己最近的对话 |
| `/chat` | **问答** | 全员 | 流式回答，处理过程画成一条航线；指向一句话即连到右侧出处并划出依据，点击展开 **PDF 原页高亮**；随时停止、两种策略并排对比、复制与“有帮助 / 没有帮助”反馈、历史对话搜索与重命名 |
| `/documents` | **文档** | 全员，仅限有权限的文档 | 点一行在侧栏快速阅读，方向键切换；文件拖到页面任意位置即可批量上传，也可从网址导入（防 SSRF）；详情页直接阅读 Word、Excel、PPT 和 PDF、就这份资料提问、切换版本、编辑检索片段并立即重算向量 |
| `/knowledge` | **词条** | 全员 | 从文档自动整理的词条，附综述和每条说法的原文，输入时即时查找；管理员在这里并排审核新旧说法 |
| `/graph` | **知识图谱** | 全员 | 以任一实体为中心查看关系，查找两个实体之间隔着谁，每一步都附原文 |
| `/account` | **账号** | 全员 | 外观、今日剩余提问次数、修改密码、退出其他设备、**API 密钥** |
| `/usage` | **用量** | 管理员 | 每天的提问数、各检索方式的次数与耗时、Token 与费用，按用户汇总 |
| `/feedback` | **回答反馈** | 管理员 | 用户标记“没有帮助”的回答与原因，逐条处理 |
| `/benchmark`、`/evaluation` | **策略评测、历史评测** | 管理员 | 四种策略同快照对比，准确率、拒答、耗时与费用并排展示，逐题结果附判分理由 |
| `/users`、`/roles` | **用户、角色** | 管理员 | 开通、停用、重置密码，按权限标签控制能看到的文档 |
| `/audit` | **操作日志** | 管理员 | 谁在什么时候改了什么，按天排列，可筛选并导出 CSV |
| `/status` | **系统状态** | 管理员 | 数据库、缓存、后台任务、存储与模型配置是否正常，附处理建议 |

---

## 🏭 上线所需的能力

| 需求 | 做法 |
| :--- | :--- |
| **账号安全** | 新用户首次登录必须改密；改密或重置后其他设备立即失效；登录按来源和账号限流 |
| **外部工具接入** | 每人可创建 API 密钥，可设有效期并随时撤销，只保存摘要。密钥能看到的内容与本人相同，不能执行管理操作 |
| **审计** | 登录、上传、下载、删除、权限变更等操作与业务数据在同一事务中记录，包含操作人、来源 IP 与请求编号 |
| **费用控制** | 每人每日提问上限（`DAILY_QUESTION_LIMIT`）、按模型单价估算费用；同一个问题在权限、策略和资料都没变时直接复用已核验的答案 |
| **数据保留** | 对话、提问记录、操作日志可分别设置保留天数，每天自动清理 |
| **监控** | `/metrics` 输出 Prometheus 指标（仅内网可达）；日志可切换为 JSON，每条请求带编号 |
| **备份恢复** | `deploy/backup.sh` 与 `deploy/restore.sh`，恢复前校验完整性 |

目前没有单点登录（企业微信、钉钉、飞书、OIDC）和邮件通知，账号由管理员在页面中开通。

---

## ⚡ 快速开始

**前置依赖**：Docker Desktop、Python 3.12、`uv`、Node.js 22.12+、OpenSSL。

### 方式一：本地离线演示模式（零 API Key 一键启动）

```bash
./scripts/local.sh
```

脚本会自动生成 `.env.local` 与 `.env.accounts`（权限 `600`），启动独立 Docker PostgreSQL（`55432`）与 Redis Stack（`56379`），自动执行 Alembic 迁移并拉起 Celery Worker、FastAPI（`8100`）和 Vite（`5173`）。

- 前端入口：`http://127.0.0.1:5173/`（账号 `admin`，初始随机强密码位于本机 `.env.accounts` 的 `DEFAULT_ADMIN_PASSWORD`）
- API 文档：`http://127.0.0.1:8100/docs`
- MCP 端点：`http://127.0.0.1:8100/mcp/`（Streamable HTTP，在“账号”页创建 API 密钥，以 `Authorization: Bearer` 携带）
- 停止服务：前台 `Ctrl+C` 后执行 `./scripts/local.sh stop`（仅停容器，完整保留数据卷）

### 方式二：云端模型完全体模式（推荐，体验完整 Agent + GraphRAG + Rerank）

1. 按 [.env.example](.env.example) 在仓库根目录创建 `.env`，填入兼容 OpenAI 协议的对话、Embedding、Rerank 密钥（如阿里云百炼 DashScope：`CHAT_MODEL`、`EMBEDDING_MODEL=text-embedding-v3`、`RERANK_MODEL=qwen3-rerank`；可选配置 `EVAL_JUDGE_MODEL` 独立强裁判与 `VISION_MODEL=qwen-vl-plus` 多模态 PDF 读图）。
2. 启动云端联调栈（使用独立 `rag_cloud` 数据库，与离线库完全隔离）：

```bash
./scripts/cloud.sh
```

---

## 🏢 上市公司全景演示库

项目内置了一套仿照科创板上市公司 **「星图数科股份有限公司（688688.SH）」** 编写的 56 份多格式原创企业文档，另外导入 31 部法律法规，默认共 87 份：

- **1–40 号，治理与专业制度**：治理信披、合同授权矩阵、2025/2026H1 带边框表格中文 PDF 财报、GPU 折旧、OKR/RSU、微服务架构拓扑、P1 事故复盘、定价 SLA，以及刻意制造冲突的《2026-09 组织调整通知》；
- **41–56 号，员工和客户平时会问的事**：用印、客户开票、内部推荐、培训服务期、远程办公、IT 报修与设备配置（Excel）、社保与开证明（Word）、办事找谁（Excel）、AI 工具能输入什么、档案保存年限、违纪处理、台风天要不要到岗、防诈骗培训（PPT）、客户续约、客户常见问题（PDF）、合同谈判底线。

企业制度与 8 份通用演示资料分开，默认不导入后者。

```bash
# 1. 如需补齐缺少的原创文档（已有文件不会被改动，全部重做加 --force）
backend/.venv/bin/python scripts/build_listed_company_kb.py

# 2. 在 cloud.sh 运行状态下，一键导入默认库（含 12 组别名与 5 个部门角色）
backend/.venv/bin/python scripts/setup_listed_company.py
```

导入脚本只补缺，不会删除已有文件，已经导入过前 40 份的知识库重新执行一次即可补上新增的 16 份。需要复测 `seed` 或 `smoke` 时，可在独立环境加 `--include-demo` 导入 8 份通用模板，共 95 份。历史成绩所用的 82 份快照包含 3 份早期演示资料，不能和默认库直接比较。

| 演示账号 | 部门角色 | 权限边界验证（默认库 87 份文档） |
| :--- | :--- | :--- |
| `admin` | 系统管理员 | 全库 87 份文档 + Wiki 冲突审批 + 消融评测 |
| `dev_lin` | 研发成员 (`rd`) | 可见 41 份研发与公开文档，**严格屏蔽财务/财报文档** |
| `fin_chen` | 财务专员 (`finance`) | 可见 54 份财务与公开文档，**严格屏蔽核心架构等研发文档** |

> 初始密码统一由启动脚本保存在本机 `.env.accounts` 中，请勿对外提交或分享。

---

## ✅ 工程验证与生产部署

```bash
# 后端代码规范与离线测试。需要数据库或 Redis 的用例默认跳过，启用方法见 backend/README.md
(cd backend && .venv/bin/ruff check app tests ../scripts && .venv/bin/python -m pytest -q tests)

# 前端 ESLint、单元测试、TypeScript 严格编译与生产构建
(cd frontend && npm run lint && npm test && npm run build)

# 端到端集成、知识图谱、28 组跨库权限边界攻防与并发压测（需本地服务运行中）
./scripts/local.sh test
./scripts/local.sh knowledge-test
./scripts/local.sh boundary-test
./scripts/local.sh load-test
```

[CI](.github/workflows/ci.yml) 会在真实的 PostgreSQL 与 Redis Stack 上运行全部后端测试、前端检查，并构建两个镜像。

容器化部署整套应用（数据库、迁移、API、Worker、前端），填好 `.env` 后执行：

```bash
docker compose -f docker-compose.yml -f compose.app.yml up -d --build
```

默认只监听本机 `http://127.0.0.1:8080`。对外开放前请先按[部署说明](deploy/README.md)配置 HTTPS、定时备份和监控。从旧版本升级时，先备份，再重复执行上面的命令，数据库会自动迁移。

不使用容器时，Nginx（已关闭 SSE 缓冲并透传 MCP 路由）与 systemd 模板及安全核对清单见 [deploy/README.md](deploy/README.md)。

---

## 📁 目录结构

```text
AnchorKB-Enterprise/
├── backend/
│   ├── app/
│   │   ├── agent/          # 5 工具 ReAct 引擎 (tools / engine / intent 意图分流)
│   │   ├── api/            # FastAPI 路由 (chat SSE / documents / knowledge / ops / RBAC)
│   │   ├── workflows/      # LangGraph 状态机 (plan / retrieve / observe / rerank / generate)
│   │   ├── retrieval/      # 四路检索 (vector / keyword / title / graph / hybrid RRF)
│   │   ├── ingestion/      # 多格式解析 (PDFium / pdfplumber / VLM / Docling / 增量索引)
│   │   ├── services/       # 社区发现 / 最短路径 / Wiki 审批 / 四档消融评测 / 答案缓存
│   │   └── evaluation/     # 评测集 (company_daily / agent_hard / scope_math / listed_company 等)
│   └── tests/              # 单元测试与真实数据库 / Redis 集成测试
├── frontend/
│   └── src/
│       ├── pages/          # 每个路由一个页面，见上方“页面一览”
│       ├── components/     # 回答与出处、文档阅读、权限标签与版本管理等
│       ├── chart/          # 首页、登录和图谱共用的等深线海图（WebGL）
│       ├── graph/          # 图谱布局与绘制
│       ├── chat/           # 对话状态、引用与原文的对应
│       └── styles/         # 颜色与字体约定（tokens.css）和各页样式
├── scripts/                # local.sh / cloud.sh / 语料生成与一键部署 / 压测与边界测试
├── compose.app.yml         # 容器化部署整套应用
├── deploy/                 # 备份恢复脚本、Nginx 与 systemd 模板、部署说明
└── reports/                # 历史 80 题四档基准报告与逐题 CSV 明细
```

### 同口径错例诊断

[80 题优化前后对照与回归分析](reports/问答错例与优化复测.md) 分开记录历史基线、针对性优化轮次和后续版本。运行 `./scripts/cloud.sh replay-agent --baseline-judge --concurrency 8` 可使用历史裁判提示词。该操作会调用计费接口，结果保存到本机 data/replays，独立于工作台的四档实验。
