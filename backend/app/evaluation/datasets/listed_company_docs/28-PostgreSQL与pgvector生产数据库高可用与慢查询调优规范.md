# PostgreSQL 与 pgvector 生产数据库高可用与慢查询调优规范

文档编号：XT-RD-2026-028 | 生效日期：2026-01-01 | 归口部门：基础架构部 DBA 团队

## 一、高可用架构与备份 SLA
1. 核心交易库（天枢订单中心、凌霄清结算引擎）与 AI 知识库统一采用 **PostgreSQL 16 + Patroni 一主两从同步流复制**架构，支持同城双活自动故障切换，**RPO = 0，RTO ≤ 30 秒**。
2. 每日凌晨 03:00 执行全量物理备份并配合 WAL 连续归档，支持过去 **30 天**任意时间点恢复（PITR），每季度至少执行一次真实恢复演练。

## 二、pgvector 向量检索与中文全文检索生产参数
针对企业 AI 知识库单库混合检索场景，DBA 制定统一索引与查询基线：
- **HNSW 索引参数**：建表向量维度为 `1024`，创建 `vector_cosine_ops` 索引时默认 `m = 16`、`ef_construction = 64`；百万级切片库调高至 `m = 24, ef_construction = 128`。
- **带权限过滤的迭代扫描**：由于多知识库 + 部门标签过滤可能导致普通 HNSW 扫满候选上限后返回结果不足，查询事务内必须开启 `SET LOCAL hnsw.iterative_scan = strict_order;`，并根据延迟预算设置 `hnsw.ef_search = 64`、`hnsw.max_scan_tuples = 20000`。
- **中文全文检索**：统一使用 `zhparser` 分词扩展配合 `GIN` 索引存储 `content_tsv`，与向量检索结果在应用层按 **RRF（k=60）** 融合。

## 三、慢查询治理与 Autovacuum 规范
- 生产环境开启 `log_min_duration_statement = 500ms`，单条在线 SQL P95 耗时超过 **200ms** 须触发周度慢查询治理工单。
- 严禁在业务高峰期对千万级大表执行 `VACUUM FULL`（会持有 `ACCESS EXCLUSIVE` 锁阻塞全部读写）；大表均单独配置 `autovacuum_vacuum_scale_factor = 0.05` 并监控事务 ID 年龄防止回卷。
