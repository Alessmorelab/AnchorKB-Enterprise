<div align="center">

# ⚡ AnchorKB-Enterprise

### 企业级 Agentic RAG & GraphRAG 暗黑观测台知识库

**多工具 ReAct 智能体 · 四路加权混合检索 · PDF 像素级金框溯源 · 交互式力导向图谱 · Wiki 红绿 Diff 审批 · 四档量化消融评测**

<p>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-Async%20SSE-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/LangGraph-5--Tool%20ReAct-10B981" alt="LangGraph" />
  <img src="https://img.shields.io/badge/React-19%20%2B%20AntD%206-61DAFB?logo=react&logoColor=black" alt="React 19" />
  <img src="https://img.shields.io/badge/PostgreSQL%2016-pgvector%20%2B%20zhparser-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL 16" />
  <img src="https://img.shields.io/badge/Redis%20Stack-Cache%20%2B%20Celery-DC382D?logo=redis&logoColor=white" alt="Redis Stack" />
  <img src="https://img.shields.io/badge/MCP-Streamable%20HTTP-8B5CF6" alt="MCP" />
</p>

[核心亮点](#-核心亮点) · [系统架构](#-系统架构) · [四档盲测实绩](#-四档盲测实绩) · [快速开始](#-快速开始) · [上市公司演示库](#-上市公司全景演示库) · [测试与部署](#-工程验证与生产部署)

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
| **📄 PDF 原页金框溯源与切片微调工作台** | PDFium 句级归一化坐标 + pdfplumber 边框表格重建 + 可选 VLM 多模态图表/扫描页兜底（`VISION_MODEL`）；问答中点击 `[N]` 右侧分栏直接渲染原页金色高亮框；文档详情页支持**在线微调切片并实时重算向量/全文索引** + **防 SSRF 外部 URL 同步** |
| **🕸️ 交互式力导向图谱与 Wiki 红绿 Diff** | 支持 **力导向 / 同心辐射双模切换**、滚轮缩放、画布平移、单节点拖拽、GraphRAG 标签传播**社区聚类**与任意两实体**金色最短路径追踪**；新旧制度单值冲突自动进入 Wiki 待审核队列，提供 Git 风格红/绿 Diff 审批与修订号乐观锁（HTTP 409） |
| **🛡️ 逐句核验自修复与零泄露 RBAC** | 结构化逐句生成 + 独立 `AnswerVerifier` 逐句核引（支持最多 2 轮反思自修复与四舍五入容错，防止幻觉与误杀）；SQL 行级权限标签 + `X-KB-ID` 多知识库隔离 + 未审事实整片隔离（`_published()`）+ 流式输出中实时撤权中断 |
| **📊 暗黑观测台与四档量化消融评测** | 在同一知识库快照上自动对比 `vector / hybrid / graph / agent` 四档的**回答准确率、严格切片召回@5、文档命中@5、证据词覆盖@5、MRR、拒答准确率、P95 延迟、Token 与人民币单次均价（`¥`）**，支持结构化带理由裁判与一键管理历史实验 |

---

## 🏗️ 系统架构

```mermaid
flowchart TB
    User["👤 用户 / 外部 MCP Agent"] --> UI["🖥️ 暗黑观测台前端 (React 19 + AntD 6 + Vite)"]
    UI -->|SSE 流式 / REST| API["⚡ FastAPI 网关 (JWT + RBAC + X-KB-ID + 滑动限流)"]
    User -->|Streamable HTTP| MCP["🔌 MCP Server (/mcp/)"]
    MCP --> API

    API --> Intent{"意图分流 / 语义缓存"}
    Intent -->|问候 / 目录盘点| FastReply["⚡ RBAC 实时目录引导 (<100ms)"]
    Intent -->|缓存命中| Redis[("🟥 Redis Stack<br/>语义缓存 / 限流 / Celery Broker")]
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

## 📈 四档盲测实绩

在 **全库 82 份真实规模企业与法律文档**（40 份「星图数科」上市公司制度/PDF 财报/Runbook + 31 部中国国家核心法律法规 + 11 份企业通用制度，**关闭配套语料限定、全库抗噪声盲测**）上，运行 **15 题无文件名剧透硬核题集**（[agent_hard.jsonl](backend/app/evaluation/datasets/agent_hard.jsonl)，覆盖隐式桥接两跳、跨 2~3 文档财务/股权/竞业计算、时间与范围陷阱）：

| 策略档位 | 切片召回@5 | 文档命中@5 | MRR | **回答准确率** | 陷阱拒答 (3 题) | 平均耗时 | 异常 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **纯向量检索 (`vector`)** | 71.5% | 83.3% | 0.854 | 33.3% | 3 / 3 | 4.17s | 0 |
| **图谱增强 (`graph`)** | 80.6% | 88.9% | 0.903 | 58.3% | 3 / 3 | 5.10s | 0 |
| **混合检索 (`hybrid`)** | 78.5% | 88.9% | 0.903 | 66.7% | 3 / 3 | 5.08s | 0 |
| **智能体 (`agent` v2)** | **87.5%** (`+16.0pp`) | **95.8%** (`+12.5pp`) | **0.917** | **75.0%** (`+41.7pp`) | **3 / 3** | 14.89s | **0** |

> 后续补齐核验器小数四舍五入容错与「法律 + 公司 SOP」并发拆解后，`agent` 档已现场攻克 `ah_009`（营收增速超门槛 2.41pp）与 `ah_012`（跨《劳动合同法》+ 公司离职 SOP），可答题实测通关达 **11 / 12**。
>
> 更多大规模 80 题 / 320 路全库历史基准与逐题明细见：[评测报告](reports/评测报告.md) · [逐题明细](reports/评测明细.csv) · [新版智能体复测](reports/新版智能体复测.md) · [80 题复测明细](reports/新版智能体明细.csv)。

---

## 🖥️ 暗黑观测台页面一览

| 路由 | 页面名称 | 核心功能 |
| :--- | :--- | :--- |
| `/` | **工作台总览** | 5 张 KPI 趋势卡（含人民币费用 `¥`）、6 节点 RAG 管线、四档实测柱状图、质量圆环、实时问答审计抽屉与待审冲突入口 |
| `/chat` | **智能问答** | 三栏工作台、**实时 Agent 执行时间轴**、**双路策略实时对比**、点击 `[N]` 右侧直出 **PDF 原页金框高亮** |
| `/graph` | **知识图谱** | **力导向 / 同心辐射双模画布**、滚轮缩放拖拽、GraphRAG **社区聚类条**、任意两实体**金色最短路径追踪**、右侧实体详情器 |
| `/knowledge` | **Wiki 百科** | 自动编译主题百科、单值冲突队列 **Git 风格红/绿 Diff 审批**（批准发布 / 驳回 / 归档恢复） |
| `/documents` | **文档资产** | 多格式上传、**防 SSRF 外部 URL 同步**、版本原子切换与回滚；详情页内置 **切片可视化微调与实时重算向量工作台** |
| `/benchmark` | **消融评测** | 四档同快照对比（回答准确率 / 严格切片召回 / MRR / 成本）、结构化带理由裁判、待改进用例筛选与历史记录管理 |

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
- MCP 端点：`http://127.0.0.1:8100/mcp/`（Streamable HTTP，携带登录 Bearer Token）
- 停止服务：前台 `Ctrl+C` 后执行 `./scripts/local.sh stop`（仅停容器，完整保留数据卷）

### 方式二：云端模型完全体模式（推荐，体验完整 Agent + GraphRAG + Rerank）

1. 按 [.env.example](.env.example) 在仓库根目录创建 `.env`，填入兼容 OpenAI 协议的对话、Embedding、Rerank 密钥（如阿里云百炼 DashScope：`CHAT_MODEL`、`EMBEDDING_MODEL=text-embedding-v3`、`RERANK_MODEL=qwen3-rerank`；可选配置 `EVAL_JUDGE_MODEL` 独立强裁判与 `VISION_MODEL=qwen-vl-plus` 多模态 PDF 读图）。
2. 启动云端联调栈（使用独立 `rag_cloud` 数据库，与离线库完全隔离）：

```bash
./scripts/cloud.sh
```

---

## 🏢 上市公司全景演示库

项目内置了一套仿照科创板上市公司 **「星图数科股份有限公司（688688.SH）」** 编写的 40 份多格式原创企业文档（含治理信披、合同授权矩阵、2025/2026H1 带边框表格中文 PDF 财报、GPU 折旧、OKR/RSU、微服务架构拓扑、P1 事故复盘、定价 SLA 与刻意制造冲突的《2026-09 组织调整通知》），配合 31 部中国国家核心法律法规与 8 份通用制度，可一键部署 82 份文档的企业级演示工作台：

```bash
# 1. 如需重新生成 40 份原创文档与中文 PDF 财报表格
backend/.venv/bin/python scripts/build_listed_company_kb.py

# 2. 在 cloud.sh 运行状态下，一键导入默认库（含 12 组别名与 5 个部门角色）
backend/.venv/bin/python scripts/setup_listed_company.py
```

| 演示账号 | 部门角色 | 权限边界验证（默认库 82 份文档） |
| :--- | :--- | :--- |
| `admin` | 系统管理员 | 全库 82 份文档 + Wiki 冲突审批 + 消融评测 |
| `dev_lin` | 研发成员 (`rd`) | 可见 38 份研发与公开文档，**严格屏蔽财务/财报文档** |
| `fin_chen` | 财务专员 (`finance`) | 可见 46 份财务与公开文档，**严格屏蔽核心架构等研发文档** |

> 初始密码统一由启动脚本保存在本机 `.env.accounts` 中，请勿对外提交或分享。

---

## ✅ 工程验证与生产部署

```bash
# 后端代码规范与 26 项单元测试（涵盖核验拆分、PDF 表格、沙箱计算、社区发现、成本计量与 SSRF 防护）
(cd backend && .venv/bin/ruff check app tests ../scripts && .venv/bin/python -m pytest -q tests)

# 前端 ESLint、TypeScript 严格编译与生产构建
(cd frontend && npm run lint && npm run build)

# 端到端集成、知识图谱、28 组跨库权限边界攻防与并发压测（需本地服务运行中）
./scripts/local.sh test
./scripts/local.sh knowledge-test
./scripts/local.sh boundary-test
./scripts/local.sh load-test
```

生产环境 Docker Compose、Nginx（已关闭 SSE 缓冲并透传 MCP 路由）与 systemd 模板及安全核对清单见 [deploy/README.md](deploy/README.md)。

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
│   │   ├── services/       # 社区发现 / 最短路径 / Wiki 审批 / 四档消融评测 / 语义缓存
│   │   └── evaluation/     # 评测集 (agent_hard / listed_company / enterprise_standard / seed)
│   └── tests/              # 26 项自动化单元测试
├── frontend/
│   └── src/
│       ├── pages/          # 暗黑观测台 6 大页面 (Home / Chat / Graph / Knowledge / Documents / Benchmark)
│       └── components/     # 实时 Agent 时间轴 / PDF 金框工作区 / 权限标签与版本管理
├── scripts/                # local.sh / cloud.sh / 语料生成与一键部署 / 压测与边界测试
├── deploy/                 # 生产 Nginx、systemd 与 Docker Compose 覆盖模板
└── reports/                # 历史 80 题四档基准报告与逐题 CSV 明细
```

### 同口径错例诊断

[80 题优化前后对照与回归分析](reports/问答错例与优化复测.md) 分开记录历史基线、针对性优化轮次和后续版本。运行 `./scripts/cloud.sh replay-agent --baseline-judge --concurrency 8` 可使用历史裁判提示词。该操作会调用计费接口，结果保存到本机 data/replays，独立于工作台的四档实验。
