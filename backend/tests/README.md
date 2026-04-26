# 测试套件

## 怎么跑

```bash
cd backend
pip install -r requirements.txt
pip install pytest httpx           # httpx 是 FastAPI TestClient 依赖
pytest                              # 跑全部
pytest tests/test_options.py -v     # 只跑期权
pytest -k margin                    # 名字包含 margin 的全跑
pytest --tb=long -x                 # 第一个失败就停 + 完整 traceback
```

## 设计原则

| 原则 | 落地 |
|---|---|
| **不依赖网络** | LLM 调用通过 `stub_llm` fixture 替换为本地确定性桩 |
| **不污染存档** | 每个测试拿一个 `tmp_path` 下的全新 SQLite 文件 |
| **不依赖 Qdrant** | `memory.index_*` 在测试里要么被 monkeypatch 屏蔽，要么忽略其失败 |
| **互不影响** | `fresh_db` fixture 重置 `storage._LOCAL`，每个测试都是新的连接 |
| **快** | 全套约 80 测试，本地 5-10 秒跑完 |

## fixtures（见 `conftest.py`）

- `fresh_db` — 临时 DB + `init_db()`，最常用的基础 fixture
- `stub_llm` — 替换 `agents._llm.chat`，可通过 `stub_llm.set_reply(...)` 设回复
- `seeded_world` — 在 `fresh_db` 之上播种资产 / 钱包 / 谣言
- `client`（在 `test_api.py` 内） — FastAPI TestClient + 完整种子

## 覆盖范围

| 文件 | 覆盖 |
|---|---|
| `test_storage.py` | 建表 + 列迁移 + WAL + 短期记忆 + affinity |
| `test_market.py` | 资产种子 + 价格 tick + 情绪词 + 历史排序 |
| `test_portfolio.py` | 现货下单 / 平均成本 / 已实现盈亏 / 杠杆 / 强平 |
| `test_rumor_graph.py` | 谣言种子 / 信仰吸收 / 批量调整 / 玩家放风（含 LLM 失败兜底） |
| `test_options.py` | Black-Scholes 价格 + Greeks 方向（call delta>0, put delta<0, gamma>0, theta<0, vega>0） |
| `test_relationship.py` | 好感度等级 / 信誉向量裁剪 / suspicion 裁剪 |
| `test_gating.py` | L1 → L2 → L3 → L4 解锁条件 |
| `test_knowledge.py` | 触发器 / 幂等解锁 / 每日额度 / 高优先级 bypass |
| `test_api.py` | HTTP 路由 / Pydantic 校验 / Gate 拒绝 → 403 / NPC 对话桩 |

## 添加新测试

新功能的测试模板：

```python
def test_my_new_thing(fresh_db, stub_llm, monkeypatch):
    # fresh_db 已经做完 init_db()
    # stub_llm 已经接管所有 _llm.chat 调用
    import my_module
    result = my_module.do_thing(...)
    assert result == expected
```

如果新功能调外部依赖（Qdrant、HTTP），用 `monkeypatch` 屏蔽。
