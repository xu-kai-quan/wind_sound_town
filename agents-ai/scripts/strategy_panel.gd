extends CanvasLayer

@onready var left_box: VBoxContainer = $LeftBox
@onready var config_box: VBoxContainer = $ConfigBox
@onready var instances_box: VBoxContainer = $InstancesBox
@onready var status: Label = $Status

const SYMBOLS := ["NVDA", "TSLA", "ETH", "HSI", "GOLD"]

var _cards: Array = []
var _selected_card: Dictionary = {}
var _selected_symbol: String = "NVDA"
var _param_inputs: Dictionary = {}    # name -> SpinBox
var _alloc_input: SpinBox = null
var _refresh_timer: Timer

func _ready() -> void:
	visible = false
	ApiClient.generic_received.connect(_on_recv)
	ApiClient.generic_failed.connect(_on_fail)
	_refresh_timer = Timer.new()
	_refresh_timer.wait_time = 5.0
	_refresh_timer.autostart = false
	_refresh_timer.timeout.connect(_refresh_instances)
	add_child(_refresh_timer)

func toggle() -> void:
	visible = not visible
	if visible:
		_refresh_timer.start()
		ApiClient.http_get("strat_cards", "/strategy/cards")
		_refresh_instances()
	else:
		_refresh_timer.stop()

func _input(event: InputEvent) -> void:
	if visible and event.is_action_pressed("ui_cancel"):
		toggle()
		get_viewport().set_input_as_handled()

func _refresh_instances() -> void:
	ApiClient.http_get("strat_instances", "/strategy/instances")

func _on_recv(tag: String, payload: Variant) -> void:
	if tag == "strat_cards":
		_cards = payload as Array
		_render_card_list()
	elif tag == "strat_instances":
		_render_instances(payload as Array)
	elif tag == "strat_create":
		var d := payload as Dictionary
		status.text = "策略 #%d 已上线" % int(d.get("id", 0))
		_refresh_instances()
	elif tag == "strat_status":
		status.text = "策略状态已更新"
		_refresh_instances()

func _on_fail(tag: String, error: String) -> void:
	if tag.begins_with("strat_"):
		status.text = "操作失败：%s" % error

func _render_card_list() -> void:
	for c in left_box.get_children():
		c.queue_free()
	var hdr := Label.new()
	hdr.text = "选择一张策略卡"
	left_box.add_child(hdr)
	for card in _cards:
		var d := card as Dictionary
		var p := PanelContainer.new()
		p.custom_minimum_size = Vector2(420, 90)
		var v := VBoxContainer.new()
		p.add_child(v)
		var name_l := Label.new()
		name_l.text = "[%s] %s" % [str(d.get("id", "")), str(d.get("name", ""))]
		name_l.add_theme_font_size_override("font_size", 16)
		v.add_child(name_l)
		var blurb := Label.new()
		blurb.text = str(d.get("blurb", ""))
		blurb.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		blurb.custom_minimum_size = Vector2(400, 40)
		v.add_child(blurb)
		var btn := Button.new()
		btn.text = "选择此卡"
		btn.pressed.connect(_on_pick_card.bind(d))
		v.add_child(btn)
		left_box.add_child(p)

func _on_pick_card(card: Dictionary) -> void:
	_selected_card = card
	_render_config()
	status.text = "已选 [%s] %s — 配置参数后点启动" % [str(card.get("id", "")), str(card.get("name", ""))]

