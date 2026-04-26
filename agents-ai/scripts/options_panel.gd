extends CanvasLayer

@onready var symbol_picker: HBoxContainer = $SymbolPicker
@onready var gate_hint: Label = $GateHint
@onready var chain_box: VBoxContainer = $ChainScroll/ChainBox
@onready var positions_box: VBoxContainer = $PositionsBox
@onready var status: Label = $Status

const SYMBOLS := ["NVDA", "TSLA", "ETH", "HSI", "GOLD"]

var _selected_symbol: String = "NVDA"
var _level: Dictionary = {}
var _refresh_timer: Timer

func _ready() -> void:
	visible = false
	ApiClient.generic_received.connect(_on_recv)
	ApiClient.generic_failed.connect(_on_fail)
	_build_symbol_picker()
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
	ApiClient.http_get("opt_chain", "/options/chain?symbol=%s" % _selected_symbol)
	ApiClient.http_get("opt_positions", "/options/positions")
	ApiClient.http_get("opt_level", "/level")
	ApiClient.http_get("opt_combos", "/options/combos")

var _combos: Array = []

func _on_recv(tag: String, payload: Variant) -> void:
	if tag == "opt_chain":
		_render_chain(payload as Array)
	elif tag == "opt_positions":
		_render_positions(payload as Array)
	elif tag == "opt_level":
		_level = payload as Dictionary
		_apply_level()
	elif tag == "opt_combos":
		_combos = payload as Array
	elif tag == "opt_buy":
		var d := payload as Dictionary
		var side_label: String = "卖出" if str(d.get("side", "long")) == "short" else "买入"
		status.text = "%s成功 @ ¥%.2f  剩余现金 ¥%.2f" % [
			side_label, float(d.get("premium_paid", 0)), float(d.get("cash_after", 0))
		]
		_refresh_all()
	elif tag == "opt_close":
		var d := payload as Dictionary
		status.text = "平仓 @ ¥%.2f  实现盈亏 %+.2f" % [
			float(d.get("fill_premium", 0)), float(d.get("realized_pnl", 0))
		]
		_refresh_all()

func _on_fail(tag: String, error: String) -> void:
	if tag.begins_with("opt_"):
		status.text = "操作失败：%s" % error

func _apply_level() -> void:
	var unlocked: Dictionary = _level.get("unlocked", {})
	var prog: Dictionary = _level.get("progress", {})
	var lvl := str(_level.get("level", "L1"))
	if not bool(unlocked.get("options_long", false)):
		gate_hint.text = "[%s] 期权未解锁 — 需先用期货真仓累计 ≥3 笔成交（当前不足）" % lvl
	else:
		gate_hint.text = "[%s] 期权买方已解锁。最大亏损 = 权利金，最大盈利 = 理论无限/巨大" % lvl

func _build_symbol_picker() -> void:
	for c in symbol_picker.get_children():
		c.queue_free()
	var lbl := Label.new()
	lbl.text = "标的: "
	symbol_picker.add_child(lbl)
	for s in SYMBOLS:
		var b := Button.new()
		b.text = s
		b.toggle_mode = true
		b.button_pressed = (s == _selected_symbol)
		b.pressed.connect(_on_pick_symbol.bind(s))
		symbol_picker.add_child(b)

func _on_pick_symbol(s: String) -> void:
	_selected_symbol = s
	_build_symbol_picker()
	_refresh_all()

func _render_chain(chain: Array) -> void:
	for c in chain_box.get_children():
		c.queue_free()
	# 按 strike 分组：每行一个 strike，左 call 右 put
	var strikes: Dictionary = {}
	var spot := 0.0
	for c in chain:
		var d := c as Dictionary
		spot = float(d.get("spot", 0))
		var k := float(d.get("strike", 0))
		if not strikes.has(k):
			strikes[k] = {"call": null, "put": null}
		strikes[k][str(d.get("opt_type", ""))] = d
	# 表头
	var hdr := Label.new()
	hdr.text = "  CALL                                  现货 ¥%.2f                                PUT" % spot
	hdr.modulate = Color(0.7, 0.9, 1)
	chain_box.add_child(hdr)
	var col_hdr := Label.new()
	col_hdr.text = "  d=delta · prem · 内在/时间       行权价      d=delta · prem · 内在/时间"
	col_hdr.modulate = Color(0.6, 0.6, 0.7)
	chain_box.add_child(col_hdr)
	# 按 strike 升序
	var ks := strikes.keys()
	ks.sort()
	for k in ks:
		var pair: Dictionary = strikes[k]
		var row := HBoxContainer.new()
		row.add_child(_side_cell(pair.get("call"), "call"))
		var k_lbl := Label.new()
		k_lbl.text = "  %.2f  " % k
		k_lbl.custom_minimum_size = Vector2(96, 0)
		k_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		var is_atm: bool = (abs(k - spot) / spot < 0.025) if spot > 0 else false
		if is_atm:
			k_lbl.modulate = Color(1, 0.95, 0.5)
		row.add_child(k_lbl)
		row.add_child(_side_cell(pair.get("put"), "put"))
		chain_box.add_child(row)

