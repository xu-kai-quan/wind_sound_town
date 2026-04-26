# 技术栈与效果说明

本文档解释《风声小镇》使用了哪些技术、为什么这么选、它们各自起到了什么效果。
分为：**后端核心**、**LLM 与记忆**、**前端**、**资源与工程实践**四个层面。

---

## 一、后端核心

### 1. FastAPI（HTTP API 框架）

**用在哪**：[backend/main.py](backend/main.py) 暴露 50+ RESTful 接口供 Godot 前端调用。

**起到什么效果**：
- **类型即文档**：用 Pydantic 模型声明请求/响应（`DialogueRequest` 等），自动生成 OpenAPI 文档，前端 GDScript 拿着 `/docs` 页面就能对接
- **异步原生**：与 `asyncio.create_task` 启动的 5 条后台 tick 循环（gossip / price / strategy / gazette / review）协同，不用引入 Celery 之类的额外组件
- **CORS 中间件**直接放开本地 Godot 跨源请求，开发零配置
- 启动到接收第一个请求约 5-10 秒（含 SQLite 建表、谣言/资产/身份种子、Qdrant 索引）

### 2. Pydantic v2（数据校验）

**用在哪**：[backend/models.py](backend/models.py) + [backend/config.py](backend/config.py)（pydantic-settings）。

**起到什么效果**：
- 所有 LLM 输出 / 用户请求都过一道 schema 校验，避免脏数据污染 SQLite
- `pydantic-settings` 让 `.env` 配置（`ANTHROPIC_API_KEY` / `ANTHROPIC_BASE_URL` / `ANTHROPIC_MODEL`）自动注入 `settings` 对象，运行环境切换零成本

### 3. SQLite + WAL 模式（持久化）

**用在哪**：[backend/storage.py](backend/storage.py)，存储 20+ 张表（memory / affinity / rumor / position / option_position / strategy_instance / gazette / review_report …）。

**起到什么效果**：
- **零部署成本**：单文件 `data/town.db`，玩家不用装 Postgres / MySQL
- **WAL（write-ahead logging）**：读写并发不互斥，5 条 tick 循环 + HTTP 处理线程同时读写不会卡死
- `isolation_level=None` autocommit + `busy_timeout=10000` 让锁竞争优雅退化为等待而非报错
- 玩家想"清档重玩"只需删除一个文件，调试时也方便（`sqlite3 town.db` 直接看状态）

### 4. asyncio Tick 循环（时间驱动模拟）

**用在哪**：[backend/scheduler.py](backend/scheduler.py)，5 条独立循环：

| 循环 | 周期 | 作用 |
|---|---|---|
| `gossip_tick_loop` | 60 s | 随机抽两个 NPC，让 speaker 把信仰用 LLM 改写后传给 listener |
| `price_tick_loop` | 5 s | 按谣言情绪 + 玩家压力 + 噪声更新现货价格 |
| `strategy_tick_loop` | 10 s | 量化策略卡按规则下单 |
| `gazette_tick_loop` | 600 s | 一个游戏日结束后由信誉最高 NPC 写日报 |
| `review_tick_loop` | 4200 s | 每游戏周生成复盘报告 |

**起到什么效果**：
- 小镇是"活的"——玩家不发言时 NPC 也在互相传话，价格也在波动
- 协程之间共享 SQLite + 内存状态，不需要 Redis / 消息队列
- 离开后回来发现镇子完全变了样，是这游戏体验的关键来源

---

## 二、LLM 与记忆

### 5. Anthropic Claude SDK（核心 LLM 调用）

**用在哪**：[backend/agents.py](backend/agents.py) 的 `_LLM` 类，承担 7 类调用：

| 调用 | 触发场景 | 输出 |
|---|---|---|
| `reply` | 玩家 `/dialogue` | NPC 单轮回复（带 persona） |
| `batch_reply` | 玩家 `/dialogue/batch` | 一次 LLM 调用产出多 NPC 回复，省 token |
| `gossip_rewrite` | NPC 互访 tick | speaker 按人设改写信仰内容 |
| `judge_message` | identity 验证 | 给玩家发言一个"身份吻合度" 0-1 |
| `lecture` | 玩家选"找 NPC 上课" | 多轮课程对话 |
| 知识卡生成 | 各种 first_* 触发器 | 用玩家**真实仓位**生成卡片正文 |
| 日报 / 复盘 | 时间触发 | 长文叙事 |

