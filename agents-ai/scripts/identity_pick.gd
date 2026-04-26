extends CanvasLayer

signal chosen(identity: String)

@onready var cards_row: HBoxContainer = $CardsRow
@onready var hint: Label = $Hint

var _selected: String = ""
var _confirm_btn: Button = null

func _ready() -> void:
	ApiClient.generic_received.connect(_on_recv)
	ApiClient.generic_failed.connect(_on_fail)
	ApiClient.http_get("identity_options", "/identity/options")

func _on_recv(tag: String, payload: Variant) -> void:
	if tag == "identity_options":
		_render_cards(payload as Array)
	elif tag == "identity_choose":
		var picked: String = (payload as Dictionary).get("identity", "")
		chosen.emit(picked)

func _on_fail(tag: String, error: String) -> void:
	if tag.begins_with("identity_"):
		hint.text = "网络错误：%s" % error

func _render_cards(options: Array) -> void:
	for child in cards_row.get_children():
		child.queue_free()
	for opt in options:
		var d := opt as Dictionary
		var card := _make_card(d)
		cards_row.add_child(card)
	if _confirm_btn == null:
		_confirm_btn = Button.new()
		_confirm_btn.text = "确认（请先选一张）"
		_confirm_btn.disabled = true
		_confirm_btn.custom_minimum_size = Vector2(200, 36)
		_confirm_btn.position = Vector2(380, 470)
		add_child(_confirm_btn)
		_confirm_btn.pressed.connect(_on_confirm)

func _make_card(d: Dictionary) -> PanelContainer:
	var p := PanelContainer.new()
	p.custom_minimum_size = Vector2(220, 360)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 8)
	p.add_child(v)
	var name_lbl := Label.new()
	name_lbl.text = str(d.get("name", ""))
	name_lbl.add_theme_font_size_override("font_size", 18)
	v.add_child(name_lbl)
	var blurb := Label.new()
	blurb.text = str(d.get("blurb", ""))
	blurb.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	blurb.custom_minimum_size = Vector2(200, 90)
	v.add_child(blurb)
	var sep := HSeparator.new()
	v.add_child(sep)
	var hint_lbl := Label.new()
	hint_lbl.text = str(d.get("buff_hint", ""))
	hint_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint_lbl.modulate = Color(0.85, 0.85, 0.6, 1)
	v.add_child(hint_lbl)
	var btn := Button.new()
	btn.text = "选择"
	btn.pressed.connect(_on_pick.bind(str(d.get("id", "")), p))
	v.add_child(btn)
	return p

func _on_pick(identity_id: String, panel: PanelContainer) -> void:
	_selected = identity_id
	for child in cards_row.get_children():
		(child as PanelContainer).modulate = Color(1, 1, 1, 1)
	panel.modulate = Color(1.2, 1.2, 0.7, 1)
	_confirm_btn.text = "确认 → %s" % identity_id
	_confirm_btn.disabled = false

func _on_confirm() -> void:
	if _selected.is_empty():
		return
	_confirm_btn.disabled = true
	_confirm_btn.text = "提交中…"
	ApiClient.http_post("identity_choose", "/identity/choose", {"identity": _selected})
