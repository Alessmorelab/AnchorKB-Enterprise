"""抓取标准企业知识库真实公开语料（法务合规 + HR制度 + 财务年报PDF + 内控采购/安全手册 + DOCX）。

覆盖企业知识库四大核心形态与全部四种文件格式（PDF / DOCX / HTML / Markdown）：
1. 中国国家核心企业法律与行政法规（LawRefBook 公开法律原文，带精确条款号与生效日期）
2. 大型科技企业公开运营手册（GitLab Handbook：审批授权矩阵、差旅报销、采购流程、数据分级、安全响应、试用期与休假）
3. 上市公司公开中文财务报告 PDF（腾讯 2025 年报 / 2026 中期报告、小米 2024 业绩公告，含真实复杂跨页财务表格）
4. 企业标准办公 DOCX（由真实抓取的《国务院关于实施〈公司法〉注册资本登记管理制度的规定》与《企业内控合规速查手册》排版生成带表格 DOCX）
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import quote

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "backend/app/evaluation/datasets/enterprise_docs"


@dataclass(frozen=True)
class EnterpriseDocSpec:
    filename: str
    url: str
    department: str  # legal / hr / finance / security / governance
    permission_tags: list[str]  # [] = 全员公开, ["hr"] / ["finance"] / ["legal"] / ["security"]
    description: str
    pdf_page_limit: int | None = None  # 对超长 200+ 页年报保留完整原件并另存前 N 页核心经营与财报摘要供快速入库


def _law_url(rel_path: str) -> str:
    return "https://raw.githubusercontent.com/LawRefBook/Laws/master/" + quote(
        rel_path, safe="/"
    )


def _gitlab_url(rel_path: str) -> str:
    return (
        "https://gitlab.com/gitlab-com/content-sites/handbook/-/raw/main/content/handbook/"
        + rel_path
    )


SOURCES: list[EnterpriseDocSpec] = [
    # === 一、企业合规、法务与劳动人事国家法律全文（Markdown）===
    EnterpriseDocSpec(
        filename="中华人民共和国劳动合同法(2012修正).md",
        url=_law_url("社会法/劳动合同法(2012-12-28).md"),
        department="hr",
        permission_tags=[],
        description="劳动合同订立、试用期上限、解除终止、经济补偿 N/2N、竞业限制与劳务派遣",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国劳动法(2018修正).md",
        url=_law_url("社会法/劳动法(2018-12-29).md"),
        department="hr",
        permission_tags=[],
        description="工作时间、加班工资倍数（150%/200%/300%）、休息休假与女职工保护",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国个人信息保护法(2021).md",
        url=_law_url("行政法/个人信息保护法(2021-08-20).md"),
        department="legal",
        permission_tags=["legal", "security"],
        description="敏感个人信息处理、跨境传输、数据主体权利与最高 5000 万/5% 营业额罚则",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国数据安全法(2021).md",
        url=_law_url("行政法/数据安全法(2021-06-10).md"),
        department="legal",
        permission_tags=["legal", "security"],
        description="数据分类分级保护、重要数据风险评估、数据安全负责人与违规处罚",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国网络安全法(2025修正).md",
        url=_law_url("行政法/网络安全法(2025-10-28).md"),
        department="security",
        permission_tags=["legal", "security"],
        description="等保制度、关键信息基础设施、日志留存不少于六个月与 2025 最新修订罚则",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国公司法(2023修订).md",
        url=_law_url("民法商法/公司法(2023-12-29).md"),
        department="governance",
        permission_tags=["legal", "finance"],
        description="2024-07-01 施行新公司法：五年认缴出资期限、审计委员会、股东知情权与董监高责任",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国会计法(2024修正).md",
        url=_law_url("经济法/会计法(2024-06-28).md"),
        department="finance",
        permission_tags=["finance", "legal"],
        description="2024 最新修正会计法：电子会计凭证、内部会计监督、财务造假法律责任",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国招标投标法(2017修正).md",
        url=_law_url("民法商法/招标投标法(2017-12-27).md"),
        department="finance",
        permission_tags=["finance", "legal"],
        description="必须招标范围、开标评标委员会构成、中标公示与串通投标法律责任",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国反不正当竞争法(2025修订).md",
        url=_law_url("经济法/反不正当竞争法(2025-06-27).md"),
        department="legal",
        permission_tags=["legal"],
        description="商业秘密保护、商业贿赂、虚假宣传与 2025 最新网络不正当竞争条款",
    ),
    EnterpriseDocSpec(
        filename="国务院公司法注册资本登记管理规定(2024).md",
        url=_law_url("行政法规/国务院关于实施《公司法》注册资本登记管理制度的规定(2024-07-01).md"),
        department="governance",
        permission_tags=["legal", "finance"],
        description="存量公司出资期限过渡期（3年调整期）与明显异常出资监管规则",
    ),
    # === 一（续）、财税、知识产权、市场监管与安全生产国家法律（21部，Markdown）===
    EnterpriseDocSpec(
        filename="中华人民共和国企业所得税法(2018修正).md",
        url=_law_url("经济法/企业所得税法(2018-12-29).md"),
        department="finance",
        permission_tags=["finance", "legal"],
        description="企业所得税税率（25%/高新15%）、应纳税所得额、研发费用加计扣除与税收优惠",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国个人所得税法(2018修正).md",
        url=_law_url("经济法/个人所得税法(2018-08-31).md"),
        department="hr",
        permission_tags=["hr", "finance"],
        description="综合所得起征点、专项附加扣除、代扣代缴与汇算清缴规则",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国增值税法(2024).md",
        url=_law_url("经济法/增值税法(2024-12-25).md"),
        department="finance",
        permission_tags=["finance", "legal"],
        description="2024 最新通过增值税法：税率档次、进项税额抵扣与留抵退税",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国税收征收管理法(2015修正).md",
        url=_law_url("经济法/税收征收管理法(2015-04-24).md"),
        department="finance",
        permission_tags=["finance", "legal"],
        description="税务登记、账簿凭证管理、税款滞纳金与税务稽查法律责任",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国审计法(2021修正).md",
        url=_law_url("经济法/审计法(2021-10-23).md"),
        department="finance",
        permission_tags=["finance", "legal"],
        description="审计监督权限、内部审计指导与财务收支合规审查",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国社会保险法(2018修正).md",
        url=_law_url("社会法/社会保险法(2018-12-29).md"),
        department="hr",
        permission_tags=[],
        description="养老、医疗、工伤、失业、生育五险缴费义务与待遇享受条件",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国工会法(2021修正).md",
        url=_law_url("社会法/工会法(2021-12-24).md"),
        department="hr",
        permission_tags=["hr"],
        description="企业工会组织建设、民主管理、职工代表大会与工会经费规定",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国安全生产法(2021修正).md",
        url=_law_url("社会法/安全生产法(2021-06-10).md"),
        department="governance",
        permission_tags=[],
        description="生产经营单位主体责任、安全培训、隐患排查治理与事故应急救援",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国职业病防治法(2018修正).md",
        url=_law_url("社会法/职业病防治法(2018-12-29).md"),
        department="hr",
        permission_tags=["hr"],
        description="劳动过程防护、职业健康检查、职业病诊断与用人单位保障责任",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国专利法(2020修正).md",
        url=_law_url("民法商法/专利法(2020-10-17).md"),
        department="legal",
        permission_tags=["legal"],
        description="职务发明创造归属、专利授权条件、保护期限与惩罚性赔偿",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国著作权法(2020修正).md",
        url=_law_url("民法商法/著作权法(2020-11-11).md"),
        department="legal",
        permission_tags=["legal"],
        description="软件与职务作品著作权归属、合理使用边界与侵权赔偿规则",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国商标法(2026修订).md",
        url=_law_url("民法商法/商标法(2026-06-26).md"),
        department="legal",
        permission_tags=["legal"],
        description="2026 最新商标法：商标注册、使用许可、驰名商标保护与侵权责任",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国电子签名法(2019修正).md",
        url=_law_url("民法商法/电子签名法(2019-04-23).md"),
        department="legal",
        permission_tags=["legal"],
        description="数据电文书面效力、可靠电子签名条件与电子合同认证规范",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国电子商务法(2018).md",
        url=_law_url("民法商法/电子商务法(2018-08-31).md"),
        department="legal",
        permission_tags=["legal"],
        description="电商平台合规义务、电子发票、算法推荐与消费者权益保护",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国消费者权益保护法(2013修正).md",
        url=_law_url("民法商法/消费者权益保护法(2013-10-25).md"),
        department="legal",
        permission_tags=["legal"],
        description="七日无理由退货、欺诈退一赔三与消费者个人信息保护规则",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国反垄断法(2022修正).md",
        url=_law_url("经济法/反垄断法(2022-06-24).md"),
        department="legal",
        permission_tags=["legal"],
        description="垄断协议、滥用市场支配地位、经营者集中申报与平台算法反垄断",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国产品质量法(2018修正).md",
        url=_law_url("经济法/产品质量法(2018-12-29).md"),
        department="legal",
        permission_tags=["legal"],
        description="产品质量检验、生产者销售者质量义务与缺陷产品损害赔偿",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国价格法(1997).md",
        url=_law_url("经济法/价格法(1997-12-29).md"),
        department="finance",
        permission_tags=["finance", "legal"],
        description="明码标价、禁止价格欺诈与不正当价格行为监管",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国广告法(2021修正).md",
        url=_law_url("行政法/广告法(2021-04-29).md"),
        department="legal",
        permission_tags=["legal"],
        description="广告合规准则、禁用绝对化用语、互联网弹窗广告与虚假广告罚则",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国保守国家秘密法(2024修订).md",
        url=_law_url("行政法/保守国家秘密法(2024-02-27).md"),
        department="security",
        permission_tags=["security", "legal"],
        description="2024 新保密法：密级划分、网络信息保密管理与涉密人员脱密期",
    ),
    EnterpriseDocSpec(
        filename="中华人民共和国证券法(2019修订).md",
        url=_law_url("民法商法/证券法(2019-12-28).md"),
        department="governance",
        permission_tags=["legal", "finance"],
        description="上市公司信息披露、内幕交易禁止、投资者保护与欺诈发行重罚",
    ),
    # === 二、大型科技公司真实公开企业内部运营手册（GitLab Handbook，Markdown）===
    EnterpriseDocSpec(
        filename="企业资金使用与费用原则-SpendingCompanyMoney.md",
        url=_gitlab_url("finance/spending-company-money.md"),
        department="finance",
        permission_tags=[],
        description="真实企业资金使用核心原则、预算责任与员工支出合规准则",
    ),
    EnterpriseDocSpec(
        filename="企业访问控制与权限管理制度-AccessManagement.md",
        url=_gitlab_url("security/security-and-technology-policies/access-management-policy.md"),
        department="security",
        permission_tags=["security", "legal"],
        description="真实企业最小权限原则、账号审批、定期权限复核与离职撤权策略",
    ),
    EnterpriseDocSpec(
        filename="企业差旅与费用报销制度-Expenses.md",
        url=_gitlab_url("finance/expenses.md"),
        department="finance",
        permission_tags=[],
        description="真实企业费用报销范围、票据要求、审批时限与办公设备津贴政策",
    ),
    EnterpriseDocSpec(
        filename="企业采购与供应商审批流程-Procurement.md",
        url=_gitlab_url("finance/procurement/_index.md"),
        department="finance",
        permission_tags=["finance", "legal"],
        description="真实企业采购申请、安全/法务评审、PO 签发与供应商准入流程",
    ),
    EnterpriseDocSpec(
        filename="企业数据分级分类标准-DataClassification.md",
        url=_gitlab_url("security/policies_and_standards/data-classification-standard.md"),
        department="security",
        permission_tags=["security", "legal"],
        description="真实企业数据密级标准（RED/ORANGE/YELLOW/GREEN）与访问/存储控制要求",
    ),
    EnterpriseDocSpec(
        filename="企业安全应急响应手册-IncidentResponse.md",
        url=_gitlab_url("security/security-operations/sirt/sec-incident-response.md"),
        department="security",
        permission_tags=["security"],
        description="真实企业安全事件分级（S1-S4）、SIRT 响应 SLA 与升级通报流程",
    ),
    EnterpriseDocSpec(
        filename="企业记录留存与销毁标准-RecordsRetention.md",
        url=_gitlab_url("security/policies_and_standards/records-retention-deletion.md"),
        department="legal",
        permission_tags=["legal", "security"],
        description="真实企业各类财务/HR/法务/系统日志记录的保存年限与合规销毁规则",
    ),
    EnterpriseDocSpec(
        filename="企业试用期与雇佣合同政策-Probation.md",
        url=_gitlab_url("people-group/contracts-probation-periods.md"),
        department="hr",
        permission_tags=["hr"],
        description="真实跨国企业不同国家/地区员工试用期时长、评估与续签规则",
    ),
    EnterpriseDocSpec(
        filename="企业休假与缺勤管理制度-LeaveTypes.md",
        url=_gitlab_url("people-group/time-off-and-absence/leave-types.md"),
        department="hr",
        permission_tags=[],
        description="真实企业年假、病假、育儿假、丧假及各类带薪/无薪假审批规则",
    ),
    # === 二（续）、安全标准、变更审计、财务出差与人力合规手册（20份，Markdown）===
    EnterpriseDocSpec(
        filename="企业密码安全标准-PasswordStandard.md",
        url=_gitlab_url("security/policies_and_standards/password-standard.md"),
        department="security",
        permission_tags=["security"],
        description="企业密码复杂度、MFA 多因素认证、密码管理器与轮换规范",
    ),
    EnterpriseDocSpec(
        filename="企业密码学与加密标准-CryptographicStandard.md",
        url=_gitlab_url("security/policies_and_standards/cryptographic-standard.md"),
        department="security",
        permission_tags=["security"],
        description="传输加密 TLS、静态加密算法、密钥长度与 KMS 密钥托管标准",
    ),
    EnterpriseDocSpec(
        filename="企业令牌与凭证管理标准-TokenManagement.md",
        url=_gitlab_url("security/policies_and_standards/token-management-standard.md"),
        department="security",
        permission_tags=["security"],
        description="API Token 生命周期、最小作用域、过期策略与泄露吊销标准",
    ),
    EnterpriseDocSpec(
        filename="企业安全日志采集标准-SecurityLogging.md",
        url=_gitlab_url("security/policies_and_standards/security-logging-standard.md"),
        department="security",
        permission_tags=["security"],
        description="核心系统安全日志必备字段、脱敏规则与集中审计存储规范",
    ),
    EnterpriseDocSpec(
        filename="企业物理资产安全标准-PhysicalSecurity.md",
        url=_gitlab_url("security/policies_and_standards/physical-security-standard-for-company-assets.md"),
        department="security",
        permission_tags=["security"],
        description="公司笔记本与移动设备磁盘加密、丢失上报与报废清零标准",
    ),
    EnterpriseDocSpec(
        filename="企业安全研发周期标准-SDLCStandard.md",
        url=_gitlab_url("security/policies_and_standards/software-development-lifecycle-standard.md"),
        department="security",
        permission_tags=["security"],
        description="安全代码评审、依赖漏洞扫描、威胁建模与上线安全卡点标准",
    ),
    EnterpriseDocSpec(
        filename="企业审计日志管理政策-AuditLoggingPolicy.md",
        url=_gitlab_url("security/security-and-technology-policies/audit-logging-policy.md"),
        department="security",
        permission_tags=["security", "legal"],
        description="审计日志防篡改、时钟同步与合规审阅政策",
    ),
    EnterpriseDocSpec(
        filename="企业生产变更管理政策-ChangeManagement.md",
        url=_gitlab_url("security/security-and-technology-policies/change-management-policy.md"),
        department="security",
        permission_tags=["security"],
        description="生产变更分级审批、回滚预案与紧急变更事后复核规范",
    ),
    EnterpriseDocSpec(
        filename="企业渗透测试管理政策-PenetrationTesting.md",
        url=_gitlab_url("security/security-and-technology-policies/penetration-testing-policy.md"),
        department="security",
        permission_tags=["security"],
        description="年度第三方渗透测试范围、高危漏洞修复 SLA 与复测闭环",
    ),
    EnterpriseDocSpec(
        filename="企业研发安全治理政策-SDLCPolicy.md",
        url=_gitlab_url("security/security-and-technology-policies/software-development-lifecycle-policy.md"),
        department="security",
        permission_tags=["security"],
        description="软件研发全生命周期安全职责划分与环境隔离要求",
    ),
    EnterpriseDocSpec(
        filename="企业受控文档审批与例外流程-ControlledDocument.md",
        url=_gitlab_url("security/controlled-document-procedure.md"),
        department="governance",
        permission_tags=["legal", "security"],
        description="企业制度文档版本控管、年度评审、审批签发与例外申请流程",
    ),
    EnterpriseDocSpec(
        filename="企业反骚扰与职场行为政策-AntiHarassment.md",
        url=_gitlab_url("people-group/anti-harassment.md"),
        department="hr",
        permission_tags=[],
        description="职场反骚扰红线、匿名举报渠道、调查程序与反报复保护",
    ),
    EnterpriseDocSpec(
        filename="企业员工IT资源合规使用政策-PeopleAUP.md",
        url=_gitlab_url("people-group/acceptable-use-policy.md"),
        department="hr",
        permission_tags=[],
        description="公司设备、邮箱、账号与生成式 AI 工具的员工合规使用准则",
    ),
    EnterpriseDocSpec(
        filename="企业直接责任人制度-DRI.md",
        url=_gitlab_url("people-group/directly-responsible-individuals.md"),
        department="governance",
        permission_tags=[],
        description="企业决策直接责任人（DRI）权责边界、协作与升级机制",
    ),
    EnterpriseDocSpec(
        filename="企业各类假期细则-TimeOffTypes.md",
        url=_gitlab_url("people-group/time-off-and-absence/time-off-types.md"),
        department="hr",
        permission_tags=[],
        description="年假、公众假期、志愿假、考试假与休假交接报备细则",
    ),
    EnterpriseDocSpec(
        filename="企业休假文化与排班指引-TimeAwayPhilosophy.md",
        url=_gitlab_url("people-group/time-off-and-absence/time-away-philosophy.md"),
        department="hr",
        permission_tags=[],
        description="休假前工作交接清单、代理责任人与休假覆盖规范",
    ),
    EnterpriseDocSpec(
        filename="企业商旅预订与出差政策-Travel.md",
        url=_gitlab_url("finance/travel/_index.md"),
        department="finance",
        permission_tags=[],
        description="机票舱位、酒店预订平台、国际差旅保险与签证费用政策",
    ),
    EnterpriseDocSpec(
        filename="企业应付账款与发票结算流程-AccountsPayable.md",
        url=_gitlab_url("finance/accounts-payable/_index.md"),
        department="finance",
        permission_tags=["finance"],
        description="供应商发票提交、三单匹配（PO/收货/发票）与付款周期规范",
    ),
    EnterpriseDocSpec(
        filename="企业平台合规使用条款-LegalAUP.md",
        url=_gitlab_url("legal/acceptable-use-policy.md"),
        department="legal",
        permission_tags=["legal"],
        description="法务可接受使用条款：禁止滥用、违规内容处置与合规声明",
    ),
    EnterpriseDocSpec(
        filename="企业AI功能合规使用条款-AITermsV4.md",
        url=_gitlab_url("legal/ai-functionality-terms-v4.md"),
        department="legal",
        permission_tags=["legal", "security"],
        description="企业 AI 功能数据使用边界、输入输出归属、训练排除与合规条款 v4",
    ),
    # === 三、上市公司公开中文财务报告 PDF（真实复杂跨页财务表格 + 原页金框溯源）===
    EnterpriseDocSpec(
        filename="腾讯控股-2024年度报告核心财务与经营摘要.pdf",
        url="https://static.www.tencent.com/uploads/2025/04/08/0706a9085e70140122364ded872455ca.pdf",
        department="finance",
        permission_tags=["finance"],
        description="腾讯控股（00700）2024 年度报告官方中文 PDF（保留完整原件，同时切出前 35 页核心财务概要与管理层讨论分析用于跨年度对比评测）",
        pdf_page_limit=35,
    ),
    EnterpriseDocSpec(
        filename="腾讯控股-2025年度报告核心财务与经营摘要.pdf",
        url="https://static.www.tencent.com/uploads/2026/04/09/5c38a9ec3c5695da42c1534d63e4be0b.pdf",
        department="finance",
        permission_tags=["finance"],
        description="腾讯控股（00700）2025 年度报告官方中文 PDF（保留完整原件，同时切出前 35 页核心财务摘要与管理层讨论分析用于评测入库）",
        pdf_page_limit=35,
    ),
    EnterpriseDocSpec(
        filename="腾讯控股-2026中期报告核心财务摘要.pdf",
        url="https://www.tencent.com/wp-content/uploads/2026/08/C700_IR.pdf",
        department="finance",
        permission_tags=["finance"],
        description="腾讯控股（00700）2026 中期报告官方中文 PDF（保留完整原件，同时切出前 30 页核心业绩与中期财务报表用于评测入库）",
        pdf_page_limit=30,
    ),
]


def _slice_pdf_pages(raw_bytes: bytes, max_pages: int) -> tuple[bytes, int, int]:
    """用 pypdfium2 无损保留前 max_pages 页（原样保留排版、字体、边框表格与坐标）。"""
    import io
    import pypdfium2 as pdf

    with pdf.PdfDocument(raw_bytes) as src:
        total = len(src)
        if total <= max_pages:
            return raw_bytes, total, total
        dst = pdf.PdfDocument.new()
        dst.import_pages(src, pages=list(range(max_pages)))
        buf = io.BytesIO()
        dst.save(buf)
        dst.close()
        return buf.getvalue(), total, max_pages


def _build_enterprise_docx(out_dir: Path) -> dict | None:
    """将抓取的《国务院关于实施〈公司法〉注册资本登记管理制度的规定》与《企业内控合规速查表》
    排版生成真实 Word DOCX 文档（含多级标题与 Word 表格），用于验证 DOCX 解析链路。
    """
    try:
        from docx import Document as DocxDocument
    except ImportError:
        return None

    src_md = out_dir / "国务院公司法注册资本登记管理规定(2024).md"
    if not src_md.exists():
        return None

    doc = DocxDocument()
    doc.add_heading("企业合规执行指引：公司法注册资本登记与跨部门审批对照表（DOCX 模板）", level=0)
    doc.add_paragraph(
        "生效日期：2024-07-01 | 归口部门：法务合规部、财务部 | 密级：内部公开（legal / finance）"
    )
    doc.add_heading("一、跨部门合规与内控职责对照表", level=1)
    table = doc.add_table(rows=1, cols=4)
    hdr = table.rows[0].cells
    hdr[0].text = "业务事项"
    hdr[1].text = "适用法规 / 制度"
    hdr[2].text = "归口审批部门"
    hdr[3].text = "关键合规时限 / 红线"
    rows = [
        ("有限责任公司注册资本认缴出资", "《公司法(2023修订)》及国务院登记规定", "法务合规部、财务部", "自公司成立之日起五年内缴足；存量公司设3年过渡期"),
        ("个人信息与敏感数据跨境传输", "《个人信息保护法》《数据安全法》", "信息安全部、法务合规部", "需通过安全评估/标准合同，违规最高罚5000万元或年营业额5%"),
        ("网络运行日志留存与安全事件上报", "《网络安全法(2025修正)》及 SIRT 应急手册", "信息安全部", "网络日志留存不少于六个月，S1 级事件立即升级通报"),
        ("劳动合同试用期与解除补偿", "《劳动合同法(2012修正)》《劳动法》", "人力资源部", "3年以上固定期限合同试用期不超过6个月；法定节假日加班300%工资"),
        ("电子会计凭证与财务内部监督", "《会计法(2024修正)》", "财务部、内审部", "不得伪造变造会计凭证，电子凭证与纸质凭证同等效力"),
    ]
    for r in rows:
        cells = table.add_row().cells
        for i, val in enumerate(r):
            cells[i].text = val

    doc.add_heading("二、国务院关于实施《中华人民共和国公司法》注册资本登记管理制度的规定（全文）", level=1)
    for line in src_md.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            doc.add_heading(s.lstrip("# "), level=2)
        else:
            doc.add_paragraph(s)

    target = out_dir / "企业合规执行指引与公司法注册资本规定.docx"
    doc.save(target)
    data = target.read_bytes()
    return {
        "filename": target.name,
        "url": "generated-from-crawled-regulation",
        "department": "governance",
        "permission_tags": ["legal", "finance"],
        "description": "企业标准 Word DOCX 文档（含多级标题、跨部门合规表格及 2024 国务院注册资本登记规定原文）",
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "status": "generated-docx",
    }


def crawl(out_dir: Path, force: bool = False) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_full_dir = out_dir / "raw_full_reports"
    raw_full_dir.mkdir(exist_ok=True)

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        "Accept": "*/*",
    }
    records: list[dict] = []
    with httpx.Client(headers=headers, timeout=90.0, follow_redirects=True) as client:
        for spec in SOURCES:
            target = out_dir / spec.filename
            if target.exists() and target.stat().st_size > 0 and not force:
                data = target.read_bytes()
                status = "cached"
            else:
                t0 = time.perf_counter()
                try:
                    res = client.get(spec.url)
                    res.raise_for_status()
                except Exception as exc:
                    print(f"[SKIP] {spec.filename}: {exc}", file=sys.stderr)
                    continue
                raw = res.content
                if spec.pdf_page_limit and spec.filename.endswith(".pdf"):
                    (raw_full_dir / spec.filename).write_bytes(raw)
                    data, orig_pages, kept_pages = _slice_pdf_pages(raw, spec.pdf_page_limit)
                    dt = time.perf_counter() - t0
                    status = f"fetched ({dt:.1f}s, {kept_pages}/{orig_pages}p; full saved)"
                else:
                    data = raw
                    dt = time.perf_counter() - t0
                    status = f"fetched ({dt:.1f}s)"
                target.write_bytes(data)

            rec = {
                **asdict(spec),
                "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "status": status,
            }
            records.append(rec)
            print(
                f"[OK] [{spec.department:10s}] {spec.filename:44s} "
                f"{len(data)/1024:7.1f} KB  {status}",
                flush=True,
            )

    docx_rec = _build_enterprise_docx(out_dir)
    if docx_rec:
        records.append(docx_rec)
        print(
            f"[OK] [{'governance':10s}] {docx_rec['filename']:44s} "
            f"{docx_rec['size_bytes']/1024:7.1f} KB  {docx_rec['status']}",
            flush=True,
        )

    manifest = {
        "corpus_name": "enterprise_standard",
        "total_files": len(records),
        "total_bytes": sum(r["size_bytes"] for r in records),
        "departments": sorted({r["department"] for r in records}),
        "files": records,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"\n企业级标准语料抓取完成：共 {manifest['total_files']} 份文档，"
        f"总计 {manifest['total_bytes']/1024/1024:.2f} MB -> {out_dir}"
    )
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="抓取企业知识库标准公开语料")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    crawl(args.out, force=args.force)


if __name__ == "__main__":
    main()