func _side_cell(opt: Variant, opt_type: String) -> Control:
	var box := HBoxContainer.new()
	if opt == null:
		box.custom_minimum_size = Vector2(420, 0)
		return box
	var d := opt as Dictionary
	var lbl := Label.new()
	lbl.text = "Δ%+.2f  ¥%.2f  %.1f/%.1f" % [
		float(d.get("delta", 0)), float(d.get("mid_price", 0)),
		float(d.get("intrinsic", 0)), float(d.get("time_value", 0)),
	]
	lbl.custom_minimum_size = Vector2(220, 0)
	# 实值给绿色，虚值给灰色
	if float(d.get("intrinsic", 0)) > 0:
		lbl.modulate = Color(0.5, 1, 0.6) if opt_type == "call" else Color(1, 0.5, 0.6)
	box.add_child(lbl)
	var buy_btn := Button.new()
	buy_btn.text = "买1"
	buy_btn.custom_minimum_size = Vector2(50, 0)
	buy_btn.pressed.connect(_on_buy.bind(str(d.get("id", ""))))
	box.add_child(buy_btn)
	var sell_btn := Button.new()
	sell_btn.text = "📝卖1"
	sell_btn.custom_minimum_size = Vector2(60, 0)
	sell_btn.modulate = Color(1, 0.7, 0.4)  # 橙色警示
	sell_btn.pressed.connect(_on_write.bind(str(d.get("id", ""))))
	box.add_child(sell_btn)
	return box

func _on_buy(contract_id: String) -> void:
	if not bool(_level.get("unlocked", {}).get("options_long", false)):
		status.text = "L5 未解锁，按 K 看难度门控"
		return
	ApiClient.http_post("opt_buy", "/options/buy", {"contract_id": contract_id, "qty": 1, "side": "long"})

func _on_write(contract_id: String) -> void:
	if not bool(_level.get("unlocked", {}).get("options_long", false)):
		status.text = "L5 未解锁，按 K 看难度门控"
		return
	ApiClient.http_post("opt_buy", "/options/buy", {"contract_id": contract_id, "qty": 1, "side": "short"})

func _render_positions(positions: Array) -> void:
	for c in positions_box.get_children():
		c.queue_free()
	var hdr := Label.new()
	hdr.text = "—— 我的期权持仓 ——"
	positions_box.add_child(hdr)
	# Combos area
	if not _combos.is_empty():
		for combo in _combos:
			var cd := combo as Dictionary
			var clbl := Label.new()
			var ctype := str(cd.get("combo_type", ""))
			var label: String = "📊 跨式 (long_straddle)" if ctype == "long_straddle" else "📊 跨式 (short_straddle)"
			clbl.text = "%s on %s K=%.2f  浮盈 %+.2f" % [label, str(cd.get("symbol", "")), float(cd.get("strike", 0)), float(cd.get("unrealized_pnl", 0))]
			clbl.modulate = Color(0.7, 0.9, 1)
			positions_box.add_child(clbl)
	if positions.is_empty():
		var l := Label.new()
		l.text = "（暂无持仓）"
		positions_box.add_child(l)
		return
	for p in positions:
		var d := p as Dictionary
		var row := HBoxContainer.new()
		var side := str(d.get("side", "long"))
		var side_marker: String = "📈多" if side == "long" else "📉空"
		var l := Label.new()
		l.text = "%s %-30s × %g  均 ¥%.2f → 现 ¥%.2f  浮盈 %+.2f  Δ%+.2f Θ%+.3f  剩 %.0f 天" % [
			side_marker,
			str(d.get("contract_id", "")), float(d.get("qty", 0)),
			float(d.get("avg_premium", 0)), float(d.get("current_premium", 0)),
			float(d.get("unrealized_pnl", 0)),
			float(d.get("delta", 0)), float(d.get("theta", 0)),
			float(d.get("days_to_expiry", 0)),
		]
		var seller_margin := float(d.get("seller_margin", 0))
		if side == "short" and seller_margin > 0:
			l.text += "  ⚠保证金¥%.0f" % seller_margin
			l.modulate = Color(1, 0.85, 0.5)
		l.custom_minimum_size = Vector2(740, 0)
		row.add_child(l)
		var btn := Button.new()
		btn.text = "平仓"
		btn.pressed.connect(_on_close.bind(str(d.get("contract_id", "")), float(d.get("qty", 0))))
		row.add_child(btn)
		positions_box.add_child(row)

func _on_close(cid: String, qty: float) -> void:
	ApiClient.http_post("opt_close", "/options/close", {"contract_id": cid, "qty": qty})