**起到什么效果**：
- 通过 `ANTHROPIC_BASE_URL` 支持任意 OpenAI/Anthropic 协议兼容的网关（如 MiniMax），无需绑死 Anthropic 官方
- **优雅降级**：网络/超时直接走规则替代文案，游戏不卡死（实现见 `agents.py` 的 try/except 兜底）
- **批处理省钱**：`batch_reply` 让 12 个 NPC 共用一次 LLM 调用，token 消耗大致是单条的 1.3-1.5 倍而非 12 倍

### 6. Qdrant（向量记忆检索）

**用在哪**：[backend/memory.py](backend/memory.py)，两个 collection：`rumor_memory` 与 `dialogue_memory`。

**起到什么效果**：
- **零外部依赖**：用 in-memory 模式，不起 Docker / 不下 80MB+ 模型，开箱即用
- **自研轻量 embedding**：基于字符 n-gram hash 投影到 128 维向量，效果不如真模型但**词汇重叠多的 query 能召回相关 doc**——对"找一条最像的旧记忆"够用
- 接口设计为 `embed_text()` 单点切换，未来升级为真 sentence-transformer 不改业务代码
- 让 NPC 能"想起一件类似的旧事"，而不是只记住最近 5 句

### 7. 短期 + 长期 + 向量记忆三层

**用在哪**：
- 短期：`agents.py` 里的 `defaultdict(deque)`，仅最近 N 轮
- 长期：SQLite 的 `memory` 表
- 向量：Qdrant `dialogue_memory`

**起到什么效果**：每次 LLM 调用拼 prompt 时三层串联——deque 给"刚说的"，向量检索给"语义相关的"，SQLite 兜底给"全量回放"。配额可控，相关性可控。

### 8. 简化 Black-Scholes 期权定价

**用在哪**：[backend/options.py](backend/options.py) + 配套的 pricing 实现。

**起到什么效果**：
- 后端跑真实 BS 公式，前端只展示 `delta=+0.5` + 一句话解释
- **希腊字母方向必须对**：哪怕公式简化，delta/gamma/theta/vega 的符号与量级必须正确——错了就教学反作用
- 给 5 档行权价 × 双向 × 多到期 ≈ 50 个期权合约实时报价，玩家手感接近真实期权链

---

## 三、前端

### 9. Godot 4.5（游戏引擎）

**用在哪**：[agents-ai/](agents-ai/)。

**起到什么效果**：
- **2D 像素天然友好**：CanvasLayer / TileMap / NinePatchRect 直接对应游戏需要的小镇 + UI 面板组合
- **GDScript 脚本快**：[api_client.gd](agents-ai/scripts/api_client.gd) 用 HTTPRequest 节点直接调 FastAPI，签名/序列化/异步信号一条龙
- **F5 一键运行**，无需编译——美术调一张 PNG、改一个面板布局立即看到效果
- 单文件可执行包发布对玩家友好（虽然现在还没打包）

### 10. 模块化面板架构

**用在哪**：[agents-ai/scripts/](agents-ai/scripts/) 的多个 `*_panel.gd`：
- `trade_panel.gd` / `futures_panel.gd` / `options_panel.gd` / `strategy_panel.gd`
- `gazette_panel.gd` / `knowledge_panel.gd` / `review_panel.gd`
- `dialogue_ui.gd` / `onboarding.gd` / `identity_pick.gd`

**起到什么效果**：
- 每个金融子系统是一个独立场景，用 `visible = true/false` 切换，互不干扰
- 数字键 1-7 直接绑定到面板开关，符合"一手 WASD 一手数字"的人体工学
- 后端 API 改了只需要改对应 panel 的 GDScript，UI 层和数据层解耦

### 11. 输入冲突规避（设计经验）

