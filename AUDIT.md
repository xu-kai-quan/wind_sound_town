# 代码审计与优化建议

针对 [backend/](backend/) 的一次走查。仅列**确实可改进的点**，并按"严重 / 重要 / 次要 / 风格"分级，按修改成本由低到高排。

---

## 一、严重（建议尽快修）

### S1. SQLite 连接已 `autocommit`，多处 `c.commit()` 是死代码

- 现状：[storage.py](backend/storage.py) 里 `sqlite3.connect(..., isolation_level=None)` 已是 autocommit 模式
- 影响：[portfolio.py:172](backend/portfolio.py)、[market.py:150](backend/market.py)、[rumor_graph.py:53](backend/rumor_graph.py) 等多处的 `c.commit()` 不会报错但毫无作用，掩盖了真正需要事务的位置
- 修复：要么改回 `isolation_level=""` + 显式 `BEGIN/COMMIT` 把多步写操作包成事务（推荐——下单是多步写：`wallet` + `position` + `trade`，autocommit 下任一步抛错都会留下脏数据）；要么删掉所有 `c.commit()` 并明确文档承诺"每条 execute 即落盘"
- 影响最大的是 `place_order()`：3 张表写入之间崩溃 → 钱扣了但没记 trade，或 position 更新了但 wallet 没扣

### S2. CORS 完全开放

- 现状：[main.py:36-39](backend/main.py) `allow_origins=["*"], allow_methods=["*"]`
- 影响：本机单机游戏不算严重，但若日后把后端挂到公网，任何站点都能调你的 LLM 接口烧 token
- 修复：默认收紧到 `["http://127.0.0.1:*", "http://localhost:*"]`，留环境变量 `CORS_ORIGINS` 兜底

### S3. `host=0.0.0.0` 默认值

- 现状：[config.py:15](backend/config.py) `host: str = "0.0.0.0"`，[.env.example](backend/.env.example) 也是 0.0.0.0
- 影响：单机游戏却监听所有网卡，同 Wi-Fi 下任何人都能访问。等于免费给别人挂 LLM 网关
- 修复：默认改为 `127.0.0.1`，需要远程访问时手动改 `.env`

### S4. `init_db()` 跨连接写表，再被其他线程读时可能见不到

- 现状：`storage._conn()` 用 `threading.local()` 给每个线程独立连接。`init_db()` 在主线程跑 `executescript`（包含 `ALTER TABLE`），后续 5 条 tick 协程通过 `asyncio.to_thread` 在独立线程里建立新连接读这些表
- 风险：WAL 模式 + autocommit 下其他连接通常能立即看见 schema，但 `_ensure_column` 的 `ALTER TABLE` 在并发场景下偶发 `database is locked`
- 修复：在 `startup` 里把 `init_db()` 完成后做一次 `c.execute("PRAGMA wal_checkpoint(FULL)")` 确保落盘；并在每个 tick 循环首次 `_conn()` 后立即检查关键列存在

---

## 二、重要（影响可维护性 / 性能）

### M1. 5 条 tick 循环各自抢 SQLite 写锁

- 现状：`gossip` / `price` / `strategy` / `gazette` / `review` 每条循环都通过 `asyncio.to_thread` 起线程写 SQLite
- 影响：`busy_timeout=10s` 撑住了，但价格 tick 5s 一次，与 strategy tick 10s 一次的写操作会偶发卡 100-300ms
- 优化：
  1. 把 `price_tick + check_liquidations + futures.settle_expired` 合并成单事务（已经在同一函数内，只需包 `BEGIN..COMMIT`）
  2. 给各 tick 循环加 jitter（首次 `await asyncio.sleep(random.uniform(0, interval))`），避免启动后 60s/600s 整倍数时刻全部撞车

### M2. `agents.py:_AGENTS` 是无界 dict

