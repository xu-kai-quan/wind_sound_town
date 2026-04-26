extends CanvasLayer

@onready var panel: NinePatchRect = $Panel
@onready var name_label: Label = $Panel/VBox/NameLabel
@onready var reply_label: Label = $Panel/VBox/ReplyLabel
@onready var input_line: LineEdit = $Panel/VBox/InputLine
@onready var status_label: Label = $Panel/VBox/StatusLabel

var current_npc_id: String = ""
var waiting: bool = false

func _ready() -> void:
	panel.visible = false
	# 启动时立刻释放任何残留焦点 — 防 LineEdit 抢键盘
	input_line.focus_mode = Control.FOCUS_NONE
	input_line.text_submitted.connect(_on_submit)
	ApiClient.dialogue_received.connect(_on_reply)
	ApiClient.dialogue_failed.connect(_on_failed)
	ApiClient.eavesdrop_received.connect(_on_eavesdrop)
	ApiClient.eavesdrop_failed.connect(_on_eavesdrop_failed)

func open(npc_id: String, npc_name: String) -> void:
	current_npc_id = npc_id
	name_label.text = npc_name
	reply_label.text = "（按 Enter 发送你的话，Esc 关闭）"
	status_label.text = ""
	input_line.text = ""
	panel.visible = true
	# 打开对话时才允许 LineEdit 接收焦点
	input_line.focus_mode = Control.FOCUS_ALL
	input_line.grab_focus()

func close() -> void:
	panel.visible = false
	# 关闭对话时彻底释放焦点 + 禁用 focus，防止它继续吃 WASD
	input_line.release_focus()
	input_line.focus_mode = Control.FOCUS_NONE
	current_npc_id = ""

func _input(event: InputEvent) -> void:
	if panel.visible and event.is_action_pressed("ui_cancel"):
		close()
		get_viewport().set_input_as_handled()

func _on_submit(text: String) -> void:
	if waiting or text.strip_edges().is_empty():
		return
	waiting = true
	status_label.text = "……发送中"
	input_line.text = ""
	ApiClient.send_dialogue(current_npc_id, text)

func _on_reply(npc_id: String, payload: Dictionary) -> void:
	if npc_id != current_npc_id:
		return
	waiting = false
	reply_label.text = str(payload.get("reply", ""))
	status_label.text = "好感度 %d (%s, %+d)" % [
		int(payload.get("affinity", 0)),
		str(payload.get("relation_level", "stranger")),
		int(payload.get("delta", 0)),
	]

func _on_failed(npc_id: String, error: String) -> void:
	if npc_id != current_npc_id:
		return
	waiting = false
	status_label.text = "请求失败：%s" % error

func show_eavesdrop(npc_id: String, npc_name: String) -> void:
	current_npc_id = npc_id
	name_label.text = "%s（偷听中…）" % npc_name
	reply_label.text = "……正在窃听"
	status_label.text = "（Esc 关闭，E 转为对话）"
	input_line.text = ""
	panel.visible = true

func _on_eavesdrop(npc_id: String, payload: Dictionary) -> void:
	if npc_id != current_npc_id:
		return
	var claim: Variant = payload.get("variant_claim")
	if claim == null:
		reply_label.text = "（这人脑子里似乎没什么消息）"
		status_label.text = ""
		return
	reply_label.text = "📢 %s" % str(claim)
	status_label.text = "相信度 %.2f" % float(payload.get("score", 0.0))

func _on_eavesdrop_failed(npc_id: String, error: String) -> void:
	if npc_id != current_npc_id:
		return
	status_label.text = "偷听失败：%s" % error
