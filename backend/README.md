# 知识库 API 与任务队列

本机开发、完整模型模式和验证流程见[根目录说明](../README.md)。依赖由 pyproject.toml 和 uv.lock 管理。API 入口为 app.main:app，Worker 入口为 app.celery_app，数据库迁移在 alembic/versions。
