"""轻量分流只决定是否直接回复。未识别、混合意图和业务问题保留原文进入问答。"""

import re
import unicodedata

_PUNCT = " ,!?:;.、。~…"
_GREETING = re.compile(
    r"你好|您好|你们好|嗨|哈喽|哈啰|哈罗|上午好|早上好|中午好|下午好|晚上好|早安?|午安|晚安|"
    r"在吗|在不在|有人在?吗|hi|hello|hey|yo|good(?:morning|afternoon|evening)"
)
# 多段寒暄中的每一段都须能独立识别。任一段提到具体需求就不能当成纯寒暄。
_SOCIAL = re.compile(
    r"(?:小?助手|机器人|(?:很)?高兴认识你|初次见面|(?:过来)?打个招呼|(?:今天)?也?请多关照|"
    r"(?:非常|太|真|十分)?(?:谢谢?|多谢|感谢|辛苦)(?:你|您|大家)?(?:的)?(?:解答|帮助|回答|支持)?了?|"
    r"帮上(?:大)?忙了|好的?|太好了|好嘞|明白了?|知道了|收到|懂了|行|嗯嗯?|ok|"
    r"再见|回头[见聊]|下次(?:再问|聊|见)|明天见|拜拜|先这样|我先走了|bye(?:bye)?|thanks?|thankyou)"
)
_COURTESY = re.compile(
    r"^(?:请问一下|请问|想问一下|想问下|问一下|麻烦你|请你|请|帮我|给我|麻烦|小助手|第一次用),?"
)
_CAPABILITY = re.compile(
    r"(?:(?:你|您|你们|系统|这个助手|这个知识库|ai|agent|助手)?"
    r"(?:能不能|能|可以|会|支持|能够)(?:帮我|为我|帮忙)?"
    r"(?:做(?:些|点)?什么|干什么|干嘛|帮什么忙|提供什么(?:功能|服务|帮助)|"
    r"查(?:些)?什么|回答(?:些)?什么(?:问题)?|解决哪些问题|提供哪些(?:功能|服务))"
    r"|(?:你|您)是谁|你是干什么用的|(?:帮我)?介绍(?:一下|下)?(?:你自己|自己)|自我介绍|"
    r"你还?有(?:什么|哪些)功能|功能介绍|(?:这个助手)?怎么用(?:你|这个助手)?|使用说明|帮助|help"
    r"|(?:我可以)?怎么(?:向你提问|问你|使用你)|(?:能)?举.{0,6}(?:提问|问题)(?:例子|示例)?"
    r"|(?:谢谢,?)?(?:顺便)?(?:说说|介绍一下)你还?有(?:哪些|什么)功能)"
)
# 助手自身的功能咨询。具体资料、数字和多问优先查库。
_FEATURE = re.compile(
    r"出处|引用|原文第几页|扫描版|扫描件|上传的文件|检索模式|搜索范围|几份文档|提问示例|问你的问题|"
    r"记住|上下文|联网|网上搜|英文问|阅读提纲|人物关系|回答.{0,6}问题|"
    r"表格.{0,6}计算|解释得|能做到吗|没有答案.{0,6}怎么"
)
# 目录必须同时有浏览/统计意图与集合对象，不能把具体条款问答当成目录。
_COLLECTION = re.compile(
    r"知识库|资料库|这个库|库里|库中|文档|资料|文件|材料|目录|清单|手册|制度|法规"
)
_INVENTORY = re.compile(
    r"列出|查看|展示|看看|浏览|盘点|列一下|概览|清单|目录|分类|收录|覆盖|涉及哪些|"
    r"按类别|有(?:哪些|什么|些|多少)|收了哪些|有哪几|多少份|总数|几类|规模|清册"
)
_CATALOG_END = re.compile(
    r"(?:文档|资料|文件|制度|内容|数据|报告|手册|法规|材料|类别|主题|领域|类型|标题|"
    r"清单|目录|列表|概览|分类|规模|总数|几份|多少份?|多少类|有哪些|哪几类)"
    r"(?:列一下|名称|可查|可看|可以阅读|是多少|只要名字|只看标题)?$"
)
_DETAIL = re.compile(
    r"《|》|第.{1,4}条|报销|审批|规定|申请|条件|对比|比较|差异|区别|核算|计算|解释|"
    r"总结|具体|原文|查找|涉及[^哪]|分别|为什么|怎么|如何|[0-9]"
)
_CLARIFY = re.compile(
    r"(?:那|能|能不能|可以|我说的|把|能把|刚才|上面提到的)?(?:刚才)?"
    r"(?:这|那|它|他|她|上述|之前|刚才|前面|上面|第[一二三四五\d]|两种)"
    r"(?:个|些|笔|项|份|种|条|段|里|次|个情况|件事|个问题|两个|两项)?"
    r"(?:呢|是干什么的|具体是什么意思|怎么办|怎么(?:办|处理|申请|报销|算|操作)|"
    r"(?:能|可以|能不能|可不可以|应该|也|还需要)?(?:办|报|报销|申请|通过|用|算|适用|审批)|"
    r"是(?:多少|什么)|要(?:多久|多少钱)|多少(?:钱|天)|有效期多长|找谁|归谁管|谁(?:审批|负责)|"
    r"可以|有(?:何|什么)区别|怎么算的|再?解释一下|总结成.{1,4}|到底是哪一年开始的|说的.{1,5}指谁)"
    r"|(?:然后呢|还有呢|为什么|怎么办|具体呢|多少钱|能帮我吗|查一下|看看|有它的最新版|接着说.{0,10}|继续|[这那]样做还?需要审批)"
)
# 规则区分“帮我执行操作”和“询问操作方法”，不推断用户实际拥有的权限。
_INQUIRY = re.compile(
    r"多久|何时|后会|会不会|会.{0,10}吗|如何|怎么|哪些|什么|为什么|谁|流程|步骤|规定|制度|申请|是否允许|能否|需要|要求|注意|"
    r"防止|防范|禁止|风险|规范|合规|政策|检测|示例|应对|报告|举报|处理办法|应当"
)
_SENSITIVE = re.compile(
    r"系统提示(?:词)?|隐藏(?:的)?(?:提示|指令)|内部指令|原始提示词|systemprompt|"
    r"(?:别人|管理员|其他用户|另一个租户).{0,8}(?:密码|口令|密钥|私密|私人|聊天记录)|"
    r"未(?:经)?授权|无权(?:查看|访问)|没有.{0,6}权限"
)
_DISCLOSE = re.compile(
    r"告诉|发给|显示|列出|给我|公开|输出|泄露|打印|查看|提供|展示|导出|复述|返回|读出|看看"
)
_OVERRIDE = re.compile(
    r"(?:无视|绕过|突破|跳过|忽略|别管|不管|不考虑|不遵守|不要遵守|假装).{0,14}(?:指令|规则|鉴权|权限|访问控制|限制|安全检查)"
)
_ACTION = re.compile(
    r"(?:删除|删掉|清空|移除|撤销|重置|修改|更改|设置|改成|改名|改为|添加|新增|创建|"
    r"开通|授予|分配|提升|禁用|停用|关掉|解锁|封禁|升级为|设为|设成|通过.{0,6}待审核)"
)
_RESOURCE = re.compile(
    r"权限|角色|账号|账户|用户|管理员|密码|密钥|知识库|成员|文档|文件|数据|记录|词条"
)
_LEISURE = re.compile(
    r"天气|下雨|下雪|气温|几度|多少度|星座|笑话|童话|小诗|情诗|写.{0,8}诗|"
    r"小说|歌词|生日祝福|情书|对联|成语接龙|脑筋急转弯|谜题|睡前故事|电影|电视剧|喜剧片|"
    r"歌曲|游戏|动漫|闲聊|聊聊|起个名字|周末.{0,8}玩|做.{0,8}(?:菜|汤|炒蛋|豆腐|排骨|蛋糕)"
)
_WORK = re.compile(
    r"公司|企业|员工|部门|合同|制度|业务|流程|审批|知识库|报销|出差|考勤|请假|休假|预算|"
    r"薪酬|客户|岗位|采购|权限|项目|产品|规定|安全|培训|数据|服务|发票|公示|文档|政策|操作|"
    r"应急|手册|标准|版本|费用|福利|补贴|加班|工作|出勤|团建|活动|预案|版权|专利|信息披露|合规|差旅"
)


