# 《风声小镇》启动指南

完整步骤把游戏跑起来。第一次玩按"一次性准备" + "每次启动"两步走。

## 一次性准备（只做一次）

### 1. 装 Godot 4.5

下载 Windows 版：https://godotengine.org/download/windows/

选 **Godot Engine 4.x · Standard**（不要 .NET 版），下载是单个 .exe，无需安装，直接放到 `C:\Godot\` 就行。

### 2. 装 Python 依赖（首次）

打开 cmd 或 PowerShell：

```bash
cd e:\MYSELF\youxi\AI-Town\backend
pip install -r requirements.txt
pip install qdrant-client
```

### 3. 检查 .env 文件

文件路径：[backend/.env](backend/.env) — 确认里面有 `ANTHROPIC_API_KEY` 和 `ANTHROPIC_BASE_URL`（你之前已经填过 MiniMax 的 key，应该没问题）。

---

## 每次启动游戏（两步）

### 第 1 步：启动后端

**新开一个终端**（cmd 或 PowerShell），运行：

```bash
cd e:\MYSELF\youxi\AI-Town\backend
python main.py
```

看到这些日志说明启动成功（约 5-10 秒）：

```
seeded 5 rumors
seeded 5 assets
seeded 12 identity attitudes
seeded 10 futures contracts
seeded 50 option contracts
qdrant in-memory collection initialized
indexed 5 rumor variants in vector memory
gazette publish day=1 author=mentor_01 ...
gossip tick loop started, interval=60s
price tick loop started, interval=5s
strategy tick loop started, interval=10s
gazette tick loop started, interval=600s
review tick loop started, interval=4200s
INFO: Application startup complete.
```

**这个终端不要关**，整局游戏都得开着它。

### 第 2 步：启动 Godot 前端

1. 双击打开 `Godot.exe`
2. 第一次打开时点 **"Import"** 按钮 → 选 [agents-ai/project.godot](agents-ai/project.godot) → 点 "Import & Edit"
3. **首次会卡 5-10 秒**：Godot 在自动处理 13 张 PNG（创建 `.import` 文件）。耐心等
4. 编辑器打开后，按 **F5**（或左上角 ▶ 按钮）运行游戏
5. 第一次按 F5 会问你 "Select Main Scene" → 选 `scenes/main.tscn`

---

## 进游戏后怎么玩

### 开局

弹出**身份选择屏** — 4 张卡选 1（永久不可改）。建议第一次玩选 **"私募实习生"**（最低警惕，最容易上手）。

### 主界面

| 看到什么 | 说明 |
|---|---|
| 顶部条 | `[L1 入门] NVDA ▲480.12  TSLA ▼220.45 ...` 实时价格 |
| 12 个小人 | 围在场景里，每个有头顶名字 |
| 你（玩家） | 中心偏左，按 WASD 移动 |

### 全部按键

> 游戏内按 **F1** 任何时候都能弹出快捷键帮助面板。

| 键 | 功能 |
|---|---|
| **WASD** | 移动 |
| **E** | 走近 NPC 时按 E 开对话框（屏幕底部会有 [E] 与 XX 对话 提示） |
| **Q** | 偷听最近 NPC 当前在传的谣言 |
| **1** | 现货交易面板（买卖股票/币） |
| **2** | 期货交易面板（含模拟单沙盒） |
| **3** | 期权面板（买/卖 + Greeks） |
| **4** | 量化策略卡（网格/均值回归/趋势） |
| **5** | 小镇日报（每 10 分钟一份） |
| **6** | 复盘报告（每 70 分钟一份） |
| **7** | 知识图谱（看你已解锁的卡片） |
| **F1** | 显示/关闭快捷键帮助面板 |
| **F11** | 全屏切换 |
| **Esc** | 关闭当前面板 |

**为什么是数字键不是字母键**：原版用 T/F/O/S/J/R/K 等字母键，但 **S 跟 WASD 走路冲突** — 你按 S 往下走时会同时打开策略面板。改用数字键后，左手在 WASD 上时不会误触。

### 难度门控（解锁顺序）

刚开局是 **L1**，只能玩现货。要解锁更高级的，必须按顺序：

| 等级 | 解锁条件 | 解锁内容 |
|---|---|---|
| L2 | 累计 10 笔现货交易 | 杠杆 ≤2x |
| L3 | 经历过 1 次强平 | 期货模拟单 |
| L4 | 期货模拟单完成 5 笔 | 期货真仓 |
| L5 | 期货真仓 ≥3 笔 | 期权（含卖方） |

### 最快的 demo 路径（5 分钟体验完整链路）

1. 开局选 "私募实习生"
2. 按 **1** → 选 NVDA → 买 5 股 → 触发 "你的第一笔多单" 知识卡
3. 走到 NPC 旁（屏幕底部会显示提示），按 **E** 聊几句 → 看回复人设
4. 按 **Q** 偷听几个 NPC → 看不同人嘴里的同一谣言变体
5. 按 **5** → 看陈守拙写的小镇日报
6. 重复 1 买卖凑够 10 笔 → 升 L2 → 解锁杠杆
7. 按 1 用 2x 杠杆买 NVDA → 触发 "杠杆是放大镜" 卡
8. 按 **7** → 翻你已解锁的所有知识卡

---

## 常见问题

**Q: 后端启动时报 `ModuleNotFoundError`**
A: 没装依赖，回到一次性准备的第 2 步

**Q: Godot 打开后 NPC 是矩形不是人物**
A: 美术文件没加载。检查 [agents-ai/assets/characters/](agents-ai/assets/characters/) 是否有 13 张 npc_*.png。如果有，重启 Godot（关了再开）让它重新 import

**Q: 按 T 报错"network error"**
A: 后端没起，回到第 1 步

**Q: NPC 头顶名字乱码**
A: Godot 用了系统默认字体不支持中文。临时不影响功能。要修需要在 Godot 里设默认字体

**Q: 想停游戏**
A: 关 Godot 窗口 → 回到后端终端按 Ctrl+C

**Q: 想清空存档重玩**
A: 删掉 `backend/data/town.db` 后重启后端

---

## 关于 LLM 调用慢

游戏里几乎所有 NPC 对话、日报、知识卡都走 LLM（你配的 MiniMax）。每次调用约 5-15 秒，期间界面会显示"提交中..."。这是正常的。

如果想看离线版（无 LLM）的兜底效果，临时把 [.env](backend/.env) 里的 `ANTHROPIC_API_KEY` 改错重启 — 所有功能仍能用，只是回复变成模板字符串。
