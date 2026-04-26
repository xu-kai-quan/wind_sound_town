extends CanvasLayer

@onready var mode_toggle: CheckButton = $ModeToggle
@onready var gate_hint: Label = $GateHint
@onready var contracts_list: VBoxContainer = $ContractsList
@onready var order_box: VBoxContainer = $OrderBox
@onready var positions_box: VBoxContainer = $PositionsBox
@onready var status: Label = $Status

var _is_sim: bool = false
var _level: Dictionary = {}
var _contracts: Array = []
var _selected_contract_id: String = ""
var _side_btn: OptionButton = null
var _qty_edit: SpinBox = null
var _refresh_timer: Timer

func _ready() -> void:
	visible = false
	mode_toggle.toggled.connect(_on_mode_toggled)
	ApiClient.generic_received.connect(_on_recv)
	ApiClient.generic_failed.connect(_on_fail)
	_build_order_box()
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

func _on_mode_toggled(pressed: bool) -> void:
	_is_sim = pressed
	mode_toggle.text = "模拟单沙盒（已开）" if pressed else "模拟单沙盒"
	_refresh_all()

func _refresh_all() -> void:
	ApiClient.http_get("fut_contracts", "/futures/contracts")
	var pos_path: String = "/futures/positions?is_sim=true" if _is_sim else "/futures/positions"
	ApiClient.http_get("fut_positions", pos_path)
	ApiClient.http_get("fut_level", "/level")
	if _is_sim:
		ApiClient.http_get("fut_sim_status", "/futures/sim/status")

func _on_recv(tag: String, payload: Variant) -> void:
	if tag == "fut_contracts":
		_contracts = payload as Array
		_render_contracts()
	elif tag == "fut_positions":
		_render_positions(payload as Array)
	elif tag == "fut_level":
		_level = payload as Dictionary
		_apply_level()
	elif tag == "fut_sim_status":
		_render_sim_banner(payload as Dictionary)
	elif tag == "fut_open":
		var d := payload as Dictionary
		status.text = "开仓 %s × %g @ %.2f  保证金 ¥%.2f" % [
			str(d.get("contract_id", "")), float(d.get("qty", 0)),
			float(d.get("fill_price", 0)), float(d.get("margin", 0))
		]
		_refresh_all()
	elif tag == "fut_close":
		var d := payload as Dictionary
		status.text = "平仓 @ %.2f  实现盈亏 %+.2f" % [
			float(d.get("fill_price", 0)), float(d.get("realized_pnl", 0))
		]
		_refresh_all()
	elif tag == "fut_rollover":
		var d := payload as Dictionary
		var c: Dictionary = d.get("closed", {})
		status.text = "移仓成功  平 %s pnl %+.2f" % [
			str(c.get("contract_id", "")), float(c.get("realized_pnl", 0))
		]
		_refresh_all()

func _on_fail(tag: String, error: String) -> void:
	if tag.begins_with("fut_"):
		status.text = "操作失败：%s" % error

func _apply_level() -> void:
	var unlocked: Dictionary = _level.get("unlocked", {})
	var prog: Dictionary = _level.get("progress", {})
	var lvl := str(_level.get("level", "L1"))
	if _is_sim:
		if not bool(unlocked.get("futures_sim", false)):
			gate_hint.text = "[%s] 期货模拟单未解锁 — %s" % [lvl, _why_locked("futures_sim", prog)]
		else:
			gate_hint.text = "[%s] 模拟沙盒已解锁，请大胆试错（不影响真仓）" % lvl
	else:
		if not bool(unlocked.get("futures_real", false)):
			gate_hint.text = "[%s] 期货真仓未解锁 — %s（可先点右上「模拟单沙盒」练习）" % [lvl, _why_locked("futures_real", prog)]
		else:
			gate_hint.text = "[%s] 期货真仓已解锁" % lvl

func _why_locked(target: String, prog: Dictionary) -> String:
	if target == "spot_margin":
		return "距离 L2 还差 %d 笔交易" % int(prog.get("trades_to_L2", 10))
	if target == "futures_sim":
		return "需先经历一次强平（任何形式的爆仓）"
	if target == "futures_real":
		return "需先在模拟单完成 %d 笔（当前 %d）" % [
			int(prog.get("sim_grad_threshold", 5)), int(prog.get("sim_grad_count", 0))
		]
	return "请先满足前置条件"

func _render_sim_banner(d: Dictionary) -> void:
	if not _is_sim:
		return
	var grad := int(d.get("grad_count", 0))
	var th := int(d.get("threshold", 5))
	var graduated := bool(d.get("graduated", false))
	if graduated:
		gate_hint.text += "  ✅ 已毕业 (%d/%d)" % [grad, th]
	else:
		gate_hint.text += "  📊 模拟笔数 %d/%d" % [grad, th]

