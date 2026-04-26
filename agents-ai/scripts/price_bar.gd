extends CanvasLayer

@onready var row: HBoxContainer = $Row

var _last_prices: Dictionary = {}
var _timer: Timer
var _level_lbl: Label = null

func _ready() -> void:
	ApiClient.generic_received.connect(_on_recv)
	_timer = Timer.new()
	_timer.wait_time = 5.0
	_timer.autostart = true
	_timer.timeout.connect(_refresh)
	add_child(_timer)
	_refresh()

func _refresh() -> void:
	ApiClient.http_get("price_bar_assets", "/assets")
	ApiClient.http_get("price_bar_level", "/level")

func _on_recv(tag: String, payload: Variant) -> void:
	if tag == "price_bar_assets":
		_render(payload as Array)
	elif tag == "price_bar_level":
		_render_level(payload as Dictionary)

func _render_level(d: Dictionary) -> void:
	if _level_lbl == null:
		_level_lbl = Label.new()
		_level_lbl.modulate = Color(1, 0.95, 0.6)
		row.add_child(_level_lbl)
		row.move_child(_level_lbl, 0)
	var lvl := str(d.get("level", "L1"))
	var label := str(d.get("label", ""))
	_level_lbl.text = "[%s %s]  " % [lvl, label]

func _render(assets: Array) -> void:
	for c in row.get_children():
		c.queue_free()
	for a in assets:
		var d := a as Dictionary
		var symbol := str(d.get("symbol", ""))
		var price := float(d.get("price", 0))
		var prev := float(_last_prices.get(symbol, price))
		_last_prices[symbol] = price
		var arrow: String = "▲" if price > prev else ("▼" if price < prev else "·")
		var color: Color = Color(0.5, 1, 0.5) if price > prev else (Color(1, 0.5, 0.5) if price < prev else Color(0.8, 0.8, 0.8))
		var lbl := Label.new()
		lbl.text = "%s %s%.2f" % [symbol, arrow, price]
		lbl.modulate = color
		row.add_child(lbl)
