extends CanvasLayer
# 永久任务系统：5 章节 × 3 任务，按顺序解锁所有机制。

signal completed

const CHAPTERS_TEMPLATE: Array = [
	{
		"title": "第 1 章 · 入镇",
		"hint": "先认识这个小镇",
		"tasks": [
			{"id": "walk",     "text": "用 WASD 走到任意 NPC 身边"},
			{"id": "talk",     "text": "走近后按 E 跟他说一句话"},
			{"id": "eaves",    "text": "按 Q 偷听一个 NPC 在传什么"},
		],
		"reward": "✨ 解锁：你已经认识了小镇里的 12 个人。下一步开始学习赚钱。",
	},
	{
		"title": "第 2 章 · 第一桶金",
		"hint": "学会现货交易",
		"tasks": [
			{"id": "buy",      "text": "按 1 打开现货面板，买 5 股 NVDA"},
			{"id": "watch",    "text": "继续在小镇里走 30 秒，看顶部价格条会变化"},
			{"id": "sell",     "text": "按 1 → 卖 NVDA，看看赚了还是亏了"},
		],
		"reward": "💰 你完成了人生第一笔交易。下一步学着收集情报。",
	},
	{
		"title": "第 3 章 · 信息战",
		"hint": "情报决定盈亏",
		"tasks": [
			{"id": "eaves3",   "text": "按 Q 偷听 3 个不同的 NPC"},
			{"id": "gazette",  "text": "按 5 看今天的小镇日报"},
			{"id": "talk_anal","text": "走到周维特身边按 E，问问他对市场的看法"},
		],
		"reward": "📰 你学会了用信息辅助决策。下一步进入风险更大的市场。",
	},
	{
		"title": "第 4 章 · 进阶",
		"hint": "解锁杠杆和期货",
		"tasks": [
			{"id": "ten_trades", "text": "在现货面板（按 1）累计完成 10 笔交易"},
			{"id": "margin",     "text": "用 2x 杠杆买入任何标的"},
			{"id": "futures",    "text": "按 2 打开期货面板，开 1 笔模拟单"},
		],
		"reward": "🎓 你已经接触杠杆。下一步是期权和量化策略。",
	},
	{
		"title": "第 5 章 · 大师",
		"hint": "高阶玩法",
		"tasks": [
			{"id": "fut_grad",  "text": "在模拟期货里完成 5 笔交易（毕业）"},
			{"id": "options",   "text": "按 3 打开期权面板，买 1 张 Call 或 Put"},
			{"id": "strategy",  "text": "按 4 打开策略面板，配置 1 张量化卡"},
		],
		"reward": "🏆 恭喜你体验完了所有核心机制！现在自由探索吧。按 F1 任何时候看快捷键。",
	},
]

var CHAPTERS: Array = []  # 运行时可变副本
var _chapter_idx: int = 0
var _all_done: bool = false
var _player: Node2D = null
var _npcs_node: Node2D = null

# 计数器（用于多阶段任务）
var _eavesdrop_count: int = 0
var _eavesdropped_npcs: Dictionary = {}  # npc_id -> bool
var _watch_start_ts: float = 0.0
var _trade_count: int = 0
var _sim_fut_count: int = 0

# UI refs
var _panel: Panel = null
var _list_box: VBoxContainer = null
var _title_lbl: Label = null
var _hint_lbl: Label = null
var _reward_lbl: Label = null
var _collapsed: bool = false

func _ready() -> void:
	layer = 80
	# 深拷贝 const 模板成可变副本
	CHAPTERS = CHAPTERS_TEMPLATE.duplicate(true)
	_build_ui()
	_render()

func _build_ui() -> void:
	_panel = Panel.new()
	_panel.position = Vector2(960 - 290, 50)
	_panel.size = Vector2(280, 240)
	# 不拦截鼠标和键盘事件
	_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(0.08, 0.1, 0.15, 0.94)
	sb.border_color = Color(1, 0.85, 0.4)
	sb.border_width_left = 2
	sb.border_width_top = 2
	sb.border_width_right = 2
	sb.border_width_bottom = 2
	sb.corner_radius_top_left = 8
	sb.corner_radius_top_right = 8
	sb.corner_radius_bottom_left = 8
	sb.corner_radius_bottom_right = 8
	_panel.add_theme_stylebox_override("panel", sb)
	add_child(_panel)

	var v := VBoxContainer.new()
	v.position = Vector2(14, 12)
	v.size = Vector2(252, 220)
	v.add_theme_constant_override("separation", 6)
	v.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_panel.add_child(v)

	_title_lbl = Label.new()
	_title_lbl.add_theme_font_size_override("font_size", 14)
	_title_lbl.add_theme_color_override("font_color", Color(1, 0.95, 0.5))
	v.add_child(_title_lbl)

	_hint_lbl = Label.new()
	_hint_lbl.add_theme_font_size_override("font_size", 11)
	_hint_lbl.add_theme_color_override("font_color", Color(0.7, 0.85, 1))
	_hint_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	v.add_child(_hint_lbl)

	var sep := HSeparator.new()
	v.add_child(sep)

	_list_box = VBoxContainer.new()
	_list_box.add_theme_constant_override("separation", 5)
	_list_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	v.add_child(_list_box)

	_reward_lbl = Label.new()
	_reward_lbl.add_theme_font_size_override("font_size", 11)
	_reward_lbl.add_theme_color_override("font_color", Color(0.5, 1, 0.7))
	_reward_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_reward_lbl.visible = false
	v.add_child(_reward_lbl)

	var foot := Label.new()
	foot.text = "Tab 收起/展开任务   F1 看完整快捷键"
	foot.add_theme_font_size_override("font_size", 9)
	foot.add_theme_color_override("font_color", Color(0.5, 0.5, 0.5))
	v.add_child(foot)

