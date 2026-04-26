extends CanvasLayer

@onready var header: Label = $Header
@onready var body_label: Label = $BodyScroll/BodyLabel
@onready var sidebar: VBoxContainer = $Sidebar
@onready var history_row: HBoxContainer = $HistoryRow
@onready var status: Label = $Status

var _editor: Dictionary = {}
var _today: Dictionary = {}
var _history: Array = []
var _rumor_options: Array = []  # for bribe popup
var _bribe_window: Window = null

func _ready() -> void:
	visible = false
	ApiClient.generic_received.connect(_on_recv)
	ApiClient.generic_failed.connect(_on_fail)

func toggle() -> void:
	visible = not visible
	if visible:
		_refresh_all()

func _input(event: InputEvent) -> void:
	if visible and event.is_action_pressed("ui_cancel"):
		toggle()
		get_viewport().set_input_as_handled()

func _refresh_all() -> void:
	ApiClient.http_get("gz_today", "/gazette/today")
	ApiClient.http_get("gz_editor", "/gazette/editor")
	ApiClient.http_get("gz_history", "/gazette/history?limit=10")
	ApiClient.http_get("gz_rumors", "/rumors")

func _on_recv(tag: String, payload: Variant) -> void:
	if tag == "gz_today":
		_today = payload as Dictionary
		_render_main()
	elif tag == "gz_editor":
		_editor = payload as Dictionary
		_render_main()
	elif tag == "gz_history":
		_history = payload as Array
		_render_history()
	elif tag == "gz_rumors":
		_rumor_options = payload as Array
	elif tag == "gz_bribe":
		var d := payload as Dictionary
		var via := str(d.get("paid_via", "?"))
		var cash := float(d.get("paid_cash", 0))
		status.text = "✅ 收买成功 — 通过 %s（花费 ¥%.0f）。下期日报应用。" % [via, cash]
		if _bribe_window:
			_bribe_window.queue_free()
			_bribe_window = null
		_refresh_all()

func _on_fail(tag: String, error: String) -> void:
	if tag.begins_with("gz_"):
		status.text = "请求失败：%s" % error

func _render_main() -> void:
	if _today.is_empty() and _editor.is_empty():
		return
	var ed_name := _current_editor_name()
	if not _today.get("published", true):
		header.text = "Day %d · 主笔 %s · 今日报纸尚未发布" % [int(_today.get("day", 0)), ed_name]
		body_label.text = "（每 10 分钟现实时间发布一份。等等就好。）"
		_render_sidebar([], [])
		return
	header.text = "%s" % str(_today.get("title", ""))
	body_label.text = str(_today.get("body", ""))
	_render_sidebar(_today.get("highlighted_rumors", []), _today.get("suppressed_rumors", []))

func _current_editor_name() -> String:
	var cur := str(_editor.get("current", ""))
	for c in _editor.get("candidates", []):
		var d := c as Dictionary
		if str(d.get("npc_id", "")) == cur:
			return str(d.get("name", cur))
	return cur

func _render_sidebar(highlights: Variant, suppresses: Variant) -> void:
	for c in sidebar.get_children():
		c.queue_free()
	var t := Label.new()
	t.text = "—— 今日关注 ——"
	t.add_theme_font_size_override("font_size", 14)
	sidebar.add_child(t)
	var hl_list: Array = highlights as Array if highlights != null else []
	var sp_list: Array = suppresses as Array if suppresses != null else []
	if hl_list.is_empty() and sp_list.is_empty():
		var l := Label.new()
		l.text = "（今日无主笔特别关注/回避）"
		l.modulate = Color(0.7, 0.7, 0.7)
		l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		l.custom_minimum_size = Vector2(250, 0)
		sidebar.add_child(l)
	for r in hl_list:
		var l := Label.new()
		l.text = "🔥 推高: %s" % str(r)
		l.modulate = Color(1, 0.7, 0.5)
		sidebar.add_child(l)
	for r in sp_list:
		var l := Label.new()
		l.text = "🤐 压低: %s" % str(r)
		l.modulate = Color(0.6, 0.7, 1)
		sidebar.add_child(l)
	# Editor candidates
	var sep := HSeparator.new()
	sidebar.add_child(sep)
	var et := Label.new()
	et.text = "—— 主笔候选 ——"
	et.add_theme_font_size_override("font_size", 14)
	sidebar.add_child(et)
	for c in _editor.get("candidates", []):
		var d := c as Dictionary
		var lbl := Label.new()
		var marker: String = "★ " if str(d.get("npc_id", "")) == str(_editor.get("current", "")) else "  "
		lbl.text = "%s%s 威望 %.1f" % [marker, str(d.get("name", "")), float(d.get("reputation", 0))]
		if str(d.get("npc_id", "")) == str(_editor.get("current", "")):
			lbl.modulate = Color(1, 0.9, 0.5)
		sidebar.add_child(lbl)
	# Bribe button
	var bb := Button.new()
	bb.text = "🔥 收买主笔"
	bb.pressed.connect(_open_bribe_window)
	sidebar.add_child(bb)

