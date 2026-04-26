extends CharacterBody2D

@export var speed: float = 140.0
const SPRITE_PATH := "assets/characters/player.png"

func _ready() -> void:
	_try_swap_sprite()

func _try_swap_sprite() -> void:
	var res_path := "res://" + SPRITE_PATH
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
		return
	var spr := Sprite2D.new()
	spr.texture = tex
	var s: float = 56.0 / max(1.0, float(tex.get_height()))
	spr.scale = Vector2(s, s)
	var old := get_node_or_null("Sprite")
	if old:
		old.queue_free()
	add_child(spr)
	spr.name = "Sprite"

func _physics_process(_delta: float) -> void:
	var dir := Input.get_vector("move_left", "move_right", "move_up", "move_down")
	velocity = dir * speed
	move_and_slide()
