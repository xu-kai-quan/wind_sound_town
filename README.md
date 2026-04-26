# 风声小镇 · AI-Town for Finance

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[![Godot 4.5](https://img.shields.io/badge/godot-4.5-478CBF.svg)](https://godotengine.org/)
[![Tests: 92 passing](https://img.shields.io/badge/tests-92%20passing-brightgreen.svg)](backend/tests/)
[![LLM: Claude / MiniMax](https://img.shields.io/badge/LLM-Claude%20%7C%20MiniMax-D97757.svg)](https://www.anthropic.com/)
[![English README](https://img.shields.io/badge/README-English-lightgrey.svg)](README_EN.md)

> 🎲 **AI-Town for Finance** is an open-source **multi-agent simulation game** where 12 NPCs powered by **Claude / MiniMax LLMs** gossip, form opinions, and trade in a sandbox stock market. Built with **FastAPI**, **Godot 4.5**, **SQLite**, and **Qdrant** vector memory. The player walks in, eavesdrops, plants rumors, and trades spot / futures / options — what you say spreads through town and moves prices.
>
> 💬 一座由大语言模型驱动的金融小镇。NPC 之间私下传话、形成观点、做出决策；
> 玩家既是潜入者，也是市场参与者——你说的每一句话都可能在镇里被复述、被扭曲、被定价。
> 同时也是一座教学小镇：从现货到期权、从杠杆到量化，知识藏在 NPC 闲聊与知识卡里，玩家在自己真实的虚拟仓位上学到东西。

更完整的设计哲学见 [DESIGN.md](DESIGN.md)，技术选型与效果说明见 [TECH_STACK.md](TECH_STACK.md)，第一次玩请参考 [STARTUP_GUIDE.md](STARTUP_GUIDE.md)。English version: [README_EN.md](README_EN.md).

---
<img width="1907" height="1069" alt="风声小镇游戏截图" src="https://github.com/user-attachments/assets/11fc92c3-3986-4de4-a1a4-44ab7bb1a8e2" />

## 目录结构

```
AI-Town/
├── backend/        # FastAPI + Anthropic SDK + SQLite + Qdrant
│   ├── main.py             # 50+ HTTP 路由
│   ├── scheduler.py        # 5 条异步 tick 循环
│   ├── agents.py           # LLM 封装（reply / gossip / batch / lecture）
│   ├── rumor_graph.py      # 谣言图谱 + believer + variant_claim
│   ├── market.py           # 现货价格演化
│   ├── futures.py          # 期货合约 + 模拟单沙盒
│   ├── options.py          # 期权 + 简化 Black-Scholes
│   ├── portfolio.py        # 持仓 / 盈亏 / 强平
│   ├── strategy.py         # 量化策略卡执行引擎
│   ├── knowledge.py        # 知识卡触发器
│   ├── gazette.py          # 小镇日报
│   ├── review.py           # 周 / 季度复盘报告
│   ├── identity.py         # 身份系统 + suspicion
│   ├── memory.py           # Qdrant 向量检索
│   └── storage.py          # SQLite + WAL
└── agents-ai/      # Godot 4.5 项目
    ├── scenes/             # 主场景 / NPC / 各功能面板
    └── scripts/            # GDScript：API client / UI / 输入
```

---

## 快速启动

### 一次性准备

1. 安装 **Godot 4.5 Standard**（不是 .NET 版）
2. 安装 Python 依赖：

   ```bash
   cd backend
   python -m venv .venv
   .venv\Scripts\activate          # Windows
   pip install -r requirements.txt
   pip install qdrant-client       # 向量检索（可选但推荐）
   ```

3. 配置 [backend/.env](backend/.env)：

   ```env
   ANTHROPIC_API_KEY=sk-...
   ANTHROPIC_BASE_URL=https://...   # 可选，自定义 LLM 网关时填
   ANTHROPIC_MODEL=claude-3-5-sonnet-20241022
   ```

### 每次启动（两步）

**第 1 步：起后端**

```bash
cd backend
python main.py
```

启动成功大约 5-10 秒，看到下列日志说明就绪：

```
seeded 5 rumors / 5 assets / 12 identity attitudes
seeded 10 futures contracts / 50 option contracts
qdrant in-memory collection initialized
gossip / price / strategy / gazette / review tick loops started
INFO: Application startup complete.
```

后端默认监听 `http://127.0.0.1:8000`。

**第 2 步：起前端**

1. 用 Godot 4.5 打开 [agents-ai/project.godot](agents-ai/project.godot)
2. 首次会卡 5-10 秒处理像素资源（生成 `.import` 文件）
3. 按 **F5** 运行，首次会问 "Select Main Scene" → 选 `scenes/main.tscn`

---

## 操作速查

| 键 | 功能 |
|---|---|
| WASD | 移动 |
| E | 走近 NPC 后开对话 |
| Q | 偷听最近 NPC 当前在传的谣言 |
| 1 / 2 / 3 / 4 | 现货 / 期货 / 期权 / 量化策略面板 |
| 5 / 6 / 7 | 小镇日报 / 复盘报告 / 知识图谱 |
| F1 | 显示快捷键帮助 |
| F11 | 全屏切换 |
| Esc | 关闭当前面板 |

> 用数字键而不是字母键，是为了避免 S（向下走）打开策略面板这种冲突。

---

## 主要后端接口

| 类别 | 路由 |
|---|---|
| 健康 / NPC | `GET /health` · `GET /npcs` |
| 对话 | `POST /dialogue` · `POST /dialogue/batch` · `POST /broadcast` · `POST /eavesdrop` |
| 谣言 | `GET /rumors` · `GET /rumors/{npc_id}` |
| 身份 / 信誉 | `GET /identity/options` · `POST /identity/choose` · `GET /reputation/{npc_id}` |
| 现货 | `GET /assets` · `GET /portfolio` · `POST /spot/order` |
| 期货 | `GET /futures/contracts` · `POST /futures/open` · `POST /futures/close` · `POST /futures/rollover` |
| 期权 | `GET /options/chain` · `POST /options/buy` · `POST /options/close` · `GET /options/combos` |
| 量化 | `GET /strategy/cards` · `POST /strategy/create` · `POST /strategy/{sid}/status` |
| 日报 | `GET /gazette/today` · `GET /gazette/history` · `POST /gazette/bribe` |
| 复盘 | `GET /review/list` · `GET /review/{period_type}/{period_index}` |
| 知识卡 | `GET /knowledge` · `GET /knowledge/{card_id}` |
| 记忆检索 | `GET /memory/search?q=...` |
| 难度 | `GET /level` |

cURL 示例：

```bash
curl -X POST http://127.0.0.1:8000/dialogue \
  -H "Content-Type: application/json" \
  -d '{"npc_id":"mentor_01","message":"你好，最近在忙什么？"}'
```

---

## 5 分钟体验路径

1. 开局选 **私募实习生**（最低警惕，最容易上手）
2. 按 **1** → 选 NVDA → 买 5 股 → 触发"你的第一笔多单"知识卡
3. 走到 NPC 旁，按 **E** 聊几句 → 看不同人设的回复
4. 按 **Q** 偷听几个 NPC → 同一谣言在不同人嘴里的变体
5. 按 **5** → 看主笔写的小镇日报
6. 凑够 10 笔交易升 L2，开 2x 杠杆 → 触发"杠杆是放大镜"卡
7. 按 **7** → 翻已解锁的所有知识卡

---

## 实现状态

- ✅ FastAPI 后端 + Anthropic LLM 调用 + 短期 deque + 长期 SQLite
- ✅ 谣言图谱 + NPC 互访 tick + 玩家偷听 / 放风
- ✅ 信誉向量 + 身份系统 + suspicion 摊牌反噬
- ✅ 现货 / 杠杆 / 期货（含模拟单沙盒）/ 期权（含组合识别）
- ✅ 4 张量化策略卡 + 后台执行引擎
- ✅ 每日小镇日报 + 周/季度复盘报告
- ✅ 知识卡自动触发 + LLM 个性化生成
- ✅ Qdrant 向量记忆检索（in-memory，零外部依赖）
- ✅ Kenney 像素美术集成
- ⏳ 二周目种子分享 / 跨周目知识图谱继承

---

## 常见问题

| 问题 | 解决 |
|---|---|
| 后端报 `ModuleNotFoundError` | 没装依赖，回到准备步骤 2 |
| Godot 里 NPC 是矩形 | 像素资源没加载，重启 Godot 让它重新 import |
| 按数字键报 "network error" | 后端没启动 |
| NPC 头顶名字乱码 | Godot 默认字体不支持中文，需在编辑器里设字体 |
| 想清空存档重玩 | 删掉 `backend/data/town.db` 后重启后端 |
| LLM 调用慢 | 单次约 5-15 秒属正常；改错 API key 可看离线兜底版 |

---

## 许可

代码：MIT。像素美术：[Kenney.nl](https://kenney.nl) CC0。
