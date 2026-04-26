extends Node2D

@onready var player: CharacterBody2D = $Player
@onready var npcs: Node2D = $NPCs
@onready var dialogue_ui: CanvasLayer = $DialogueUI
@onready var price_bar: CanvasLayer = $PriceBar
@onready var trade_panel: CanvasLayer = $TradePanel
@onready var knowledge_panel: CanvasLayer = $KnowledgePanel
@onready var futures_panel: CanvasLayer = $FuturesPanel
@onready var options_panel: CanvasLayer = $OptionsPanel
@onready var strategy_panel: CanvasLayer = $StrategyPanel
@onready var gazette_panel: CanvasLayer = $GazettePanel
@onready var review_panel: CanvasLayer = $ReviewPanel
@onready var identity_pick: CanvasLayer = $IdentityPick

const OnboardingScript = preload("res://scripts/onboarding.gd")

var _toast_layer: CanvasLayer
var _onboarding: CanvasLayer = null
var _identity_locked: bool = true   # block input until identity chosen
var _bubble_timer: Timer
var _pending_bubble_npc_id: String = ""
var _interact_hint: Label = null
var _help_panel: Panel = null
var _quit_dialog: ConfirmationDialog = null

func _ready() -> void:
	_toast_layer = CanvasLayer.new()
	_toast_layer.layer = 100
	add_child(_toast_layer)

	ApiClient.card_unlocked.connect(_on_card_unlocked)
	ApiClient.generic_received.connect(_on_recv)
	identity_pick.chosen.connect(_on_identity_chosen)

	# Periodic random NPC head bubbles (gossip vibes)
	_bubble_timer = Timer.new()
	_bubble_timer.wait_time = 12.0
	_bubble_timer.autostart = false
	_bubble_timer.timeout.connect(_spawn_random_bubble)
	add_child(_bubble_timer)

	# 强制窗口取得焦点，防 Godot 4.6 启动时短暂失焦/最小化
	get_window().grab_focus()
	# 防 LineEdit 等节点意外抢焦点
	get_viewport().gui_release_focus()
	# 启动后延迟一帧再放大窗口（避开启动时 Godot 自身的窗口排版）
	call_deferred("_resize_window_to_1080p")

	# Interact hint (always-on bottom-center label)
	_interact_hint = Label.new()
	_interact_hint.text = ""
	_interact_hint.add_theme_color_override("font_color", Color(1, 1, 0.6))
	_interact_hint.add_theme_font_size_override("font_size", 16)
	_interact_hint.position = Vector2(360, 500)
	_toast_layer.add_child(_interact_hint)

	# Start by checking whether the player already has an identity.
	_set_world_visible(false)
	identity_pick.visible = false
	ApiClient.http_get("identity_current_boot", "/identity/current")

func _process(_delta: float) -> void:
	if _identity_locked:
		return
	var n := _nearest_npc()
	if n and n.has_method("get_display_name"):
		_interact_hint.text = "[E] 与 %s 对话    [Q] 偷听" % n.get_display_name()
	else:
		_interact_hint.text = ""
	# 同步任务面板显隐：有面板开 → 收起；无面板 → 展开（除非用户手动用 Tab 收起了）
	if _onboarding != null and is_instance_valid(_onboarding) and _onboarding.has_method("set_collapsed"):
		var any_open := _is_any_panel_open()
		# 只有在面板"主动开着"时强制收起；面板都关闭时不主动展开
		# （展开交给 _sync_quests_to_panels 在用户 toggle 时处理，
		#  或交给用户按 Tab；这样玩家手动 Tab 收起后我们不会强行复原）
		if any_open and not _onboarding.is_collapsed():
			_onboarding.set_collapsed(true)

func _on_recv(tag: String, _payload: Variant) -> void:
	if tag == "identity_current_boot":
		var d := _payload as Dictionary
		if d.get("identity") == null:
			identity_pick.visible = true
		else:
			_unlock_world()
	elif tag == "trade_order":
		var d := _payload as Dictionary
		if int(d.get("trade_id", 0)) > 0:
			# realized_pnl != 0 → 卖出；否则视为买入
			var side: String = "sell" if abs(float(d.get("realized_pnl", 0))) > 0.001 else "buy"
			var sym: String = ""
			var pos: Variant = d.get("position")
			if typeof(pos) == TYPE_DICTIONARY:
				sym = str(pos.get("symbol", ""))
			var lev: float = 1.0
			if d.get("is_margin", false):
				lev = 2.0  # 假设杠杆 buy（后端没回 leverage 字段，is_margin 足够触发任务）
			_ob("trade", {"side": side, "symbol": sym, "leverage": lev})
	elif tag == "fut_open":
		var d := _payload as Dictionary
		_ob("futures_open", {"is_sim": bool(d.get("is_sim", false))})
	elif tag == "opt_buy":
		_ob("options_buy", {})
	elif tag == "strat_create":
		_ob("strategy_create", {})
	elif tag == "npcs_mood":
		var arr := _payload as Array
		for item in arr:
			var d := item as Dictionary
			var node := _find_npc_by_id(str(d.get("npc_id", "")))
			if node and node.has_method("set_mood_emoji"):
				node.set_mood_emoji(str(d.get("mood_emoji", "")))
	elif tag == "bubble_eavesdrop" and _pending_bubble_npc_id != "":
		var d2 := _payload as Dictionary
		var claim: Variant = d2.get("variant_claim")
		if claim != null:
			var text := str(claim)
			if text.length() > 60:
				text = text.substr(0, 60) + "…"
			var npc_node := _find_npc_by_id(_pending_bubble_npc_id)
			if npc_node and npc_node.has_method("say"):
				npc_node.say(text, 6.0)
		_pending_bubble_npc_id = ""

