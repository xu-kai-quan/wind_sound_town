extends CanvasLayer

@onready var left_box: VBoxContainer = $LeftBox
@onready var right_box: VBoxContainer = $RightBox
@onready var port_box: VBoxContainer = $PortfolioBox
@onready var status: Label = $Status

var _selected_symbol: String = ""
var _assets: Array = []
var _qty_edit: SpinBox = null
var _side_btn: OptionButton = null
var _lev_edit: SpinBox = null
var _cost_lbl: Label = null
var _refresh_timer: Timer

func _ready() -> void:
	visible = false
	ApiClient.generic_received.connect(_on_recv)
	ApiClient.generic_failed.connect(_on_fail)
	_build_right()
	_refresh_timer = Timer.new()
	_refresh_timer.wait_time = 5.0
	_refresh_timer.autostart = false
	_refresh_timer.timeout.connect(_refresh_all)
	add_child(_refresh_timer)

func toggle() -> void:
	visible = not visible
	if visible:
		_refresh_timer.start()
		_refresh_all()
	else:
		_refresh_timer.stop()

func _input(event: InputEvent) -> void:
	if visible and event.is_action_pressed("ui_cancel"):
		toggle()
		get_viewport().set_input_as_handled()

func _refresh_all() -> void:
	ApiClient.http_get("trade_assets", "/assets")
	ApiClient.http_get("trade_portfolio", "/portfolio")
	ApiClient.http_get("trade_level", "/level")

func _on_recv(tag: String, payload: Variant) -> void:
	if tag == "trade_assets":
		_assets = payload as Array
		_render_assets()
		_update_cost()
	elif tag == "trade_portfolio":
		_render_portfolio(payload as Dictionary)
	elif tag == "trade_level":
		_apply_level(payload as Dictionary)
	elif tag == "trade_order":
		var d := payload as Dictionary
		status.text = "成交 #%d  @ %.2f  剩余现金 ¥%.2f" % [
			int(d.get("trade_id", 0)), float(d.get("fill_price", 0)), float(d.get("cash_after", 0))
		]
		_refresh_all()

func _on_fail(tag: String, error: String) -> void:
	if tag == "trade_order":
		status.text = "下单失败：%s" % error

func _apply_level(d: Dictionary) -> void:
	if _lev_edit == null:
		return
	var unlocked: Dictionary = d.get("unlocked", {})
	var can_margin: bool = bool(unlocked.get("spot_margin", false))
	if can_margin:
		_lev_edit.max_value = 2.0
		_lev_edit.editable = true
	else:
		_lev_edit.max_value = 1.0
		_lev_edit.value = 1.0
		_lev_edit.editable = false
	# 在 status 行显示当前等级 + 限制
	var lvl := str(d.get("level", "L1"))
	var prog: Dictionary = d.get("progress", {})
	if not can_margin:
		var n := int(prog.get("trades_to_L2", 10))
		status.text = "[%s] 杠杆未解锁  距离 L2 还差 %d 笔交易" % [lvl, n]

func _render_assets() -> void:
	for c in left_box.get_children():
		c.queue_free()
	var hdr := Label.new()
	hdr.text = "市场行情（点击选中）"
	left_box.add_child(hdr)
	for a in _assets:
		var d := a as Dictionary
		var b := Button.new()
		var sym := str(d.get("symbol", ""))
		b.text = "%s  %s  ¥%.2f  (%+.2f%%)" % [sym, str(d.get("name", "")), float(d.get("price", 0)), float(d.get("change_pct", 0)) * 100]
		b.toggle_mode = true
		b.button_pressed = (sym == _selected_symbol)
		b.pressed.connect(_on_select.bind(sym))
		left_box.add_child(b)

func _render_portfolio(p: Dictionary) -> void:
	for c in port_box.get_children():
		c.queue_free()
	var t := Label.new()
	t.text = "—— 我的持仓 ——"
	port_box.add_child(t)
	var cash_lbl := Label.new()
	cash_lbl.text = "现金 ¥%.2f  |  总资产 ¥%.2f  |  浮盈 ¥%.2f" % [
		float(p.get("cash", 0)), float(p.get("total_assets", 0)), float(p.get("unrealized_pnl", 0))
	]
	port_box.add_child(cash_lbl)
	var positions: Array = p.get("positions", [])
	for pos in positions:
		var d := pos as Dictionary
		var l := Label.new()
		l.text = "  %s × %g  均价 %.2f  现价 %.2f  浮盈 %+.2f (%+.2f%%)" % [
			str(d.get("symbol", "")), float(d.get("qty", 0)), float(d.get("avg_price", 0)),
			float(d.get("current_price", 0)), float(d.get("unrealized_pnl", 0)),
			float(d.get("unrealized_pnl_pct", 0)) * 100,
		]
		var lev: float = float(d.get("leverage", 1.0))
		if lev > 1.0:
			l.text += "  ⚠ 杠杆 x%.1f 借 ¥%.0f" % [lev, float(d.get("borrowed", 0))]
			l.modulate = Color(1, 0.7, 0.5)
		port_box.add_child(l)

