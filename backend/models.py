from typing import Literal, Optional
from pydantic import BaseModel, Field


RelationLevel = Literal["stranger", "acquaintance", "friend", "close_friend", "best_friend"]


class DialogueRequest(BaseModel):
    npc_id: str = Field(..., description="NPC identifier, e.g. 'mentor_01'")
    player_id: str = Field("player", description="Player identifier")
    message: str = Field(..., min_length=1, max_length=1000)


class DialogueResponse(BaseModel):
    npc_id: str
    reply: str
    affinity: int
    relation_level: RelationLevel
    delta: int = 0
    suspicion: float = 0.0
    revealed: bool = False
    reveal_text: Optional[str] = None


class NPCState(BaseModel):
    npc_id: str
    name: str
    role: str
    persona: str
    affinity: int = 0
    relation_level: RelationLevel = "stranger"
    last_message: Optional[str] = None
    sprite_path: Optional[str] = None  # e.g. "assets/characters/Skin01_idle.png"
    mood: dict = {}        # {"happy": 0.0, "angry": 0.0, "anxious": 0.0}
    mood_emoji: str = ""   # rendered for UI


class MemoryEntry(BaseModel):
    npc_id: str
    player_id: str
    role: Literal["player", "npc"]
    content: str
    ts: float