func _find_npc_by_id(id: String) -> Node:
	for n in npcs.get_children():
		if n.has_method("get_id") and n.get_id() == id:
			return n
	return null

func _spawn_random_bubble() -> void:
	if _identity_locked:
		return
	var arr: Array = npcs.get_children()
	if arr.is_empty():
		return
	var n: Node = arr[randi() % arr.size()]
	if not n.has_method("get_id"):
		return
	_pending_bubble_npc_id = n.get_id()
	# 用现有 /eavesdrop 端点拿一句话
	var http := HTTPRequest.new()
	add_child(http)
	http.request_completed.connect(_on_bubble_http_done.bind(http))
	var body := JSON.stringify({"npc_id": n.get_id(), "player_id": Config.PLAYER_ID})
	var headers := PackedStringArray(["Content-Type: application/json"])
	http.request(Config.BACKEND_BASE_URL + "/eavesdrop", headers, HTTPClient.METHOD_POST, body)

func _on_bubble_http_done(_result: int, code: int, _hdr: PackedStringArray, body: PackedByteArray, http: HTTPRequest) -> void:
	http.queue_free()
	if code != 200:
		_pending_bubble_npc_id = ""
		return
	var parsed: Variant = JSON.parse_string(body.get_string_from_utf8())
	if typeof(parsed) != TYPE_DICTIONARY:
		_pending_bubble_npc_id = ""
		return
	# 直接走我们 _on_recv 里的 bubble_eavesdrop 分支
	_on_recv("bubble_eavesdrop", parsed)

func _on_identity_chosen(_id: String) -> void:
	identity_pick.visible = false
	_unlock_world()

func _unlock_world() -> void:
	_identity_locked = false
	_set_world_visible(true)
	_bubble_timer.start()
	# 启动新手引导（5 任务追踪）
	if _onboarding == null:
		_onboarding = OnboardingScript.new()
		add_child(_onboarding)
		_onboarding.bind_world(player, npcs)
	# 周期性拉 /npcs 同步 mood emoji
	var mood_timer := Timer.new()
	mood_timer.wait_time = 8.0
	mood_timer.autostart = true
	mood_timer.timeout.connect(_refresh_mood)
	add_child(mood_timer)
	_refresh_mood()

func _refresh_mood() -> void:
	ApiClient.http_get("npcs_mood", "/npcs")

func _resize_window_to_1080p() -> void:
	var w := get_window()
	# 强制 viewport 缩放模式 + 整数放大（防失真）
	w.content_scale_mode = Window.CONTENT_SCALE_MODE_VIEWPORT
	w.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_KEEP
	w.content_scale_stretch = Window.CONTENT_SCALE_STRETCH_INTEGER
	# 全屏无边框
	w.mode = Window.MODE_FULLSCREEN
	w.grab_focus()

func _ob(event: String, data: Dictionary = {}) -> void:
	if _onboarding != null and is_instance_valid(_onboarding):
		_onboarding.mark_event(event, data)

func _set_world_visible(v: bool) -> void:
	price_bar.visible = v
	# dialogue_ui / trade_panel / knowledge_panel stay hidden until triggered