func _build_right() -> void:
	for c in right_box.get_children():
		c.queue_free()
	var t := Label.new()
	t.text = "下单（先在左侧选标的）"
	right_box.add_child(t)
	var side_row := HBoxContainer.new()
	right_box.add_child(side_row)
	var side_lbl := Label.new()
	side_lbl.text = "方向: "
	side_row.add_child(side_lbl)
	_side_btn = OptionButton.new()
	_side_btn.add_item("buy 买入", 0)
	_side_btn.add_item("sell 卖出", 1)
	_side_btn.item_selected.connect(_on_side_changed)
	side_row.add_child(_side_btn)
	var qty_row := HBoxContainer.new()
	right_box.add_child(qty_row)
	var qty_lbl := Label.new()
	qty_lbl.text = "数量: "
	qty_row.add_child(qty_lbl)
	_qty_edit = SpinBox.new()
	_qty_edit.min_value = 1
	_qty_edit.max_value = 10000
	_qty_edit.step = 1
	_qty_edit.value = 1
	_qty_edit.value_changed.connect(_on_qty_changed)
	qty_row.add_child(_qty_edit)
	var lev_row := HBoxContainer.new()
	right_box.add_child(lev_row)
	var lev_lbl := Label.new()
	lev_lbl.text = "杠杆: "
	lev_row.add_child(lev_lbl)
	_lev_edit = SpinBox.new()
	_lev_edit.min_value = 1.0
	_lev_edit.max_value = 2.0
	_lev_edit.step = 0.1
	_lev_edit.value = 1.0
	_lev_edit.value_changed.connect(_on_qty_changed)
	lev_row.add_child(_lev_edit)
	var lev_warn := Label.new()
	lev_warn.text = "  (>1 即借款，跌到维持线会强平)"
	lev_warn.modulate = Color(1, 0.7, 0.5)
	lev_row.add_child(lev_warn)
	_cost_lbl = Label.new()
	_cost_lbl.text = "估算: —"
	right_box.add_child(_cost_lbl)
	var submit := Button.new()
	submit.text = "提交订单"
	submit.pressed.connect(_on_submit)
	right_box.add_child(submit)

func _on_select(sym: String) -> void:
	_selected_symbol = sym
	for c in left_box.get_children():
		if c is Button:
			(c as Button).button_pressed = (c.text.begins_with(sym))
	_update_cost()

func _on_side_changed(_idx: int) -> void:
	_update_cost()

func _on_qty_changed(_v: float) -> void:
	_update_cost()

func _update_cost() -> void:
	if _selected_symbol.is_empty():
		_cost_lbl.text = "估算: 选个标的先"
		return
	var price := 0.0
	for a in _assets:
		if (a as Dictionary).get("symbol", "") == _selected_symbol:
			price = float((a as Dictionary).get("price", 0))
			break
	var qty: float = _qty_edit.value
	var lev: float = _lev_edit.value if _lev_edit else 1.0
	var notional := price * qty
	if lev > 1.0:
		var margin := notional / lev
		var borrowed := notional - margin
		_cost_lbl.text = "总市值 ¥%.2f = 自筹 ¥%.2f + 借款 ¥%.2f" % [notional, margin, borrowed]
	else:
		_cost_lbl.text = "估算: %s × %g × %.2f = ¥%.2f" % [_selected_symbol, qty, price, notional]

func _on_submit() -> void:
	if _selected_symbol.is_empty():
		status.text = "请先选择标的"
		return
	var side: String = "buy" if _side_btn.selected == 0 else "sell"
	status.text = "提交中..."
	ApiClient.http_post("trade_order", "/spot/order", {
		"symbol": _selected_symbol,
		"side": side,
		"qty": _qty_edit.value,
		"leverage": _lev_edit.value if _lev_edit else 1.0,
	})