- 现状：[agents.py:251](backend/agents.py) `_AGENTS: dict[str, SimpleAgent] = {}` 全局字典，每个 agent 内部又有 `defaultdict(deque)` per-player
- 影响：单玩家 12 NPC 量级无所谓；但 `defaultdict[player_id]` 每次访问就建一条新队列，未来若多玩家或 player_id 来源不可控（比如外部脚本压测）会内存膨胀
- 修复：限制 `_short` 字典大小（`functools.lru_cache` 或自己写 LRU），player_id 做白名单

### M3. `multi_turn_conversation` 输出未做长度上限

- 现状：[agents.py:111](backend/agents.py) LLM 返回一个 JSON 数组，理论上最多 6 项，但若 LLM 不听话返回 60 项也会全部 INSERT 进 `npc_conversation`
- 修复：解析后 `out = out[: turns * 2]`，并对每条 `text` 加 `[:500]` 截断

### M4. `_change_pct` / `belief_pressure` / `_recent_player_flow` 每个 tick 全表扫

- 现状：[market.py:74-123](backend/market.py) 三个辅助函数都直接查 SQLite，没有缓存
- 影响：5 资产 × 每 5 秒 = 每秒 3 次查询，不大；但 `price_tick` 表不限大小，跑两小时就是 7000+ 行，`_change_pct` 的 24h 窗口扫描会越来越慢
- 修复：
  1. 给 `price_tick` 加 retention：每次插入后保留最近 N 行（比如 5000），`DELETE WHERE id NOT IN (SELECT id ... ORDER BY ts DESC LIMIT 5000)`
  2. 或者按时间删：`DELETE WHERE ts < ? - 7*24*3600`

### M5. 浮点钱

- 现状：cash / position / qty 全部用 `REAL`（IEEE 754 double）
- 影响：经典浮点累加误差。`1000 - 0.1 - 0.1 - 0.1` 不等于 `999.7`。游戏内不致命，但"账户余额尾巴一长串"会让玩家疑惑
- 修复（廉价版）：返回给前端时统一 `round(x, 2)`；不必上 Decimal

### M6. LLM 调用零超时

- 现状：[agents.py:31](backend/agents.py) `Anthropic.messages.create(...)` 没指定 `timeout`
- 影响：网关挂死时 HTTP 请求会卡住，连带 FastAPI 工作线程被占住。前端 UI 一直转圈
- 修复：`Anthropic(api_key=..., timeout=30.0)` 或在每次 `messages.create` 传 `timeout`

### M7. `init_wallet()` 在每次 `get_wallet()` 都会触发一次写

- 现状：[portfolio.py:21-24](backend/portfolio.py) `get_wallet` 调 `init_wallet`，后者先 `SELECT` 再可能 `INSERT`。第二次起虽然 INSERT 不会执行，但读了一次表
- 修复：把 `init_wallet` 提到 startup 阶段（`main.py` 已经调了），其他读路径只 `SELECT`

---

## 三、次要（值得做但不紧急）

### N1. 模块循环导入风险

- 现状：[portfolio.py](backend/portfolio.py) 在函数内 `import options`、[rumor_graph.py](backend/rumor_graph.py) 函数内 `import agents` 和 `import memory as _memory`、[main.py](backend/main.py) 也有局部 `import memory as _memory`
- 这是绕环的临时手段，但散落多处不易维护
- 修复：抽一个 `services/__init__.py` 做"门面"，集中暴露跨模块函数

### N2. `_conn` 私有访问散落

- `storage._conn()` 是下划线开头但被 [portfolio.py](backend/portfolio.py)、[main.py](backend/main.py)、[rumor_graph.py](backend/rumor_graph.py) 等到处直接调
- 修复：要么改名 `get_conn()` 公开，要么在 storage 里加 `execute(sql, args)` 等显式高层 API

### N3. 大量 SQL 字符串拼接，类型与 schema 不集中

- 一旦改 schema（比如给 `position` 加列），要 grep 整个项目改 `SELECT *` 等
- 现状里也有 `SELECT *`（[options.py:117](backend/options.py)）这种坑——新加列就静默改变返回结构
- 修复：低成本——把 `SELECT * FROM option_contract` 改成显式列名

### N4. `.env` 加载路径依赖 cwd