func _unhandled_input(event: InputEvent) -> void:
	# F1 帮助面板任何时候都能开（包括身份选择前）
	if event.is_action_pressed("help"):
		_toggle_help()
		return
	if _identity_locked:
		return
	if event.is_action_pressed("interact"):
		var npc := _nearest_npc()
		if npc:
			print("[E] open dialogue with %s" % npc.get_display_name())
			dialogue_ui.open(npc.get_id(), npc.get_display_name())
			_collapse_quests()
			_ob("talk", {"npc_id": npc.get_id()})
		else:
			var d_min := _nearest_npc_distance()
			print("[E] no NPC in radius (nearest=%.1f, need <=%.1f). Walk closer." % [d_min, Config.INTERACT_RADIUS])
			_show_toast("⬇ 走近 NPC 再按 E（最近 %.0f 像素，需 <=%.0f）" % [d_min, Config.INTERACT_RADIUS])
	elif event.is_action_pressed("eavesdrop"):
		var npc := _nearest_npc()
		if npc:
			print("[Q] eavesdrop %s" % npc.get_display_name())
			dialogue_ui.show_eavesdrop(npc.get_id(), npc.get_display_name())
			ApiClient.send_eavesdrop(npc.get_id())
			_collapse_quests()
			_ob("eavesdrop", {"npc_id": npc.get_id()})
		else:
			print("[Q] no NPC in radius")
			_show_toast("⬇ 走近 NPC 再按 Q")
	elif event.is_action_pressed("trade"):
		trade_panel.toggle()
		_sync_quests_to_panels()
	elif event.is_action_pressed("knowledge"):
		knowledge_panel.toggle()
		_sync_quests_to_panels()
		_ob("knowledge")
	elif event.is_action_pressed("futures"):
		futures_panel.toggle()
		_sync_quests_to_panels()
	elif event.is_action_pressed("options"):
		options_panel.toggle()
		_sync_quests_to_panels()
	elif event.is_action_pressed("strategy"):
		strategy_panel.toggle()
		_sync_quests_to_panels()
	elif event.is_action_pressed("journal"):
		gazette_panel.toggle()
		_sync_quests_to_panels()
		_ob("gazette")
	elif event.is_action_pressed("review"):
		review_panel.toggle()
		_sync_quests_to_panels()
	elif event.is_action_pressed("quests"):
		if _onboarding != null and is_instance_valid(_onboarding) and _onboarding.has_method("toggle_collapsed"):
			_onboarding.toggle_collapsed()
	elif event.is_action_pressed("ui_cancel"):
		# 任何面板若可见，会先在自己的 _input 里把 ESC 消耗掉。
		# 走到这里说明没有面板拦截，弹出退出菜单。
		_show_quit_dialog()

func _is_any_panel_open() -> bool:
	if trade_panel.visible: return true
	if knowledge_panel.visible: return true
	if futures_panel.visible: return true
	if options_panel.visible: return true
	if strategy_panel.visible: return true
	if gazette_panel.visible: return true
	if review_panel.visible: return true
	# dialogue_ui 是 CanvasLayer 永远 visible，要看内部 panel
	if dialogue_ui.has_node("Panel") and dialogue_ui.get_node("Panel").visible:
		return true
	return false

func _collapse_quests() -> void:
	if _onboarding != null and is_instance_valid(_onboarding) and _onboarding.has_method("set_collapsed"):
		_onboarding.set_collapsed(true)

func _sync_quests_to_panels() -> void:
	# 调用时机：刚 toggle 完某个面板。打开面板 → 收起任务；关闭面板时不主动展开
	# （玩家需按 Tab 才能重新打开，避免任务面板反复闪烁打扰阅读节奏）
	if _is_any_panel_open():
		_collapse_quests()

func _show_quit_dialog() -> void:
	if _quit_dialog != null and is_instance_valid(_quit_dialog) and _quit_dialog.visible:
		return
	if _quit_dialog == null or not is_instance_valid(_quit_dialog):
		_quit_dialog = ConfirmationDialog.new()
		_quit_dialog.dialog_text = "确定要退出游戏吗？\n（进度已自动保存）"
		_quit_dialog.title = "退出"
		_quit_dialog.ok_button_text = "退出"
		_quit_dialog.cancel_button_text = "取消"
		_quit_dialog.confirmed.connect(_on_quit_confirmed)
		_toast_layer.add_child(_quit_dialog)
	_quit_dialog.popup_centered(Vector2i(360, 140))

func _on_quit_confirmed() -> void:
	get_tree().quit()

func _toggle_help() -> void:
	if _help_panel != null and is_instance_valid(_help_panel):
		_help_panel.queue_free()
		_help_panel = null
		return
	var p := Panel.new()
	p.position = Vector2(120, 60)
	p.size = Vector2(720, 420)
	p.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var v := VBoxContainer.new()
	v.position = Vector2(20, 16)
	v.size = Vector2(680, 388)
	p.add_child(v)
	var title := Label.new()
	title.text = "🎮 操作快捷键（再按 F1 关闭）"
	title.add_theme_font_size_override("font_size", 20)
	title.add_theme_color_override("font_color", Color(1, 0.95, 0.5))
	v.add_child(title)
	var sep := HSeparator.new()
	v.add_child(sep)
	var rows = [
		"WASD       移动玩家",
		"E          走近 NPC 时按 E 开对话框 → 输入任何中文回车发送",
		"Q          偷听最近 NPC 当前在传的谣言（被动获取，不消耗）",
		"",
		"1          现货交易面板（买卖股票/币）",
		"2          期货面板（含模拟单沙盒）",
		"3          期权面板（买/卖 + Greeks）",
		"4          量化策略卡（网格/均值回归/趋势）",
		"5          小镇日报（每 10 分钟一份）",
		"6          复盘报告（每 70 分钟一份）",
		"7          知识图谱（解锁的卡片）",
		"",
		"Tab        显示/收起右侧任务面板",
		"F1         显示/关闭本帮助",
		"F11        全屏切换",
		"Esc        关闭当前打开的面板；无面板时弹出退出确认",
		"",
		"💡 提示：靠近 NPC 时屏幕底部会显示「[E] 与 XX 对话」，没显示就是太远",
	]
	for row in rows:
		var l := Label.new()
		l.text = row
		l.add_theme_font_size_override("font_size", 14)
		v.add_child(l)
	_toast_layer.add_child(p)
	_help_panel = p

