"""Opt-in public military cooperation topics; never project private planning data."""


COMMITMENT_GUIDANCE = (
    "仍有效的承诺沿用，不必重新签署；只有实际新变化或到期需要调整时才谈更改，"
    "把变化和理由说清。可以提出与当前行动有关的新安全条件，也可以违背承诺，后果由玩家承担。"
)


def round_task(round_id):
    stages = {
        1: ("提出军事协同议题：从你当前愿意公开的目标出发，说明考虑哪个方向、什么时间窗，"
            "能提供或希望对方提供哪些兵力、空中或海上支援，以及你的要价。"
            "不必公开具体军令；若暂不行动，说明缺少什么条件或准备等到何时。"),
        2: ("交换条件：针对上一轮具体提议，说明你接受哪些条件、要改什么、愿意拿什么交换；"
            "若拒绝，说清理由，并在有可行替代时提出另一方向、时间窗或支援方式。"),
        3: ("收束协同：按已看到的前两轮发言和主持追问，明确哪些事项已达成、哪些未达成，"
            "说清你自己下一步准备做什么或等什么；对方未明确答应的事项仍算待确认，不能把沉默当同意。"),
    }
    return (f"这是第{round_id}轮公开沟通。" + stages[round_id] + COMMITMENT_GUIDANCE
            + "同轮发言并行，不能假装看过对手本轮尚不可见的回复；只回应已提供的前轮发言。"
              "合作、拒绝、等待或另作打算都由你决定，不强迫出兵、谈成或指定谁先开战。"
              "局势判断以已提供材料为准，不把大战必然发生当作已证实事实。"
              "不要提交执行动作。输出{country,message}。")


def host_cue(show):
    """Return authored guidance only; private show fields are intentionally unused."""
    if (show or {}).get("meeting_prompt_version") == "interest_v1":
        return ("交易台账：只据public_deals和真实公开发言；没有正式报价，不追数量或价格。"
                "只有正式报价刚因对象连续跨两个游戏回合明确拒绝而新归档，才简短报一次流拍；"
                "archived_turn须是当前游戏回合，refusal_turns须含该回合及其前一回合，且归档理由确为连续拒绝；已报道的不要再报。"
                "旧归档、因公开换价而被接续的报价、未报价议题关闭都不是本次流拍。"
                "同回合微轮不算跨游戏回合，沉默不算接受或拒绝。"
                "已关闭事项不再催回应；只有公开具体条件真实变化才考虑新议题。"
                "能力confirmed仅表示公开接口证据，不保证本次对象、资源或资格；"
                "服务腿和付款腿各自核实，能巡逻不等于能转燃油。"
                "仍有效的承诺保留，不替玩家同意、履约、出兵或安排策略，不索取或披露私信。")
    if (show or {}).get("topic_refusals") is True and (show or {}).get("deal_gavel") is True:
        public = {"deal_gavel": True, "priced_deals": (show or {}).get("priced_deals", False)}
        return host_cue(public) + " active_topics/stopped_topics是独立方向拒绝台账：停止的方向不再催数量；只能在公开具体条件变化后接新topic_id，别把未报价方向关闭说成已有价格流拍。"
    if (show or {}).get("priced_deals") is True and (show or {}).get("deal_gavel") is True:
        return host_cue({"deal_gavel": True}) + " 本场双腿实价：核对服务量与实际交换价，未说明确数字与单位的不算正式报价。服务腿和付款腿能力各自核实；能巡逻不等于能转燃油。"
    if (show or {}).get("deal_gavel") is True:
        return ("以public_deals当前摘要为准：可追问活跃报价的一项实质缺口；已归档就宣布流拍并换话题，不再催数字。"
                "只有报价条件真实变化才谈重开，不把同回合微轮当不同游戏回合，也不从沉默推断拒绝。"
                "明确区别能力已证实与未确认，不把燃油转账等未证实手段当作可执行交换。"
                "只用公开报价及公开归档理由，不索取或披露私信；仍有效的承诺保留，不强迫成交。")
    if (show or {}).get("cooperation_agenda") is not True:
        return ""
    return ("这次把话头放在具体协同上：顺着桌上真实提议，选一个最值得问清的缺口，"
            "问方向、时间窗、兵力或海空支援，或者对方开出的价码。"
            "若有人拒绝，可以问她卡在哪个条件、是否有替代；别替她安排方案。"
            + COMMITMENT_GUIDANCE
            + "不必逐项审问，不替玩家敲定结果，也不催指定国家先开战。"
              "可以接话、调侃或质疑，但不用固定台词或强凑笑点。"
              "只据已给出的公开来源追问，不用未经证实的外部新闻或大战必然发生来催场。")

