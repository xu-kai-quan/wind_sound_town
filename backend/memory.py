"""Vector memory for rumor / dialogue retrieval (Qdrant in-memory).

Why no external embedding model:
- 本游戏在用户机器上跑、希望零外部依赖（Docker / pytorch / sentence-transformers）
- LLM 已经够贵了，再加 embedding 模型 80MB+ 加载很慢

Approach: 简化的字符级 hash embedding（ngram-bag），128 维。
- 对中文：每 1-2 字截取 → 哈希到桶
- 对英文/数字：每 3-字符截取 → 哈希
- 余弦相似度做检索

质量：明显不如真 embedding，但**词汇重叠多的 query 能召回相关 doc**，
对"找一条最像的旧记忆"够用。未来可平滑替换 embed_text() 函数为真模型。
"""
import hashlib
import math
import time
import uuid
from typing import Optional

from logger import get_logger

try:
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, VectorParams, PointStruct
    QDRANT_AVAILABLE = True
except ImportError:
    QDRANT_AVAILABLE = False


log = get_logger()

VECTOR_DIM = 128
COLLECTION = "rumor_memory"
DIALOGUE_COLLECTION = "dialogue_memory"


_client: Optional["QdrantClient"] = None


def _get_client() -> Optional["QdrantClient"]:
    global _client
    if not QDRANT_AVAILABLE:
        return None
    if _client is None:
        _client = QdrantClient(":memory:")
        _client.recreate_collection(
            collection_name=COLLECTION,
            vectors_config=VectorParams(size=VECTOR_DIM, distance=Distance.COSINE),
        )
        _client.recreate_collection(
            collection_name=DIALOGUE_COLLECTION,
            vectors_config=VectorParams(size=VECTOR_DIM, distance=Distance.COSINE),
        )
        log.info("qdrant in-memory collections initialized (rumor + dialogue)")
    return _client


def embed_text(text: str) -> list[float]:
    """Char-ngram hash embedding (128-d), zero-dependency.

    Each (1- or 2-char) substring is hashed to a bucket [0, 128).
    Bucket value += 1.0. Final vector L2-normalized.
    """
    vec = [0.0] * VECTOR_DIM
    if not text:
        return vec
    text = text.strip().lower()
    # 1-字符 + 2-字符 ngram
    for n in (1, 2):
        for i in range(len(text) - n + 1):
            tok = text[i:i + n]
            h = int(hashlib.md5(tok.encode("utf-8")).hexdigest()[:8], 16)
            vec[h % VECTOR_DIM] += 1.0
    # L2 normalize
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def index_rumor(rumor_id: str, claim: str, npc_id: str = "", topic: str = "") -> bool:
    client = _get_client()
    if client is None:
        return False
    try:
        client.upsert(
            collection_name=COLLECTION,
            points=[PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{rumor_id}:{npc_id}")),
                vector=embed_text(claim),
                payload={"rumor_id": rumor_id, "npc_id": npc_id, "topic": topic,
                         "claim": claim, "ts": time.time()},
            )],
        )
        return True
    except Exception as e:
        log.warning("memory index failed: %s", e)
        return False


def search(query: str, limit: int = 5, npc_id: Optional[str] = None) -> list[dict]:
    client = _get_client()
    if client is None:
        return []
    try:
        # qdrant-client >= 1.10 uses query_points; the .points attribute holds results.
        resp = client.query_points(
            collection_name=COLLECTION,
            query=embed_text(query),
            limit=max(1, min(20, limit)),
        )
        results = resp.points
    except Exception as e:
        log.warning("memory search failed: %s", e)
        return []
    out = []
    for r in results:
        if npc_id and r.payload.get("npc_id") and r.payload.get("npc_id") != npc_id:
            continue
        out.append({
            "score": float(r.score),
            "rumor_id": r.payload.get("rumor_id"),
            "npc_id": r.payload.get("npc_id"),
            "topic": r.payload.get("topic"),
            "claim": r.payload.get("claim"),
        })
    return out


def index_dialogue(npc_id: str, player_id: str, role: str, content: str) -> bool:
    """Index a single dialogue turn (player speech or NPC reply) for episodic retrieval."""
    client = _get_client()
    if client is None or not content:
        return False
    try:
        client.upsert(
            collection_name=DIALOGUE_COLLECTION,
            points=[PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{npc_id}:{player_id}:{role}:{time.time()}")),
                vector=embed_text(content),
                payload={
                    "npc_id": npc_id, "player_id": player_id,
                    "role": role, "content": content, "ts": time.time(),
                },
            )],
        )
        return True
    except Exception as e:
        log.warning("dialogue index failed: %s", e)
        return False


def search_dialogue(query: str, npc_id: str, player_id: str, limit: int = 3) -> list[dict]:
    """Retrieve top-K relevant past dialogue turns for this (npc, player) pair."""
    client = _get_client()
    if client is None:
        return []
    try:
        resp = client.query_points(
            collection_name=DIALOGUE_COLLECTION,
            query=embed_text(query),
            limit=max(1, min(20, limit * 4)),  # 多取一些再做 npc/player 过滤
        )
        results = resp.points
    except Exception as e:
        log.warning("dialogue search failed: %s", e)
        return []
    out: list[dict] = []
    for r in results:
        if r.payload.get("npc_id") != npc_id or r.payload.get("player_id") != player_id:
            continue
        out.append({
            "score": float(r.score),
            "role": r.payload.get("role"),
            "content": r.payload.get("content"),
            "ts": r.payload.get("ts"),
        })
        if len(out) >= limit:
            break
    return out


def index_all_rumors() -> int:
    """Re-index every (rumor, believer) variant from SQLite."""
    import storage
    if _get_client() is None:
        return 0
    rows = storage._conn().execute(
        """SELECT r.id, r.topic, rb.npc_id, rb.variant_claim
             FROM rumor r LEFT JOIN rumor_belief rb ON rb.rumor_id = r.id"""
    ).fetchall()
    n = 0
    for r in rows:
        claim = r["variant_claim"] or ""
        if claim and index_rumor(r["id"], claim, r["npc_id"] or "", r["topic"] or ""):
            n += 1
    log.info("indexed %d rumor variants in vector memory", n)
    return n