func _nearest_npc() -> Node:
	var best: Node = null
	var best_d := Config.INTERACT_RADIUS
	for n in npcs.get_children():
		var d: float = player.global_position.distance_to(n.global_position)
		if d <= best_d:
			best_d = d
			best = n
	return best

func _nearest_npc_distance() -> float:
	var best_d: float = 99999.0
	for n in npcs.get_children():
		var d: float = player.global_position.distance_to(n.global_position)
		if d < best_d:
			best_d = d
	return best_d

func _on_card_unlocked(card: Dictionary) -> void:
	_show_card_animation(card)

func _show_card_animation(card: Dictionary) -> void:
	# 右下角弹卡 — 300ms 滑入 + 5s 后滑出
	var screen_w := 960.0
	var screen_h := 540.0
	var card_w := 280.0
	var card_h := 100.0
	var final_pos := Vector2(screen_w - card_w - 20, screen_h - card_h - 20)
	var start_pos := Vector2(screen_w + 10, screen_h - card_h - 20)  # 屏外右侧

	var card_node := Panel.new()
	card_node.position = start_pos
	card_node.size = Vector2(card_w, card_h)
	# 暖色调背景（用 StyleBoxFlat 加圆角 + 边框）
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(0.95, 0.85, 0.5, 0.96)
	sb.border_color = Color(0.6, 0.45, 0.2)
	sb.border_width_left = 3
	sb.border_width_top = 3
	sb.border_width_right = 3
	sb.border_width_bottom = 3
	sb.corner_radius_top_left = 8
	sb.corner_radius_top_right = 8
	sb.corner_radius_bottom_left = 8
	sb.corner_radius_bottom_right = 8
	card_node.add_theme_stylebox_override("panel", sb)

	var v := VBoxContainer.new()
	v.position = Vector2(14, 10)
	v.size = Vector2(card_w - 28, card_h - 20)
	v.add_theme_constant_override("separation", 4)
	card_node.add_child(v)

	# 顶部"📘 解锁新卡片"label
	var hdr := Label.new()
	hdr.text = "📘 解锁知识卡"
	hdr.add_theme_font_size_override("font_size", 12)
	hdr.add_theme_color_override("font_color", Color(0.4, 0.3, 0.1))
	v.add_child(hdr)

	# 标题
	var title_lbl := Label.new()
	title_lbl.text = str(card.get("title", ""))
	title_lbl.add_theme_font_size_override("font_size", 16)
	title_lbl.add_theme_color_override("font_color", Color(0.15, 0.1, 0.05))
	title_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	v.add_child(title_lbl)

	# 提示
	var hint := Label.new()
	hint.text = "按 7 查看"
	hint.add_theme_font_size_override("font_size", 11)
	hint.add_theme_color_override("font_color", Color(0.45, 0.35, 0.15))
	v.add_child(hint)

	_toast_layer.add_child(card_node)

	# 滑入动画
	var tween := get_tree().create_tween()
	tween.tween_property(card_node, "position", final_pos, 0.3).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
	tween.tween_interval(5.0)
	tween.tween_property(card_node, "position", start_pos, 0.4).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	tween.tween_callback(card_node.queue_free)

func _show_toast(text: String) -> void:
	var lbl := Label.new()
	lbl.text = text
	lbl.add_theme_color_override("font_color", Color(1, 1, 0.7))
	lbl.add_theme_font_size_override("font_size", 16)
	lbl.position = Vector2(20, 50)
	var bg := ColorRect.new()
	bg.color = Color(0, 0, 0, 0.7)
	bg.position = Vector2(12, 44)
	bg.size = Vector2(min(900, lbl.text.length() * 14 + 40), 32)
	_toast_layer.add_child(bg)
	_toast_layer.add_child(lbl)
	var t := get_tree().create_timer(4.0)
	t.timeout.connect(func() -> void:
		bg.queue_free()
		lbl.queue_free()
	)
