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