func _render_history() -> void:
	for c in history_row.get_children():
		c.queue_free()
	var lbl := Label.new()
	lbl.text = "历史："
	history_row.add_child(lbl)
	for h in _history:
		var d := h as Dictionary
		var b := Button.new()
		b.text = "Day %d" % int(d.get("day", 0))
		b.pressed.connect(_show_history_entry.bind(d))
		history_row.add_child(b)

func _show_history_entry(g: Dictionary) -> void:
	header.text = str(g.get("title", ""))
	body_label.text = str(g.get("body", ""))
	_render_sidebar(g.get("highlighted_rumors", []), g.get("suppressed_rumors", []))

func _open_bribe_window() -> void:
	if _bribe_window:
		_bribe_window.queue_free()
	_bribe_window = Window.new()
	_bribe_window.title = "收买主笔"
	_bribe_window.size = Vector2i(560, 320)
	_bribe_window.unresizable = true
	_bribe_window.always_on_top = true
	_bribe_window.close_requested.connect(func(): _bribe_window.queue_free(); _bribe_window = null)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 8)
	v.position = Vector2(16, 16)
	v.size = Vector2(528, 280)
	_bribe_window.add_child(v)
	v.add_child(_lbl("选择要操作的谣言："))
	var rumor_btn := OptionButton.new()
	for r in _rumor_options:
		var d := r as Dictionary
		var claim_str: String = str(d.get("claim", ""))
		if claim_str.length() > 35:
			claim_str = claim_str.substr(0, 35)
		rumor_btn.add_item("[%s] %s" % [str(d.get("topic", "")), claim_str])
		rumor_btn.set_item_metadata(rumor_btn.item_count - 1, str(d.get("id", "")))
	v.add_child(rumor_btn)
	v.add_child(_lbl("\n选择方向："))
	var dir_btn := OptionButton.new()
	dir_btn.add_item("highlight 推高（×1.2）")
	dir_btn.set_item_metadata(0, "highlight")
	dir_btn.add_item("suppress 压低（×0.7）")
	dir_btn.set_item_metadata(1, "suppress")
	dir_btn.add_item("omit 完全省略")
	dir_btn.set_item_metadata(2, "omit")
	v.add_child(dir_btn)
	var hint := Label.new()
	hint.text = "费用：现金 ¥5000，或主笔威望 ≥5 免费。下期日报生效。"
	hint.modulate = Color(0.85, 0.85, 0.6)
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	v.add_child(hint)
	var submit := Button.new()
	submit.text = "提交收买"
	submit.pressed.connect(func():
		if rumor_btn.item_count == 0:
			return
		var rid: String = rumor_btn.get_item_metadata(rumor_btn.selected)
		var d: String = dir_btn.get_item_metadata(dir_btn.selected)
		ApiClient.http_post("gz_bribe", "/gazette/bribe", {"rumor_id": rid, "direction": d})
	)
	v.add_child(submit)
	add_child(_bribe_window)
	_bribe_window.popup_centered()

func _lbl(text: String) -> Label:
	var l := Label.new()
	l.text = text
	return l
