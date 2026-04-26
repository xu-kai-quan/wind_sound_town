from collections import defaultdict, deque
from typing import Deque

from anthropic import Anthropic

from config import settings
from logger import get_logger
from models import NPCState
import storage


log = get_logger()


class _LLM:
    def __init__(self) -> None:
        self._client: Anthropic | None = None

    def client(self) -> Anthropic:
        if self._client is None:
            if not settings.anthropic_api_key:
                raise RuntimeError("ANTHROPIC_API_KEY is not configured")
            kwargs: dict = {"api_key": settings.anthropic_api_key}
            if settings.anthropic_base_url:
                kwargs["base_url"] = settings.anthropic_base_url
            self._client = Anthropic(**kwargs)
        return self._client

    def chat(self, system: str, history: list[dict[str, str]], user_msg: str, max_tokens: int = 512) -> str:
        messages = list(history) + [{"role": "user", "content": user_msg}]
        resp = self.client().messages.create(
            model=settings.anthropic_model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
        )
        chunks = [b.text for b in resp.content if getattr(b, "type", "") == "text"]
        return "".join(chunks).strip() or "..."


_llm = _LLM()


def batch_reply(items: list[dict]) -> dict[str, str]:
    """Batch-generate NPC replies in a single LLM call (15.2.4 light-load mode).

    items: list of {npc_id, npc_name, npc_role, npc_persona, message, history_text}
    Returns: {npc_id: reply_text}

    LLM 失败/解析失败时，返回该 NPC 的 fallback 文案（保持每条 NPC 都有回复）。
    """
    if not items:
        return {}
    import json as _json

    parts = []
    for i, it in enumerate(items, 1):
        h = it.get("history_text") or "（无历史）"
        parts.append(
            f"--- NPC #{i} ---\n"
            f"id: {it['npc_id']}\n"
            f"name: {it['npc_name']}\n"
            f"role: {it['npc_role']}\n"
            f"persona: {it['npc_persona']}\n"
            f"recent_history: {h}\n"
            f"player_message: {it['message']}"
        )
    user = (
        "下面 N 个不同 NPC 各自被一名玩家问话，请为每个 NPC 各生成一句口语化中文回复（1-3 句）。\n\n"
        + "\n\n".join(parts)
        + "\n\n严格按 JSON 数组返回，不要任何其他文字、不要 markdown："
        + "\n[{\"npc_id\": \"...\", \"reply\": \"...\"}, ...]"
    )
    system = (
        "你是多 NPC 群体扮演引擎。每个 NPC 必须严格基于其 persona 和 role 回复。"
        "注意：不要混淆 NPC，不要把 A 的话说成 B 的口气。"
        "回复必须是合法 JSON 数组，元素数量必须等于 NPC 数量。"
    )
    try:
        text = _llm.chat(system, [], user, max_tokens=1024)
    except Exception as e:
        log.exception("batch_reply LLM call failed: %s", e)
        return {it["npc_id"]: f"（{it['npc_name']}似乎走神了。）" for it in items}

    # 鲁棒 JSON 提取：找第一个 [ 到对应 ]
    s = text.find("[")
    e = text.rfind("]")
    parsed: list = []
    if s >= 0 and e > s:
        try:
            parsed = _json.loads(text[s:e + 1])
        except Exception as ex:
            log.warning("batch_reply JSON parse failed: %s; raw=%r", ex, text[:200])

    out: dict[str, str] = {}
    if isinstance(parsed, list):
        for entry in parsed:
            if not isinstance(entry, dict):
                continue
            nid = entry.get("npc_id") or entry.get("id")
            rep = entry.get("reply") or entry.get("text")
            if nid and rep:
                out[str(nid)] = str(rep)
    # 补齐缺漏
    for it in items:
        if it["npc_id"] not in out:
            out[it["npc_id"]] = f"（{it['npc_name']}似乎走神了。）"
    return out


def multi_turn_conversation(npc_a: NPCState, npc_b: NPCState, topic_claim: str, turns: int = 3) -> list[dict]:
    """Simulate a multi-turn back-and-forth between two NPCs about a rumor.

    Returns a list of {speaker_id, speaker_name, text} dicts (length up to turns*2).
    1 LLM call produces all turns. Falls back to a single-turn paraphrase on failure.
    """
    import json as _json

    system = (
        "你将模拟两个 NPC 关于一条小道消息的多轮闲聊（共"
        f" {turns * 2} 轮，两人各 {turns} 次发言，交替进行）。\n\n"
        f"NPC A: {npc_a.name}（{npc_a.role}）— {npc_a.persona}\n"
        f"NPC B: {npc_b.name}（{npc_b.role}）— {npc_b.persona}\n\n"
        "两人需严格保持各自人设语气：A 怎么说取决于 A 的性格，B 同理。"
        "对话要自然推进 — 不能简单复读，要发表观点/反驳/追问/同意。"
        "每条 1-2 句，口语化中文。\n\n"
        "严格按 JSON 数组返回，不要任何其他文字、不要 markdown：\n"
        '[{"speaker":"A","text":"..."}, {"speaker":"B","text":"..."}, ...]'
    )
    user = f"今日话题：{topic_claim}\n\nA 先开口。"

    try:
        text = _llm.chat(system, [], user, max_tokens=1200)
    except Exception as e:
        log.warning("multi_turn_conversation LLM failed: %s", e)
        return [{
            "speaker_id": npc_a.npc_id, "speaker_name": npc_a.name,
            "text": topic_claim,  # 兜底：A 简单复读
        }]

    s_idx = text.find("[")
    e_idx = text.rfind("]")
    parsed: list = []
    if s_idx >= 0 and e_idx > s_idx:
        try:
            parsed = _json.loads(text[s_idx:e_idx + 1])
        except Exception:
            log.warning("multi_turn_conversation JSON parse failed")

    out: list[dict] = []
    for entry in parsed:
        if not isinstance(entry, dict):
            continue
        sp = str(entry.get("speaker", "")).upper().strip()
        txt = str(entry.get("text", "")).strip()
        if not txt:
            continue
        if sp == "A":
            out.append({"speaker_id": npc_a.npc_id, "speaker_name": npc_a.name, "text": txt})
        elif sp == "B":
            out.append({"speaker_id": npc_b.npc_id, "speaker_name": npc_b.name, "text": txt})
    if not out:  # parse 全失败兜底
        out = [{"speaker_id": npc_a.npc_id, "speaker_name": npc_a.name, "text": topic_claim}]
    return out


