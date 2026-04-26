extends Node2D

@export var npc_id: String = "mentor_01"
@export var display_name: String = "林导师"
@export var role: String = ""
@export var sprite_path: String = ""

var _bubble: Node2D = null
var _mood_emoji_label: Label = null
var _mood_str: String = ""

func set_mood_emoji(s: String) -> void:
	# Called by main.gd after fetching /npcs
	_mood_str = s
	if _mood_emoji_label == null:
		_mood_emoji_label = Label.new()
		_mood_emoji_label.position = Vector2(14, -32)
		_mood_emoji_label.add_theme_font_size_override("font_size", 20)
		add_child(_mood_emoji_label)
	_mood_emoji_label.text = s

func _ready() -> void:
	# 头顶名字 + 职位
	var name_lbl := get_node_or_null("LabelBox/NameLabel")
	if name_lbl:
		name_lbl.text = display_name
	var role_lbl := get_node_or_null("LabelBox/RoleLabel")
	if role_lbl:
		role_lbl.text = role
	# 兼容旧结构
	var legacy_name := get_node_or_null("NameLabel")
	if legacy_name and not name_lbl:
		legacy_name.text = display_name + ("\n" + role if role != "" else "")

	if sprite_path == "":
		return
	var res_path := "res://" + sprite_path
	var tex: Texture2D = null
	if ResourceLoader.exists(res_path):
		tex = load(res_path) as Texture2D
	if tex == null:
		var abs_path := ProjectSettings.globalize_path(res_path)
		if FileAccess.file_exists(abs_path):
			var img := Image.new()
			if img.load(abs_path) == OK:
				tex = ImageTexture.create_from_image(img)
	if tex == null:
		print("[npc.gd] sprite NOT loaded for %s: %s" % [npc_id, sprite_path])
		return
	var spr := Sprite2D.new()
	spr.texture = tex
	var target_h: float = 56.0
	var s: float = target_h / max(1.0, float(tex.get_height()))
	spr.scale = Vector2(s, s)
	var old := get_node_or_null("Sprite")
	if old:
		old.queue_free()
	add_child(spr)
	spr.name = "Sprite"
	print("[npc.gd] sprite loaded for %s" % npc_id)

func say(text: String, duration: float = 5.0, mood_axis: String = "") -> void:
	"""Comic-style speech bubble with tail + mood-based color tint."""
	_clear_bubble()
	var bubble_color := _bubble_color_for(mood_axis)
	var border_color := bubble_color.darkened(0.35)

	var bubble_node := Node2D.new()
	add_child(bubble_node)

	# 用 Label 计算真实文字尺寸（固定宽 200，高度自动）
	var inner_w: float = 200.0
	var lbl := Label.new()
	lbl.text = text
	lbl.custom_minimum_size = Vector2(inner_w, 0)
	lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	lbl.add_theme_color_override("font_color", Color(0.1, 0.1, 0.1))
	lbl.add_theme_font_size_override("font_size", 12)
	# 提前 add_child 触发布局，再读 minimum_size
	bubble_node.add_child(lbl)
	# 强制立即布局
	lbl.size = Vector2(inner_w, 0)
	var inner_h: float = max(20.0, lbl.get_minimum_size().y)

	var pad: float = 10.0
	var w: float = inner_w + pad * 2
	var h: float = inner_h + pad * 2
	var origin := Vector2(-w * 0.5, -h - 50.0)

	# 把 Label 移到正确位置
	lbl.position = origin + Vector2(pad, pad)
	lbl.size = Vector2(inner_w, inner_h)

	# 圆角矩形 + 尾巴
	var body := Polygon2D.new()
	var pts := PackedVector2Array()
	var r := 8.0
	var cx := origin.x
	var cy := origin.y
	pts.append(Vector2(cx + r, cy))
	pts.append(Vector2(cx + w - r, cy))
	pts.append(Vector2(cx + w, cy + r))
	pts.append(Vector2(cx + w, cy + h - r))
	pts.append(Vector2(cx + w - r, cy + h))
	pts.append(Vector2(cx + w * 0.5 + 8, cy + h))
	pts.append(Vector2(cx + w * 0.5, cy + h + 14))
	pts.append(Vector2(cx + w * 0.5 - 8, cy + h))
	pts.append(Vector2(cx + r, cy + h))
	pts.append(Vector2(cx, cy + h - r))
	pts.append(Vector2(cx, cy + r))
	body.polygon = pts
	body.color = bubble_color
	bubble_node.add_child(body)
	# 让 Label 显示在 body 上层
	bubble_node.move_child(lbl, bubble_node.get_child_count() - 1)

	# 描边
	var outline := Line2D.new()
	var outline_pts := PackedVector2Array(pts)
	outline_pts.append(pts[0])
	outline.points = outline_pts
	outline.width = 2.0
	outline.default_color = border_color
	outline.joint_mode = Line2D.LINE_JOINT_ROUND
	bubble_node.add_child(outline)

	_bubble = bubble_node
	var t := get_tree().create_timer(duration)
	t.timeout.connect(func() -> void:
		if _bubble == bubble_node:
			_clear_bubble()
	)

func _bubble_color_for(mood_axis: String) -> Color:
	# 优先用传入的，否则回退到 NPC 当前 mood
	var key := mood_axis if mood_axis != "" else _mood_str_to_axis()
	match key:
		"angry":   return Color(1.0, 0.75, 0.75, 0.95)   # 浅红
		"anxious": return Color(0.85, 0.85, 0.95, 0.95)  # 灰蓝
		"happy":   return Color(1.0, 0.95, 0.6, 0.95)    # 暖黄
		_:         return Color(1.0, 1.0, 1.0, 0.95)     # 白（中性）

func _mood_str_to_axis() -> String:
	# emoji → axis name
	if _mood_str == "😡": return "angry"
	if _mood_str == "😨": return "anxious"
	if _mood_str == "😊": return "happy"
	return ""

func _clear_bubble() -> void:
	if _bubble != null and is_instance_valid(_bubble):
		_bubble.queue_free()
	_bubble = null

func get_id() -> String:
	return npc_id

func get_display_name() -> String:
	return display_name
