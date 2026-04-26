extends CanvasLayer

@onready var list_box: VBoxContainer = $ListBox
@onready var generate_btn: Button = $GenerateBtn
@onready var body_label: Label = $BodyScroll/BodyLabel
@onready var metrics_box: VBoxContainer = $MetricsBox
@onready var status: Label = $Status

func _ready() -> void:
	visible = false
	ApiClient.generic_received.connect(_on_recv)
	ApiClient.generic_failed.connect(_on_fail)
	generate_btn.pressed.connect(_on_generate)

func toggle() -> void:
	visible = not visible
	if visible:
		_refresh_list()

func _input(event: InputEvent) -> void:
	if visible and event.is_action_pressed("ui_cancel"):
		toggle()
		get_viewport().set_input_as_handled()

func _refresh_list() -> void:
	ApiClient.http_get("rv_list", "/review/list?limit=20")

func _on_recv(tag: String, payload: Variant) -> void:
	if tag == "rv_list":
		_render_list(payload as Array)
	elif tag.begins_with("rv_get_"):
		_render_body(payload as Dictionary)
	elif tag == "rv_gen":
		status.text = "✅ 已生成新复盘"
		_refresh_list()

func _on_fail(tag: String, error: String) -> void:
	if tag.begins_with("rv_"):
		status.text = "请求失败：%s" % error

func _render_list(items: Array) -> void:
	for c in list_box.get_children():
		c.queue_free()
	if items.is_empty():
		var l := Label.new()
		l.text = "（暂无复盘 —\n等到第一周结束 \n或点下方按钮）"
		l.modulate = Color(0.7, 0.7, 0.7)
		list_box.add_child(l)
		return
	for it in items:
		var d := it as Dictionary
		var b := Button.new()
		var ptype := str(d.get("period_type", "?"))
		var idx := int(d.get("period_index", 0))
		var label: String = "📅" if ptype == "week" else "📆"
		b.text = "%s %s %d" % [label, "第 %d 周" % idx if ptype == "week" else "第 %d 季度" % idx, 0]
		b.alignment = HORIZONTAL_ALIGNMENT_LEFT
		b.pressed.connect(_on_pick.bind(ptype, idx))
		list_box.add_child(b)

func _on_pick(ptype: String, idx: int) -> void:
	body_label.text = "加载中..."
	ApiClient.http_get("rv_get_%s_%d" % [ptype, idx], "/review/%s/%d" % [ptype, idx])

func _render_body(report: Dictionary) -> void:
	body_label.text = str(report.get("body", ""))
	_render_metrics(report)

func _render_metrics(report: Dictionary) -> void:
	for c in metrics_box.get_children():
		c.queue_free()
	var hdr := Label.new()
	hdr.text = str(report.get("title", ""))
	hdr.modulate = Color(1, 0.95, 0.7)
	hdr.add_theme_font_size_override("font_size", 13)
	hdr.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	metrics_box.add_child(hdr)

	var sep1 := HSeparator.new()
	metrics_box.add_child(sep1)

	var metrics: Dictionary = report.get("metrics", {})
	var trades: Dictionary = metrics.get("trades", {})
	var t := Label.new()
	t.text = "—— 交易数据 ——"
	t.add_theme_font_size_override("font_size", 13)
	metrics_box.add_child(t)

	_kv("成交笔数", str(int(trades.get("n_trades", 0))))
	_kv("强平次数", str(int(trades.get("n_liquidations", 0))))
	var pnl := float(trades.get("total_realized_pnl", 0))
	var pnl_lbl := _kv("实现盈亏", "¥%+.2f" % pnl)
	if pnl > 0:
		pnl_lbl.modulate = Color(0.5, 1, 0.5)
	elif pnl < 0:
		pnl_lbl.modulate = Color(1, 0.5, 0.5)

	var by_sym: Dictionary = trades.get("by_symbol", {})
	if not by_sym.is_empty():
		var sm := Label.new()
		sm.text = "按标的："
		sm.add_theme_font_size_override("font_size", 12)
		metrics_box.add_child(sm)
		for sym in by_sym:
			_kv("  %s" % sym, "¥%+.2f" % float(by_sym[sym]))

	var sep2 := HSeparator.new()
	metrics_box.add_child(sep2)

	var should: Array = report.get("should_have_learned", [])
	if not should.is_empty():
		var sl := Label.new()
		sl.text = "⚠ 应学未学："
		sl.add_theme_font_size_override("font_size", 13)
		sl.modulate = Color(1, 0.7, 0.4)
		metrics_box.add_child(sl)
		for c in should:
			var l := Label.new()
			l.text = "  • " + str(c)
			l.modulate = Color(1, 0.85, 0.6)
			metrics_box.add_child(l)

func _kv(k: String, v: String) -> Label:
	var row := HBoxContainer.new()
	var kl := Label.new()
	kl.text = k + " "
	kl.custom_minimum_size = Vector2(96, 0)
	row.add_child(kl)
	var vl := Label.new()
	vl.text = v
	row.add_child(vl)
	metrics_box.add_child(row)
	return vl

func _on_generate() -> void:
	status.text = "生成中（LLM 调用约 10-20s）..."
	ApiClient.http_post("rv_gen", "/review/generate_now", {})
