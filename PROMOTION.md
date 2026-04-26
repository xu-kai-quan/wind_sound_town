# 项目曝光度执行清单

> 这份文档是发布期一次性使用的。GitHub About 设完、社区帖发完之后可以删掉。

---

## 1. GitHub 仓库 About 区（必做，5 分钟）

打开 https://github.com/xu-kai-quan/wind_sound_town，点右上 ⚙️（About 旁的齿轮）。

**Description**（一行，限 350 字符）：
```
LLM-driven financial sandbox town: 12 NPCs gossip, form opinions, and trade in a real market. Built with FastAPI + Anthropic + Godot 4.5. 大模型驱动的金融小镇沙盒游戏。
```

**Website**：留空，或填一个 demo 视频/截图链接（暂时可以留空）

**Topics**（最多 20 个，每个空格分隔。逐个粘贴回车）：
```
llm
ai-agents
multi-agent-simulation
generative-agents
anthropic
claude
minimax
fastapi
godot
godot4
gdscript
sandbox-game
simulation-game
finance-game
trading-simulator
rumor-propagation
qdrant
vector-memory
chinese
gamedev
```

**勾选项**：
- ☑️ Releases
- ☑️ Packages（如果之后要发包）
- ☑️ Deployments

保存。这一步完成后，你的项目会立刻被 GitHub 站内的 `topic:llm-agents`、`topic:godot4`、`topic:claude` 等标签搜索命中。

---

## 2. 仓库主页 Pin（1 分钟）

进个人主页 https://github.com/xu-kai-quan，点 "Customize your pins"，把 `wind_sound_town` 钉到顶。

---

## 3. Show HN 文案（HackerNews）

提交地址：https://news.ycombinator.com/submit

**Title**（限 80 字符）：
```
Show HN: AI-Town for Finance – an LLM-driven sandbox where NPCs gossip and trade
```

**URL**：
```
https://github.com/xu-kai-quan/wind_sound_town
```

**Text**（不要同时填 URL 和 Text，HN 会用 URL；如果要补充评论，发完帖后用第一条 comment）：

第一条评论可以这样写：
```
Hi HN — I built a small multi-agent simulation game where 12 NPCs powered by Claude (or any Anthropic-API-compatible LLM, I'm using MiniMax in dev) live in a town and trade a fake stock market.

Three things make it different from the standard "AI town" demos:

1. Rumors propagate as a graph. Each NPC has a believer set and emits variant claims — the same rumor mutates as it travels through different personas. The market price tick reads net rumor sentiment and pushes prices, so what NPCs say literally moves the market.

2. The player has a cover identity (private fund intern / freelance reporter / quant grad student / …). Telling stories that don't match your role raises a "suspicion" score, NPCs share less, and the gossip graph closes off. There's a real cost to being caught.

3. Real instruments. Spot, leveraged spot, futures with rollover, options with Black-Scholes pricing + Greeks + combo recognition (straddle, condor, butterfly), and 4 quant strategy cards executing in a backend tick loop. Each unlock is gated by the player's actual trading history.

Stack: FastAPI + Anthropic SDK + SQLite (WAL) + Qdrant in-memory for vector memory + Godot 4.5 frontend.

Tests: 92 pytest cases, 0 LLM calls (stub client). CI on Py 3.11 + 3.12.

Code: MIT. Pixel art: Kenney.nl CC0.

Looking for feedback on the rumor-propagation model especially — it's the part I've iterated on most and I'm sure there are better approaches.
```

**发帖时间建议**：美东时间 9-11 AM 或 6-8 PM 工作日（北京时间 21-23 / 06-08）。

---

## 4. r/LocalLLaMA 文案（Reddit）

提交地址：https://www.reddit.com/r/LocalLLaMA/submit

**Title**：
```
[Project] Multi-agent LLM town where NPCs gossip and trade — built on Anthropic API, works with any compatible gateway (incl. MiniMax)
```

**Body**：
```
Open-sourced a small project I've been building: a sandbox town where 12 LLM NPCs gossip among themselves, form opinions, and trade a simulated stock market. The player walks in, eavesdrops on conversations, plants rumors, and trades alongside them.

The interesting bits (compared to the usual generative-agents demos):

- **Rumors propagate as a directed graph**, not as a flat list. Each NPC has a believer set and emits "variant claims" — the same rumor mutates as it passes through different personas. A market tick reads the aggregate sentiment and adjusts prices.
- **Identity & suspicion**. The player picks a cover; lying about your role raises a suspicion score that closes off the gossip graph.
- **Real instruments**: spot, leveraged spot, futures with rollover, options (Black-Scholes + Greeks + combo recognition), 4 quant strategy cards.
- **Memory**: per-NPC short-term `deque` (10 turns) + Qdrant in-memory vector recall for long-term.

Backend is FastAPI + Anthropic SDK. Works with Claude (default) or any Anthropic-API-compatible gateway — I use MiniMax for dev because it's much cheaper for the long tick loops. Frontend is Godot 4.5.

92 pytest cases, all stubbed (no LLM calls in CI). MIT licensed.

GitHub: https://github.com/xu-kai-quan/wind_sound_town

Would love feedback, especially on the rumor graph model.
```