func _render_config() -> void:
	for c in config_box.get_children():
		c.queue_free()
	if _selected_card.is_empty():
		var t := Label.new()
		t.text = "← 先在左侧选一张策略卡"
		config_box.add_child(t)
		return
	var hdr := Label.new()
	hdr.text = "配置 [%s]：%s" % [str(_selected_card.get("id", "")), str(_selected_card.get("name", ""))]
	hdr.add_theme_font_size_override("font_size", 16)
	config_box.add_child(hdr)
	var hint := Label.new()
	hint.text = "💡 " + str(_selected_card.get("lecture_hint", ""))
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint.modulate = Color(1, 0.85, 0.5)
	hint.custom_minimum_size = Vector2(440, 40)
	config_box.add_child(hint)
	# 标的选择
	var sym_row := HBoxContainer.new()
	sym_row.add_child(_lbl("标的: "))
	for s in SYMBOLS:
		var b := Button.new()
		b.text = s
		b.toggle_mode = true
		b.button_pressed = (s == _selected_symbol)
		b.pressed.connect(_on_pick_symbol.bind(s))
		sym_row.add_child(b)
	config_box.add_child(sym_row)
	# 参数
	_param_inputs.clear()
	var schema: Dictionary = _selected_card.get("params_schema", {})
	for k in schema:
		var meta: Dictionary = schema[k]
		var row := HBoxContainer.new()
		row.add_child(_lbl(str(meta.get("label", k)) + ": "))
		var sb := SpinBox.new()
		sb.min_value = 0.0
		sb.max_value = 100000.0
		sb.step = 0.5 if str(meta.get("type", "")) == "float" else 1.0
		sb.value = float(meta.get("default", 1))
		_param_inputs[k] = sb
		row.add_child(sb)
		config_box.add_child(row)
	# 资金
	var alloc_row := HBoxContainer.new()
	alloc_row.add_child(_lbl("分配资金 ¥: "))
	_alloc_input = SpinBox.new()
	_alloc_input.min_value = 100
	_alloc_input.max_value = 100000
	_alloc_input.step = 100
	_alloc_input.value = 5000
	alloc_row.add_child(_alloc_input)
	config_box.add_child(alloc_row)
	# 启动
	var start_btn := Button.new()
	start_btn.text = "▶ 启动策略"
	start_btn.pressed.connect(_on_start)
	config_box.add_child(start_btn)

func _on_pick_symbol(s: String) -> void:
	_selected_symbol = s
	_render_config()

func _lbl(t: String) -> Label:
	var l := Label.new()
	l.text = t
	return l

func _on_start() -> void:
	if _selected_card.is_empty():
		status.text = "请先选择策略卡"
		return
	var params: Dictionary = {}
	for k in _param_inputs:
		params[k] = (_param_inputs[k] as SpinBox).value
	ApiClient.http_post("strat_create", "/strategy/create", {
		"card_type": str(_selected_card.get("id", "")),
		"symbol": _selected_symbol,
		"params": params,
		"allocated_cash": _alloc_input.value,
	})

func _render_instances(instances: Array) -> void:
	for c in instances_box.get_children():
		c.queue_free()
	var hdr := Label.new()
	hdr.text = "—— 在跑/历史策略 ——"
	instances_box.add_child(hdr)
	if instances.is_empty():
		instances_box.add_child(_lbl("（暂无策略实例）"))
		return
	for inst in instances:
		var d := inst as Dictionary
		var row := HBoxContainer.new()
		var sid := int(d.get("id", 0))
		var stat := str(d.get("status", "?"))
		var l := Label.new()
		l.text = "#%d [%s] %s/%s pos=%g @ %.2f cur=%.2f 实现 %+.2f 浮 %+.2f n=%d" % [
			sid, stat, str(d.get("card_type", "")), str(d.get("symbol", "")),
			float(d.get("position_qty", 0)), float(d.get("position_avg", 0)),
			float(d.get("current_price", 0)), float(d.get("realized_pnl", 0)),
			float(d.get("unrealized_pnl", 0)), int(d.get("n_trades", 0)),
		]
		l.custom_minimum_size = Vector2(700, 0)
		if stat == "stopped":
			l.modulate = Color(0.6, 0.6, 0.6)
		elif float(d.get("realized_pnl", 0)) < 0:
			l.modulate = Color(1, 0.7, 0.7)
		row.add_child(l)
		if stat == "running":
			var pause := Button.new()
			pause.text = "⏸"
			pause.pressed.connect(_on_set_status.bind(sid, "paused"))
			row.add_child(pause)
			var stop := Button.new()
			stop.text = "⏹"
			stop.pressed.connect(_on_set_status.bind(sid, "stopped"))
			row.add_child(stop)
		elif stat == "paused":
			var resume := Button.new()
			resume.text = "▶"
			resume.pressed.connect(_on_set_status.bind(sid, "running"))
			row.add_child(resume)
			var stop := Button.new()
			stop.text = "⏹"
			stop.pressed.connect(_on_set_status.bind(sid, "stopped"))
			row.add_child(stop)
		instances_box.add_child(row)

func _on_set_status(sid: int, status_value: String) -> void:
	ApiClient.http_post("strat_status", "/strategy/%d/status" % sid, {"status": status_value})