def gossip_rewrite(speaker: NPCState, listener: NPCState, claim: str) -> str:
    system = (
        f"你是{speaker.name}（{speaker.role}），性格：{speaker.persona}\n"
        "现在你正在和同事闲聊一条小道消息，请用你自己的语气把下面这条信息"
        "改写成 1-2 句话告诉对方，可加细节、可带情绪、可掺夹自己的解读。"
        f"对方是{listener.name}（{listener.role}）。直接说话，不要解释，不要 markdown。"
    )
    try:
        return _llm.chat(system, [], claim) or claim
    except Exception as e:
        log.warning("gossip_rewrite failed (%s -> %s): %s", speaker.npc_id, listener.npc_id, e)
        return claim


class SimpleAgent:
    """Per-NPC agent: short-term in-memory window + SQLite long-term log."""

    def __init__(self, npc: NPCState) -> None:
        self.npc = npc
        self._short: dict[str, Deque[dict[str, str]]] = defaultdict(
            lambda: deque(maxlen=settings.short_memory_turns * 2)
        )

    def _episodic_recall(self, player_id: str, query: str, k: int = 3) -> list[dict]:
        """Long-term memory: semantic retrieval of past dialogue turns."""
        try:
            import memory as _memory
            return _memory.search_dialogue(query, self.npc.npc_id, player_id, limit=k)
        except Exception:
            return []

    def _system_prompt(self, affinity: int, relation: str, recalled: list[dict]) -> str:
        base = (
            f"你正在扮演游戏 NPC「{self.npc.name}」。\n"
            f"职业: {self.npc.role}\n"
            f"性格: {self.npc.persona}\n"
            f"当前与玩家的关系等级: {relation} (好感度 {affinity}).\n"
            "请用第一人称、口语化的中文回复，1-3 句话，不要解释你是 AI。"
        )
        if recalled:
            lines = ["", "—— 你回忆起的相关历史对话片段（按相关度排序）——"]
            for r in recalled:
                role_label = "玩家" if r["role"] == "player" else "你"
                lines.append(f"  · [{role_label}] {r['content']}")
            lines.append("如果当前提问与上述片段相关，请自然引用以体现『记得』感；不相关则忽略。")
            base += "\n" + "\n".join(lines)
        return base

    def _hydrate(self, player_id: str) -> None:
        if self._short[player_id]:
            return
        rows = storage.recent_memory(self.npc.npc_id, player_id, settings.short_memory_turns * 2)
        for r in rows:
            role = "user" if r["role"] == "player" else "assistant"
            self._short[player_id].append({"role": role, "content": r["content"]})

    def reply(self, player_id: str, message: str, affinity: int, relation: str) -> str:
        self._hydrate(player_id)
        history = list(self._short[player_id])
        # Long-term episodic memory recall (semantic search over past turns)
        recalled = self._episodic_recall(player_id, message, k=3)
        if recalled:
            log.info("episodic recall %s/%s: %d turns", self.npc.npc_id, player_id, len(recalled))

        try:
            text = _llm.chat(self._system_prompt(affinity, relation, recalled), history, message)
        except Exception as e:
            log.exception("LLM call failed: %s", e)
            text = f"(……{self.npc.name}似乎走神了，没听清你说什么。)"

        self._short[player_id].append({"role": "user", "content": message})
        self._short[player_id].append({"role": "assistant", "content": text})
        storage.append_memory(self.npc.npc_id, player_id, "player", message)
        storage.append_memory(self.npc.npc_id, player_id, "npc", text)
        # Index into vector memory for future episodic recall
        try:
            import memory as _memory
            _memory.index_dialogue(self.npc.npc_id, player_id, "player", message)
            _memory.index_dialogue(self.npc.npc_id, player_id, "npc", text)
        except Exception:
            pass
        return text


_AGENTS: dict[str, SimpleAgent] = {}


def get_agent(npc: NPCState) -> SimpleAgent:
    if npc.npc_id not in _AGENTS:
        _AGENTS[npc.npc_id] = SimpleAgent(npc)
    return _AGENTS[npc.npc_id]