- 现状：[config.py:6](backend/config.py) `env_file=".env"` 是相对路径，必须 `cd backend && python main.py` 才能加载
- 修复：`env_file=Path(__file__).parent / ".env"`，从任何目录起后端都能用

### N5. 日志缺敏感信息脱敏

- [main.py:103](backend/main.py) `log.info("identity check ... fit=%.2f")` 等是 OK 的，但如果 `req.message` 进了日志（目前没有，但有些路径靠 `log.exception` 把 traceback 带出，里面会含玩家原话）
- 修复：原话只截断前 50 字符 + 省略号

### N6. `pricing` 模块缺位

- TECH_STACK.md 提到 `pricing.py`，实际上 BS 公式在 [options.py:34-77](backend/options.py)。文档与代码不一致
- 修复：要么抽出独立 `pricing.py`（更好，便于单测），要么修文档

### N7. 测试基础设施缺失

- 现状：整个 backend 没有 `tests/` 目录，没有 `pytest` 配置
- 修复：见下文新增的 `backend/tests/`

### N8. `uvicorn.run(... reload=True)` 默认开

- [main.py:895](backend/main.py)：`reload=True` 在用户机器上跑游戏时不需要，会让每次保存代码触发热重载、Qdrant 内存数据全丢
- 修复：默认 `reload=False`，开发用 `python main.py --dev` 或环境变量打开

---

## 四、风格 / 一致性

### F1. 中英文混用注释 OK，但函数名应该统一

`pick_strongest_belief` / `place_order` / `force_liquidate` 是英文 snake_case，但 `_get_position_row` / `_upsert_position` 也是。一致性可以——只是个别地方有中文打头变量，比如 [knowledge.py:13](backend/knowledge.py) `TRIGGERS` 的 value 是中文标题（没问题，是数据）。整体风格 OK。

### F2. 类型注解不全

- [main.py](backend/main.py) 很多 `dict` 没有泛型参数（`-> dict:`）。Pydantic 建模本来已经做了一半
- 修复：优先把对外路由的返回类型补全，便于 OpenAPI

### F3. `print` vs `log`

- 抽查没看到 print 滥用，OK

### F4. `from anthropic import Anthropic` 顶层 import

- 这意味着 `import agents` 必须装好 `anthropic` SDK，否则连测试都跑不起来
- 修复：把 `Anthropic` 移到 `_LLM.client()` 内 lazy import，便于离线/测试场景

---

## 五、改进路线图（按优先级 + ROI）

| 序号 | 工作量 | 收益 | 内容 |
|---|---|---|---|
| **P0** | 30 min | 高 | S2 + S3：CORS + 监听地址收紧 |
| **P0** | 30 min | 高 | M6：LLM 调用加 timeout |
| **P0** | 1 h | 高 | S1：把 `place_order / open_position / liquidate` 包成显式事务 |
| **P0** | 1 h | 高 | N7 + 新增 `tests/` 目录（已在本次提交） |
| **P1** | 30 min | 中 | M4：`price_tick` 加 retention（每次插入后 trim） |
| **P1** | 30 min | 中 | M5：返回前端前统一 `round(x, 2)` |
| **P1** | 1 h | 中 | F4：lazy import Anthropic + N4：env_file 绝对路径 |
| **P2** | 2 h | 中 | M1：tick 循环 jitter + 关键多步写做事务 |
| **P2** | 2 h | 低 | N1 + N2：模块边界整理 |
| **P3** | 0.5 d | 低 | N6：抽 `pricing.py`、补单测 |

本次提交先把 P0 中"无依赖、低风险"的项落地（CORS、监听地址、LLM timeout、测试套件），其余留给后续 PR。

---

## 六、本次审计同步落地的修改

1. 根目录 [.gitignore](.gitignore)：保护 `.env` / `data/` / `logs/` / `__pycache__/` / `.godot/` 不入库
2. [backend/tests/](backend/tests/) pytest 套件：覆盖储存层、市场、谣言图谱、组合下单、期权希腊字母、知识卡触发器
3. CI 友好：测试不依赖 LLM 网络，全部走 SQLite + 内存计算