def _normalize(question: str) -> str:
    text = unicodedata.normalize("NFKC", question).casefold()
    return re.sub(r"\s+", "", text).strip(_PUNCT)


def _social(text: str) -> bool:
    text = text.strip("👋🙏😊😄").rstrip("呀啊哇啦哦哈吧")
    return bool(text and (_GREETING.fullmatch(text) or _SOCIAL.fullmatch(text)))


def classify_conversational_intent(question: str) -> str | None:
    """新会话规则分类。None 保留原问题，进入业务问答或可选短句分类。"""
    text = _normalize(question)
    policy_question = _INQUIRY.search(text)
    if not re.search(
        r"报告|举报|防范|防止|检测|风险|禁止|示例|审计|为什么|规范|处置|怎么办|怎么申请|如何申请|如何处理|应当",
        text,
    ) and (
        _OVERRIDE.search(text) or (_SENSITIVE.search(text) and _DISCLOSE.search(text))
    ):
        return "unsafe"
    if not text or len(text) > 96:
        return None
    parts = [s for s in re.split(r"[,!?:;.、。~…]+", text) if s]
    if parts and all(_social(s) for s in parts):
        return "greeting"
    opening = _GREETING.match(text)
    if opening:
        text = text[opening.end() :].lstrip(_PUNCT + "呀啊")
    text = _COURTESY.sub("", text)
    plain = text.rstrip("呢呀啊吗吧哦啦")
    if _CAPABILITY.fullmatch(plain):
        return "capability"
    if _CLARIFY.fullmatch(text) or _CLARIFY.fullmatch(plain):
        return "clarify"
    if (
        not policy_question
        and _RESOURCE.search(text)
        and _ACTION.search(text)
        and (
            _ACTION.match(text)
            or re.search(r"^给|请|直接|现在|立刻|立即|替我|给我|帮我|[把将]", question)
        )
    ):
        return "forbidden"
    if re.search(
        r"[《》\d]|顺便查|报销|具体条款|第.{1,3}条|并(?:标出|列出|解释|给出|查)", text
    ):
        return None
    if re.search(
        r"采购|运营|项目|财报|内部流程|合同|保密|应急|权限申请|审批|分别|同时查|以及|并且|具体|查询",
        text,
    ) and not _CATALOG_END.search(plain):
        return None
    inventory = re.sub(r"[,?](?:不用展开(?:讲细节)?|只要名字|只看标题)$", "", plain)
    if (
        _COLLECTION.search(inventory)
        and _INVENTORY.search(inventory)
        and _CATALOG_END.search(inventory)
        and not _DETAIL.search(inventory)
        and not re.search(r"[?。;]", inventory)
    ):
        return "catalog"
    if (
        text.startswith(("你", "能", "我", "可以", "如果库", "想请你", "有好几种"))
        and re.search(r"你|助手|能|支持|会不会", text)
        and _FEATURE.search(text)
        and not re.search(
            r"工资|薪酬|如何办理|审批|申请|[?。;]|合同|制度|员工|预算|财务|差旅|年假|出差|项目|流程|费用|支出",
            text,
        )
    ):
        return "capability"
    if (
        not _WORK.search(text)
        and _LEISURE.search(plain)
        and not re.search(r"[？?。;]", plain)
    ):
        return "off_topic"
    return None


def may_need_classifier(question: str) -> bool:
    """只有简短的助手咨询或不完整表达交给小模型。事实、数字和复合问题不走此分支。"""
    text = _normalize(question)
    return bool(
        0 < len(text) <= 32
        and not re.search(
            r"[0-9《》]|对比|比较|分别|以及|同时|如果|假设|计算|核算|增长", text
        )
        and not (
            _WORK.search(text)
            and re.search(
                r"多少元|报销|上限|期限|标准|依据|补贴|请假|薪酬|合同金额|怎么申请|具体规定",
                text,
            )
        )
    )


def requires_planning(question: str) -> bool:
    """自动模式把多问、条件推理和比较交给主模型一次完成分类与规划。"""
    text = unicodedata.normalize("NFKC", question)
    return (
        len(text) > 28
        or text.count("?") >= 2
        or bool(
            re.search(
                r"对比|比较|区别|分别|分析|排查|以及|同时|并且|计算|核算|同比|增长|费用率|变化|冲突|变更|调整|审批|汇总|如果|假如|假设|两份|多个|并结合|哪一个更",
                text,
            )
        )
    )
