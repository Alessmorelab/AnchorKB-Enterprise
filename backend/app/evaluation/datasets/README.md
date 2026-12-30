# 评测语料的范围

| 题集 | 题数 | 配套目录 | 用途 |
|---|---:|---|---|
| listed_company | 30 | listed_company_docs | 虚构公司、部门人员、财务和合同、故障及冲突样本。公司名、证券代码和业务指标均为情景设定 |
| agent_hard | 15 | listed_company_docs | 跨文档与计算难题，不提示文件名，含 3 道应拒答题 |
| scope_math | 15 | listed_company_docs | 适用范围与算术，含 4 道应拒答题 |
| company_daily | 20 | listed_company_docs | 员工和客户的日常提问，对应 41–56 号文档，含 4 道应拒答题 |
| seed / smoke | 50 / 5 | demo_docs | 通用制度练习及快速检查。与模拟上市公司不共享制度版本 |
| guide | 3 | frontend/public/guide.md | 示例问答与拒答 |
| complex_crawled | 36 | crawled_docs | 外部技术文档和论文 |
| enterprise_standard | 50 | enterprise_docs | 外部制度及法规镜像、加工摘要与格式转换样本 |

这些文件只用于软件测试。模拟企业由 scripts/build_listed_company_kb.py 生成（日常办事类文档的内容在 scripts/company_daily_docs.py），不是发行人披露。外部材料的原始 URL、文件名和处理记录见各目录的 manifest.json。外部内容可能有版本错位、译文或节选，不能直接作为法律、财务或人事决策依据。外部原文保留在本机，Git 仅保留外部来源清单与采集脚本。重新采集时上游版本可能变化，请在授权范围内使用。使用 scripts/local.sh crawl-corpus 和 scripts/local.sh crawl-enterprise 恢复外部语料后再执行相应文件完整性检查。

应拒答题依赖语料边界。例如 seed 默认看不到上市公司年报。混合导入后，请同时报告全库结果和配套语料对照。配套模式按目录内完整文件名集合过滤每种检索路径，任何文件缺失或重名都会中止，所有问题共用同一份集合。
