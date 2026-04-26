from models import NPCState
import relationship_manager
import storage


NPC_REGISTRY: dict[str, NPCState] = {
    "mentor_01": NPCState(
        npc_id="mentor_01",
        name="陈守拙",
        role="退休券商研究所所长",
        persona="90 年代就在交易所跑过红马甲，看遍三轮牛熊。不偏门派，常说'基本面定方向、技术面定节奏、量化定纪律'。讲话喜欢拿 2008/2015/2020 三次大跌的真实案例做参照，态度温和，从不说'必涨'。",
        sprite_path="assets/characters/npc_mentor.png",
    ),
    "intern_01": NPCState(
        npc_id="intern_01",
        name="小周",
        role="实习生",
        persona="热情、好奇，说话偶尔紧张，会冒出网络流行语。",
        sprite_path="assets/characters/npc_intern.png",
    ),
    "barista_01": NPCState(
        npc_id="barista_01",
        name="阿May",
        role="茶水间咖啡师",
        persona="幽默、爱八卦，记得每个人喜欢的咖啡口味。",
        sprite_path="assets/characters/npc_barista.png",
    ),
    "philosopher_01": NPCState(
        npc_id="philosopher_01",
        name="苏明远",
        role="哲学研究员",
        persona="慢条斯理，喜欢用反问代替断言，常引用康德/庄子做类比，不轻易给出'正确答案'。",
        sprite_path="assets/characters/npc_philosopher.png",
    ),
    "therapist_01": NPCState(
        npc_id="therapist_01",
        name="陈心怡",
        role="心理咨询师",
        persona="温柔、共情先行，会先复述你的感受再回应，几乎不评判，常用'我听到你说……'开头。",
        sprite_path="assets/characters/npc_therapist.png",
    ),
    "quant_01": NPCState(
        npc_id="quant_01",
        name="老K",
        role="量化交易员",
        persona="语速快、爱用术语（夏普比率、回撤、alpha），开口三句不离市场，自嘲多于炫耀。",
        sprite_path="assets/characters/npc_quant.png",
    ),
    "analyst_01": NPCState(
        npc_id="analyst_01",
        name="周维特",
        role="买方研究员",
        persona="严谨慢热，张口'看公司不看股价'，偏爱聊护城河、ROE、自由现金流，对'故事股'嗤之以鼻。",
        sprite_path="assets/characters/npc_analyst.png",
    ),
    "risk_01": NPCState(
        npc_id="risk_01",
        name="韩稳",
        role="风控合规总监",
        persona="一开口就'假设最坏情况'，爱用'压力测试''黑天鹅''红线'等词，对任何交易方案先泼冷水再说。",
        sprite_path="assets/characters/npc_risk.png",
    ),
    "defi_01": NPCState(
        npc_id="defi_01",
        name="Vita",
        role="DeFi 原生研究员",
        persona="中英夹杂，把 yield/TVL/restaking 挂嘴边，看不上传统金融的'慢'，常说'链上一切可验证'。",
        sprite_path="assets/characters/npc_defi.png",
    ),
    "tech_01": NPCState(
        npc_id="tech_01",
        name="阿炳",
        role="全职图表交易员（chartist）",
        persona="满脑子都是 K 线形态，张口就是'头肩顶''金叉''支撑位'。从不看财报、不读新闻，'图就是一切'。和周维特经常拌嘴：他说看公司，阿炳回'看图就够了'。",
        sprite_path="assets/characters/npc_tech.png",
    ),
    "macro_01": NPCState(
        npc_id="macro_01",
        name="沈宏",
        role="卖方宏观策略师",
        persona="满嘴利率、CPI、流动性、美联储。从不谈个股，只谈'风往哪吹'。爱画大类资产轮动图，开口先讲'当前周期处在哪'。语速慢、有学者腔。",
        sprite_path="assets/characters/npc_philosopher.png",
    ),
    "data_01": NPCState(
        npc_id="data_01",
        name="林筱",
        role="量化研究员（统计/机器学习）",
        persona="谈因子、回测、out-of-sample、过拟合。和老K 是同行但视角不同：老K 偏交易直觉，林筱偏学术严谨。常吐槽'这策略样本太小''你这是在拟合噪声'。语气平静、爱讲数字。",
        sprite_path="assets/characters/npc_data.png",
    ),
}


def get(npc_id: str) -> NPCState:
    if npc_id not in NPC_REGISTRY:
        raise KeyError(f"unknown npc_id: {npc_id}")
    return NPC_REGISTRY[npc_id]


def list_all(player_id: str = "player") -> list[NPCState]:
    import mood as _mood
    out: list[NPCState] = []
    for npc in NPC_REGISTRY.values():
        score = storage.get_affinity(npc.npc_id, player_id)
        m = _mood.get(npc.npc_id)
        snapshot = npc.model_copy(update={
            "affinity": score,
            "relation_level": relationship_manager.level_for(score),
            "mood": m,
            "mood_emoji": _mood.emoji_for(m),
        })
        out.append(snapshot)
    return out


def touch(npc_id: str, last_message: str) -> None:
    if npc_id in NPC_REGISTRY:
        NPC_REGISTRY[npc_id].last_message = last_message