func _render_contracts() -> void:
	for c in contracts_list.get_children():
		c.queue_free()
	var hdr := Label.new()
	hdr.text = "合约列表（基差 = 期货价 - 现货价 ÷ 现货价）"
	contracts_list.add_child(hdr)
	for c in _contracts:
		var d := c as Dictionary
		var b := Button.new()
		var cid := str(d.get("id", ""))
		var spot := float(d.get("spot_price", 0))
		var fut := float(d.get("price", 0))
		var basis_pct: float = ((fut - spot) / spot * 100) if spot > 0 else 0.0
		var d2e := float(d.get("days_to_expiry", 0))
		b.text = "%-12s  期 %.2f  现 %.2f  基差 %+.2f%%  剩 %.0f 天" % [cid, fut, spot, basis_pct, d2e]
		b.toggle_mode = true
		b.button_pressed = (cid == _selected_contract_id)
		b.pressed.connect(_on_select.bind(cid))
		contracts_list.add_child(b)

func _on_select(cid: String) -> void:
	_selected_contract_id = cid
	for c in contracts_list.get_children():
		if c is Button:
			(c as Button).button_pressed = (c.text.find(cid) == 0)
	status.text = "已选 %s" % cid

func _build_order_box() -> void:
	for c in order_box.get_children():
		c.queue_free()
	var t := Label.new()
	t.text = "下单（先在左侧选合约）"
	order_box.add_child(t)
	var side_row := HBoxContainer.new()
	order_box.add_child(side_row)
	side_row.add_child(_lbl("方向: "))
	_side_btn = OptionButton.new()
	_side_btn.add_item("long 多 (赌涨)", 0)
	_side_btn.add_item("short 空 (赌跌)", 1)
	side_row.add_child(_side_btn)
	var qty_row := HBoxContainer.new()
	order_box.add_child(qty_row)
	qty_row.add_child(_lbl("数量: "))
	_qty_edit = SpinBox.new()
	_qty_edit.min_value = 1
	_qty_edit.max_value = 100
	_qty_edit.value = 1
	qty_row.add_child(_qty_edit)
	var open_btn := Button.new()
	open_btn.text = "开仓"
	open_btn.pressed.connect(_on_open)
	order_box.add_child(open_btn)

func _lbl(text: String) -> Label:
	var l := Label.new()
	l.text = text
	return l

func _on_open() -> void:
	if _selected_contract_id.is_empty():
		status.text = "请先选择合约"
		return
	var side: String = "long" if _side_btn.selected == 0 else "short"
	ApiClient.http_post("fut_open", "/futures/open", {
		"contract_id": _selected_contract_id,
		"side": side,
		"qty": _qty_edit.value,
		"is_sim": _is_sim,
	})

func _render_positions(positions: Array) -> void:
	for c in positions_box.get_children():
		c.queue_free()
	var hdr := Label.new()
	hdr.text = "—— %s 持仓 ——" % ("模拟" if _is_sim else "真仓")
	positions_box.add_child(hdr)
	if positions.is_empty():
		positions_box.add_child(_lbl("（暂无持仓）"))
		return
	for p in positions:
		var d := p as Dictionary
		var row := HBoxContainer.new()
		var cid := str(d.get("contract_id", ""))
		var l := Label.new()
		l.text = "%-12s %s × %g  均 %.2f  现 %.2f  浮盈 %+.2f  剩 %.0f 天" % [
			cid, str(d.get("side", "")), float(d.get("qty", 0)),
			float(d.get("avg_price", 0)), float(d.get("current_price", 0)),
			float(d.get("unrealized_pnl", 0)), float(d.get("days_to_expiry", 0))
		]
		l.custom_minimum_size = Vector2(620, 0)
		row.add_child(l)
		var close_btn := Button.new()
		close_btn.text = "全部平仓"
		close_btn.pressed.connect(_on_close.bind(cid, float(d.get("qty", 0))))
		row.add_child(close_btn)
		# 找同标的远月合约用于移仓
		var sym := str(d.get("symbol", ""))
		var far := _find_other_contract(sym, cid)
		if far != "":
			var roll_btn := Button.new()
			roll_btn.text = "移仓→%s" % far.split("-")[1]
			roll_btn.pressed.connect(_on_rollover.bind(cid, far))
			row.add_child(roll_btn)
		positions_box.add_child(row)

func _find_other_contract(symbol: String, current_id: String) -> String:
	for c in _contracts:
		var d := c as Dictionary
		if str(d.get("symbol", "")) == symbol and str(d.get("id", "")) != current_id:
			return str(d.get("id", ""))
	return ""

func _on_close(cid: String, qty: float) -> void:
	ApiClient.http_post("fut_close", "/futures/close", {
		"contract_id": cid, "qty": qty, "is_sim": _is_sim,
	})

func _on_rollover(from_cid: String, to_cid: String) -> void:
	ApiClient.http_post("fut_rollover", "/futures/rollover", {
		"from_contract": from_cid, "to_contract": to_cid, "is_sim": _is_sim,
	})
