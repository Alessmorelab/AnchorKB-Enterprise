# 知识库 API 与任务队列

本机开发、完整模型模式和验证流程见[根目录说明](../README.md)。依赖由 pyproject.toml 和 uv.lock 管理。API 入口为 app.main:app，Worker 入口为 app.celery_app，数据库迁移在 alembic/versions。

## 测试

离线测试直接运行 `pytest`。问答流程、限流、切片编辑、任务回收、文档搜索和缓存失效需要真实的 PostgreSQL 与 Redis Stack，未配置时自动跳过。请使用一次性的空库，不要指向业务数据：

```bash
TEST_DATABASE_URL=postgresql+asyncpg://rag:rag@127.0.0.1:55999/rag_test TEST_REDIS_URL=redis://127.0.0.1:56999/0 .venv/bin/python -m pytest
```

测试不会调用真实模型，对话、向量和核验均使用离线替身。

## 结构约定

- 改动数据的操作在同一事务中调用 services/audit.py 记录。操作人、来源 IP、请求编号和凭证类型来自 core/scope.py 中的上下文变量。
- 登录令牌与 API 密钥都由 services/credentials.py 解析。API 密钥不能访问管理接口。
- 新增文件格式时修改 ingestion/filetype.py 与对应解析器，并同步前端 utils/documentFile.ts。
- 接口变更后重新生成前端客户端：后端运行时在 frontend 下执行 `npx openapi-ts`。

## 依赖

torch 由 docling 引入。Linux 上从 download.pytorch.org 安装 CPU 版，避免下载数 GB 的 CUDA 库；macOS 仍使用 PyPI 版本。需要 GPU 时删除 pyproject.toml 中的 `[tool.uv.sources]` 后重新执行 `uv lock`。

### 问答意图分流

网页与 MCP 先做身份、知识库和每分钟限流检查。明确的问候、能力介绍、目录、独立追问提示、无关闲聊和受限操作使用本地回复，不扣每日问答次数。带业务上下文的追问继续走问答。进入模型或检索时仍按请求计一次。目录只显示已就绪且可见的文档，回读历史时复核标题和权限。

自动模式的复杂请求由 Agent 首轮规划判断是否缺少必要信息，追问选项由服务端限定。可给含糊短句设置 `INTENT_MODEL` 和 `INTENT_TIMEOUT_SECONDS`（默认留空关闭，超时默认 1.5 秒），复用现有模型服务。分类器只接收当前问题，不接收历史、原文或工具。模型不能授权，超时、非法输出或置信度不足时走原问答流程。

在仓库根目录执行 `backend/.venv/bin/python scripts/evaluate_intent.py --current-only` 可评估 200 条开发样本。加 `--cases backend/tests/fixtures/intent_holdout.jsonl` 可单独测 50 条留出样本。该脚本不调用模型。首次留出实测中，纯规则为 27/50，使用 qwen4-35b-a3b 和 5 秒上限的混合路由为 47/50（34 次模型调用，18 个业务问题均保留）。事后补了忽略权限的同义表达，未重新计算留出成绩。此项只测入口分流，不代表检索准确率或权限安全性。