func set_collapsed(c: bool) -> void:
	if _all_done or _panel == null or not is_instance_valid(_panel):
		return
	_collapsed = c
	_panel.visible = not c

func toggle_collapsed() -> void:
	set_collapsed(not _collapsed)

func is_collapsed() -> bool:
	return _collapsed

func bind_world(player: Node2D, npcs_node: Node2D) -> void:
	_player = player
	_npcs_node = npcs_node

# --- Auto-detection in _process for proximity-based tasks ---

func _process(_delta: float) -> void:
	if _all_done:
		return
	# 任务: walk (Chapter 1)
	if _is_task_active("walk"):
		if _player and _npcs_node:
			for n in _npcs_node.get_children():
				if _player.global_position.distance_to(n.global_position) < 100:
					_mark("walk")
					break
	# 任务: watch (Chapter 2) — 走 30s 后自动完成
	if _is_task_active("watch"):
		if _watch_start_ts == 0.0:
			_watch_start_ts = Time.get_unix_time_from_system()
		elif Time.get_unix_time_from_system() - _watch_start_ts >= 30:
			_mark("watch")

# --- External event hook ---

func mark_event(event: String, data: Dictionary = {}) -> void:
	"""Called by main.gd when various game events happen."""
	# 多阶段事件：偷听记不同 NPC
	if event == "eavesdrop":
		var npc_id: String = str(data.get("npc_id", ""))
		if npc_id != "":
			_eavesdropped_npcs[npc_id] = true
			_eavesdrop_count = _eavesdropped_npcs.size()
		_mark("eaves")
		if _eavesdrop_count >= 3:
			_mark("eaves3")
		return
	# 多阶段事件：买卖累计
	if event == "trade":
		_trade_count += 1
		var side: String = str(data.get("side", ""))
		var sym: String = str(data.get("symbol", ""))
		if side == "buy" and sym == "NVDA":
			_mark("buy")
		if side == "sell":
			_mark("sell")
		if _trade_count >= 10:
			_mark("ten_trades")
		var lev: float = float(data.get("leverage", 1.0))
		if lev > 1.0:
			_mark("margin")
		return
	# 与买方分析师聊
	if event == "talk":
		var npc_id: String = str(data.get("npc_id", ""))
		_mark("talk")
		if npc_id == "analyst_01":
			_mark("talk_anal")
		return
	# 期货模拟
	if event == "futures_open":
		var is_sim: bool = bool(data.get("is_sim", false))
		if is_sim:
			_sim_fut_count += 1
			_mark("futures")
			if _sim_fut_count >= 5:
				_mark("fut_grad")
		return
	# 期权
	if event == "options_buy":
		_mark("options")
		return
	# 量化策略
	if event == "strategy_create":
		_mark("strategy")
		return
	# 直接事件
	_mark(event)

# --- Internal helpers ---

func _is_task_active(task_id: String) -> bool:
	if _chapter_idx >= CHAPTERS.size():
		return false
	var tasks: Array = CHAPTERS[_chapter_idx]["tasks"]
	for i in range(tasks.size()):
		if tasks[i]["id"] == task_id:
			return not tasks[i].get("done", false)
	return false

func _mark(task_id: String) -> void:
	if _chapter_idx >= CHAPTERS.size():
		return
	var tasks: Array = CHAPTERS[_chapter_idx]["tasks"]
	var changed := false
	for i in range(tasks.size()):
		if tasks[i]["id"] == task_id and not tasks[i].get("done", false):
			tasks[i]["done"] = true
			changed = true
			break
	if changed:
		_render()
		_check_chapter_done()

func _check_chapter_done() -> void:
	var ch: Dictionary = CHAPTERS[_chapter_idx]
	var tasks: Array = ch["tasks"]
	for i in range(tasks.size()):
		if not tasks[i].get("done", false):
			return
	# 章节完成 — 显示奖励，4s 后进入下一章
	_reward_lbl.text = ch["reward"]
	_reward_lbl.visible = true
	var t := get_tree().create_timer(4.0)
	t.timeout.connect(_advance_chapter)

func _advance_chapter() -> void:
	_chapter_idx += 1
	_reward_lbl.visible = false
	if _chapter_idx >= CHAPTERS.size():
		_all_done = true
		_panel.queue_free()
		completed.emit()
		return
	_render()
	# 重置局部计数（不必，让 trade_count 累计）
	_watch_start_ts = 0.0

func _render() -> void:
	if _chapter_idx >= CHAPTERS.size():
		return
	var ch: Dictionary = CHAPTERS[_chapter_idx]
	_title_lbl.text = "📖 %s   (%d/%d)" % [ch["title"], _chapter_idx + 1, CHAPTERS.size()]
	_hint_lbl.text = ch["hint"]
	for c in _list_box.get_children():
		c.queue_free()
	var tasks: Array = ch["tasks"]
	for i in range(tasks.size()):
		var t: Dictionary = tasks[i]
		var lbl := Label.new()
		var prefix: String = "✅ " if t.get("done", false) else "⬜ "
		lbl.text = prefix + str(t["text"])
		lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		lbl.add_theme_font_size_override("font_size", 12)
		if t.get("done", false):
			lbl.add_theme_color_override("font_color", Color(0.5, 1, 0.5))
		else:
			lbl.add_theme_color_override("font_color", Color(0.95, 0.95, 0.95))
		_list_box.add_child(lbl)
