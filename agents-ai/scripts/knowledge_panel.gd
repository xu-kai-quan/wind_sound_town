extends CanvasLayer

@onready var left_list: VBoxContainer = $LeftList
@onready var card_title: Label = $RightScroll/RightContent/CardTitle
@onready var card_body: Label = $RightScroll/RightContent/CardBody

func _ready() -> void:
	visible = false
	ApiClient.generic_received.connect(_on_recv)

func toggle() -> void:
	visible = not visible
	if visible:
		ApiClient.http_get("knowledge_list", "/knowledge")

func _input(event: InputEvent) -> void:
	if visible and event.is_action_pressed("ui_cancel"):
		toggle()
		get_viewport().set_input_as_handled()

func _on_recv(tag: String, payload: Variant) -> void:
	if tag == "knowledge_list":
		_render_list(payload as Array)
	elif tag.begins_with("knowledge_card_"):
		var d := payload as Dictionary
		card_title.text = "📘 %s" % str(d.get("title", ""))
		card_body.text = str(d.get("body", ""))

func _render_list(cards: Array) -> void:
	for c in left_list.get_children():
		c.queue_free()
	if cards.is_empty():
		var lbl := Label.new()
		lbl.text = "（还没有任何知识卡。\n试试按 T 下个单？）"
		lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		left_list.add_child(lbl)
		return
	for c in cards:
		var d := c as Dictionary
		var b := Button.new()
		b.text = str(d.get("title", ""))
		b.alignment = HORIZONTAL_ALIGNMENT_LEFT
		b.pressed.connect(_on_pick.bind(int(d.get("id", 0))))
		left_list.add_child(b)

func _on_pick(card_id: int) -> void:
	card_title.text = "加载中..."
	card_body.text = ""
	ApiClient.http_get("knowledge_card_%d" % card_id, "/knowledge/%d" % card_id)