---

## 5. r/gamedev 文案（Reddit）

提交地址：https://www.reddit.com/r/gamedev/submit

**Title**：
```
Built a Godot 4.5 sandbox where every NPC is an LLM agent — they gossip, form opinions, and trade
```

**Body**：用 r/LocalLLaMA 那段，但把开头改成游戏视角：
```
Spent the last few weeks building a small game in Godot 4.5: a financial sandbox town where every NPC is driven by an LLM (Claude / MiniMax / etc).

What it does:
- 12 NPCs with distinct personas: macro strategist, quant, DeFi degen, philosopher, cafe owner, intern, …
- They visit each other on a tick loop, gossip, and update a rumor graph
- Player can eavesdrop, plant rumors, and trade spot / futures / options
- Rumors actually move prices via a 5-second market tick that reads aggregate sentiment

Stack: Godot 4.5 GDScript front-end + FastAPI Python back-end + SQLite + Qdrant vector memory. Pixel art is Kenney.nl (CC0).

The tricky parts were:
- Keeping LLM cost sane on long tick loops (batched dialogue endpoint, per-turn caps, suspicion-gated prompts)
- Making rumors *mutate* not just propagate — using "variant claims" per believer, not a single shared string
- Anti-exploit gating: knowledge cards / leverage / options unlock based on actual trade history, not level grinding

Open source, MIT: https://github.com/xu-kai-quan/wind_sound_town

Happy to dig into the design in comments.
```

---

## 6. V2Ex / 即刻 / 少数派 中文文案

**标题**：
```
做了个 LLM 驱动的金融小镇：NPC 之间会传谣言，你说的话能影响股价
```

**正文**：
```
分享一下最近写的一个小项目「风声小镇」（AI-Town for Finance）。

它是个沙盒游戏：12 个 NPC 都由大模型驱动（Claude 或 MiniMax 都行），他们之间会私下传谣言、形成观点、做出交易决策。玩家走进去，可以偷听、放风、跟他们一起买股票/期货/期权。

跟普通 AI 小镇 demo 不太一样的地方：

1. 谣言是个图谱，不是平铺。每个 NPC 都有自己的 believer 集合 + 一份变体（variant_claim）。同一条谣言经过不同人嘴里会被改写、扭曲。
2. 价格和闲聊真的挂钩。每 5 秒一次的市场 tick 会读全镇情绪，推动股价。你跟一个 NPC 说「英伟达爆雷了」，过会儿就能在 K 线上看到反应。
3. 玩家有身份系统：私募实习生 / 自由记者 / 量化研究生……身份和你说的话对不上号，suspicion 会上涨，NPC 防你 → 谣言图收紧。
4. 真的能交易：现货、杠杆、期货（带 rollover）、期权（BS + 希腊字母 + 组合识别）、4 张量化策略卡。每个解锁都要看你实际的交易历史。
5. 记忆：短期 deque + Qdrant 内存版向量检索，NPC 记得你上次跟他说过什么。

技术栈：FastAPI + Anthropic SDK + SQLite + Qdrant + Godot 4.5。
测试：92 个 pytest 用例，CI 跑 Python 3.11/3.12，全部 stub LLM 不烧 token。
开源协议：MIT。像素美术：Kenney CC0。

仓库：https://github.com/xu-kai-quan/wind_sound_town

跪求反馈，尤其是谣言图谱那块的设计——这块我改了好几版还不太满意。
```

---

## 7. 提交目录站（5 分钟，复利）

| 站 | 提交方式 |
|---|---|
| https://github.com/kaushikb11/awesome-llm-agents | 提 PR，把项目加到 "Frameworks & Tools" 或 "Multi-Agent" 节 |
| https://github.com/godotengine/awesome-godot | 提 PR，加到 "Demos" 节 |
| https://github.com/e2b-dev/awesome-ai-agents | 提 PR |
| https://itch.io | 注册免费账户，传一个 alpha 版（哪怕只有截图也行）。itch 流量比 GitHub 大 |

PR 描述模板：
```
Adds AI-Town for Finance — an open-source LLM-driven multi-agent sandbox where 12 NPCs powered by Claude / MiniMax gossip and trade in a financial market. MIT licensed, FastAPI + Godot 4.5.
```

---

## 8. Anthropic Discord

加 Anthropic 官方 Discord：https://www.anthropic.com/discord

发到 `#show-and-tell` 频道，正文用 r/LocalLLaMA 那一段稍作修改即可（强调用了 Claude / Anthropic SDK）。

---

## 顺序建议

**今晚（30 分钟）**：
1. GitHub About 区填好（第 1 项）
2. 仓库 Pin（第 2 项）
3. 录一段 30 秒 GIF 塞进 README 顶部（用 ScreenToGif 免费工具）

**这周内（按你心情挑）**：
- 周二/周三美东早 9 点发 Show HN（第 3 项）
- 同日发 r/LocalLLaMA + r/gamedev（第 4、5 项）
- 同日发中文社区（第 6 项）

**任何时候**：
- 提交目录站（第 7 项）
- 发 Anthropic Discord（第 8 项）

发完之后这个文件就可以删了。