数字键 1-7 而不是 T/F/O/S/J/R/K，是因为 **S 与 WASD 走路冲突**——这条已经写进了 [STARTUP_GUIDE.md](STARTUP_GUIDE.md)。看似小事，决定了玩家是否会"顺手就点开"还是"被自己绊倒"。

---

## 四、资源与工程实践

### 12. Kenney.nl 像素资源（CC0）

**用在哪**：[agents-ai/assets/](agents-ai/assets/)，三个资源包（角色 / 室内 / UI）。

**起到什么效果**：
- **风格统一**：12 个 NPC 出自同一个 atlas，面貌一致
- **网格对齐天然友好**：16×16 / 32×32 严格对齐，不用像 AI 生图那样手动 retouch
- **CC0 授权**：商业可用，无版权风险
- 集成总耗时约 3-4 小时，详见 [agents-ai/assets/KENNEY_SETUP.md](agents-ai/assets/KENNEY_SETUP.md)

### 13. 难度门控（Gating）

**用在哪**：[backend/gating.py](backend/gating.py)。

**起到什么效果**：玩家必须按 L1 → L2 → L3 → L4 → L5 → L6 顺序解锁。每条危险操作（杠杆 / 期货真仓 / 期权卖方）调用一次 `require_*()`，不达标返回 HTTP 403。**这是给金融小白的"防呆"**——保证教学曲线不会被一下子塞炸。

### 14. 知识卡触发器系统

**用在哪**：[backend/knowledge.py](backend/knowledge.py) 的 `maybe_unlock(trigger_id, context, player_id)`。

**起到什么效果**：
- 玩家每次首次操作（first_buy / first_margin_buy / first_option_sell / first_overfit ...）触发一张知识卡
- 卡片标题模板化，正文由 LLM 基于 `context` 里的**真实仓位数据**生成
- 卡片永久存入 SQLite，可在"知识图谱"页面回看
- 这是教学循环的核心抓手——把"教育内容"变成"游戏奖励"

### 15. 优雅降级与韧性

跨整个后端的工程原则：

- LLM 网络超时 → 走规则替代文案（玩家不知不觉）
- Qdrant 不可用 → 退回 SQLite 全量扫描
- SQLite 锁竞争 → busy_timeout 等待 10 秒
- mood 模块异常 → `try/except` 包住，不影响主对话流（见 `main.py:131-134`）

**起到的效果**：玩家在弱网/家用机/调试中途也不会被一个偶发错误"卡死游戏"。

---

## 五、整体技术效果总结

| 设计目标 | 关键技术 | 落地效果 |
|---|---|---|
| 小镇是活的 | asyncio 5 条 tick 循环 | 玩家挂机回来世界已变 |
| NPC 有人设 | Claude + persona prompt + 信誉向量 | 同一谣言在不同人嘴里完全两个味道 |
| NPC 有记忆 | SQLite + deque + Qdrant 三层 | 既省 token 又能"想起旧事" |
| 教学不打断 | 知识卡触发器 + LLM 个性化生成 | 教育内容变成游戏奖励 |
| 金融模型可信 | 简化 BS + 希腊字母方向准确 | 玩家学到的方向不会反 |
| 部署零摩擦 | SQLite + Qdrant in-memory + Godot 单文件 | 没有 Docker / 容器 / DBA |
| 开发迭代快 | FastAPI 自动文档 + Godot F5 | 后端改完 GDScript 立即对接 |
| 玩家不被卡死 | 全链路 try/except 优雅降级 | 弱网 / API 故障 / 锁竞争都能跑 |

---

## 附：技术依赖清单

**后端（[backend/requirements.txt](backend/requirements.txt)）**
- `fastapi >= 0.110`
- `uvicorn[standard] >= 0.27`
- `pydantic >= 2.6`
- `pydantic-settings >= 2.2`
- `python-dotenv >= 1.0`
- `anthropic >= 0.39`
- `httpx >= 0.27`
- `qdrant-client`（可选，向量检索）

**前端**
- Godot Engine 4.5 Standard

**资源**
- Kenney Pixel Platformer Characters / Roguelike Indoors / Pixel UI Pack（CC0）