DEAL_GUIDANCE = (
    "公开报价写清方向、数量与单位、时间窗、交换条件和对象；没有真实报价可不报。"
    "对方拒绝的是方向或交易本身时，不要当作只差一个数字而反复催价。"
    "同一报价被对象连续两个游戏回合明确拒绝后流拍归档；同回合的三轮不算三个回合，沉默不算拒绝。"
    "已归档事项不再追问，除非具体条件真实变化；重开须说明变了什么。仍有效承诺沿用，不强迫成交或出兵。"
    "能力状态以public_deals为准，confirmed仅指接口能力已验，不保证本次对象、航程、资源或资格；"
    "未确认的交换只能作为待核实提议，不能称已可执行；燃油直接转账尤其不能预设可用。"
    "必须输出{country,message,deals}；deals为最多三条的数组，无正式报价或回应时填[]。每条含action、offer_id、quote（message中的逐字原文）。"
    "action=offer时另含target和terms:{direction:方向,quantity:正数,unit:单位,time_window:时间窗,"
    "exchange:交换条件,capability:能力名称}；offer_id用本国-回合-自定编号，沿用报价不得另取编号。"
    "原报价者可用同offer_id、同target、相同条款的offer重申尚未结束的报价，只追加原文记录，不重置拒绝回合或流拍计数。"
    "已归档或已同意的报价不能这样重开；只在正文引用旧事时deals=[]。同ID不能改条件或冒用他人报价。"
    "action=refuse或accept时offer_id引用已看到的对方报价，只有target本人可回应。"
    "action=reopen时用新offer_id，另含target、完整terms、supersedes:原offer_id、"
    "change_reason:message中逐字出现的具体变化理由；至少一项terms真实改变。"
    "accept只记录明确同意，不证明履约，也不自动执行任何游戏动作。"
)


PRICED_DEAL_GUIDANCE = (
    "服务腿与交换腿能力名称优先逐字选public_deals.capability_catalog中的key；目录只说明公开接口证据，未知key仍为unconfirmed。"
    "本场采用双腿实价报价：terms必须在原六字段外另含exchange_quantity:正数、exchange_unit:单位、"
    "exchange_capability:交换腿能力名称。quantity/unit是你提供或索要的服务量，不是对方付款价；"
    "不能把1个巡逻窗口当成资源报价。exchange必须逐字出现在message里，并明确写出与"
    "exchange_quantity完全一致的阿拉伯数字及exchange_unit，例如exchange='要价5万燃油'、"
    "exchange_quantity=5、exchange_unit='万燃油'、exchange_capability='fuel_transfer'。"
    "只说数量由对方报价、待议或只报服务量时还没有正式报价，应deals=[]，不强迫开价或成交。"
    "offer和reopen均须明确实价；不能只在JSON元数据另造正文没说出的价格。"
    "public_deals中capability核实服务腿，exchange_capability独立核实付款/交换腿；"
    "海军巡逻能力已验不等于燃油转账已开放，未确认的付款只能作为待核实条件。"
)


TOPIC_REFUSAL_GUIDANCE = (
    "本场另有未报价议题拒绝台账。公开消息必须额外输出topic_refusals数组（最多三条）。"
    "你明确拒绝对手某个方向，即使尚无实价offer也要登记，不能因deals=[]而漏掉；没有明确拒绝/重开时填[]。"
    "拒绝条目为{action:'refuse',topic_id:稳定ASCII编号,target:被拒绝提议者国家,direction:方向原文,"
    "quote:本人message中逐字出现且包含direction的明确拒绝原文}。不要把他人的拒绝算成自己的，也不把含否定词的一般分析当拒绝。"
    "优先复用public_deals.active_topics/stopped_topics中的topic_id与双方/方向；首次用双方-方向英文简称编号，不能换ID重置计数。"
    "同一对手连续两个游戏回合明确拒绝后列入stopped_topics，停止该方向的追问，不宣称已有价格流拍。"
    "同回合多轮只计一次，沉默或空元数据不表示接受。"
    "只有原提议者公开改变具体条件才能重开：topic_refusals条目改为{action:'reopen',topic_id:新编号,"
    "target:原拒绝者国家,direction:新方向原文,quote:message逐字原文,supersedes:原topic_id,"
    "changed_conditions:{before:旧条件原文,after:不同的新条件原文}}；quote须逐字包含方向和before/after两项。"
    "重开只记录条件变化的公开主张，不替对方答应，不自动产生报价或游戏命令。"
)


def deal_guidance(priced_deals=False, topic_refusals=False):
    return DEAL_GUIDANCE + (PRICED_DEAL_GUIDANCE if priced_deals else "") + (TOPIC_REFUSAL_GUIDANCE if topic_refusals else "")


def deal_round_task(round_id, cooperation=False, *, priced_deals=False, topic_refusals=False):
    base = round_task(round_id) if cooperation else None
    if base is None:
        stages = {1: "有具体报价就亮出条件，没有可说明立场。",
                  2: "回应已经看到的报价，明确接受、拒绝或有实质变化的还价。",
                  3: "收束仍在谈的事项；已流拍的不再催数字，可换方向或结束这个话题。"}
        base = (f"这是第{round_id}轮公开沟通。" + stages[round_id]
                + "同轮发言并行，只回应已提供的前轮发言。不要提交执行动作。输出{country,message}。")
    return base + deal_guidance(priced_deals, topic_refusals)
