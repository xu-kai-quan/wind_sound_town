extends Node2D
# 程序化生成办公小镇场景

const TILEMAP_PATH := "assets/interiors/tilemap_packed.png"
const TILE_SIZE := 16
const SCALE := 2

var TILE := {
	"floor_wood":     Vector2i(8, 17),
	"floor_concrete": Vector2i(7, 19),
	"floor_grass":    Vector2i(2, 26),
	"wall_brick":     Vector2i(0, 3),
	"wall_glass":     Vector2i(8, 4),
	"desk":           Vector2i(13, 8),
	"chair":          Vector2i(11, 8),
	"sofa":           Vector2i(15, 12),
	"computer":       Vector2i(13, 12),
	"plant_pot":      Vector2i(13, 11),
	"tree_small":     Vector2i(28, 7),
	"tree_big":       Vector2i(30, 7),
	"bush":           Vector2i(28, 8),
	"lamppost":       Vector2i(7, 11),
	"bench":          Vector2i(15, 9),
}

var _atlas: Texture2D = null

func _ready() -> void:
	print("[scene_builder] _ready called")
	_load_atlas()
	if _atlas == null:
		push_warning("scene_builder: atlas NOT loaded")
		print("[scene_builder] ATLAS NULL — abort tile drawing")
		return
	print("[scene_builder] atlas loaded, building...")
	_build_scene()
	print("[scene_builder] done, %d children" % get_child_count())

func _load_atlas() -> void:
	# 优先走 Image.load（原图无压缩），ResourceLoader 在 Godot import 后会压缩 PNG 导致 region 对不齐
	var res_path := "res://" + TILEMAP_PATH
	var abs_path := ProjectSettings.globalize_path(res_path)
	print("[scene_builder] abs_path = %s" % abs_path)
	print("[scene_builder] file_exists = %s" % FileAccess.file_exists(abs_path))
	if FileAccess.file_exists(abs_path):
		var img := Image.new()
		var err := img.load(abs_path)
		print("[scene_builder] Image.load err code = %d (0=OK)" % err)
		if err == OK:
			_atlas = ImageTexture.create_from_image(img)
			print("[scene_builder] atlas via Image.load OK, size=%dx%d" % [img.get_width(), img.get_height()])
			return
	# 兜底：ResourceLoader
	if ResourceLoader.exists(res_path):
		_atlas = load(res_path) as Texture2D
		if _atlas != null:
			print("[scene_builder] atlas via ResourceLoader OK (fallback)")
			return
	print("[scene_builder] both load methods failed")

func _make_tile(tile_name: String, x: float, y: float = -1.0) -> Sprite2D:
	# 用 AtlasTexture 切片（比 Sprite2D.region_enabled 更稳定）
	var spr := Sprite2D.new()
	var c: Vector2i = TILE[tile_name]
	var atlas_tex := AtlasTexture.new()
	atlas_tex.atlas = _atlas
	atlas_tex.region = Rect2(c.x * TILE_SIZE, c.y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
	atlas_tex.filter_clip = true
	spr.texture = atlas_tex
	spr.scale = Vector2(SCALE, SCALE)
	spr.position = Vector2(x, y) + Vector2(TILE_SIZE * SCALE * 0.5, TILE_SIZE * SCALE * 0.5)
	add_child(spr)
	return spr

func _fill_rect(tile_name: String, x: int, y: int, w: int, h: int) -> void:
	var step := TILE_SIZE * SCALE
	for ty in range(h):
		for tx in range(w):
			_make_tile(tile_name, x + tx * step, y + ty * step)

func _build_scene() -> void:
	var step := TILE_SIZE * SCALE  # 32

	# 草地铺底（30 col × 17 row）
	_fill_rect("floor_grass", 0, 0, 30, 17)
	# 中央水泥广场
	_fill_rect("floor_concrete", 4 * step, 4 * step, 22, 9)
	# 红砖外墙
	_fill_rect("wall_brick", 0, 0, 30, 1)
	_fill_rect("wall_brick", 0, 16 * step, 30, 1)
	_fill_rect("wall_brick", 0, 1 * step, 1, 15)
	_fill_rect("wall_brick", 29 * step, 1 * step, 1, 15)
	# 北侧办公楼玻璃
	for i in range(5, 15):
		_make_tile("wall_glass", i * step, 1 * step)
	# 室内办公
	_fill_rect("floor_wood", 5 * step, 2 * step, 10, 2)
	_make_tile("desk",     7 * step, 2 * step)
	_make_tile("chair",    7 * step, 3 * step)
	_make_tile("computer", 9 * step, 2 * step)
	_make_tile("desk",    11 * step, 2 * step)
	_make_tile("chair",   11 * step, 3 * step)
	# 沙发休息区
	_fill_rect("floor_wood", 2 * step, 12 * step, 4, 3)
	_make_tile("sofa", 3 * step, 13 * step)
	_make_tile("plant_pot", 2 * step, 12 * step)
	# 装饰
	_make_tile("tree_big",   2 * step, 4 * step)
	_make_tile("tree_small", 27 * step, 4 * step)
	_make_tile("tree_small", 27 * step, 13 * step)
	_make_tile("tree_big",   2 * step, 9 * step)
	_make_tile("bush", 16 * step, 14 * step)
	_make_tile("bush", 17 * step, 14 * step)
	_make_tile("bush", 18 * step, 14 * step)
	_make_tile("bench", 20 * step, 13 * step)
	_make_tile("bench", 22 * step, 13 * step)
	_make_tile("lamppost", 5 * step, 5 * step)
	_make_tile("lamppost", 24 * step, 5 * step)
	_make_tile("lamppost", 5 * step, 12 * step)
	_make_tile("lamppost", 24 * step, 12 * step)
	# 中央会议桌
	_make_tile("desk", 14 * step, 8 * step)
	_make_tile("desk", 15 * step, 8 * step)
	_make_tile("chair", 14 * step, 7 * step)
	_make_tile("chair", 15 * step, 7 * step)
	_make_tile("chair", 14 * step, 9 * step)
	_make_tile("chair", 15 * step, 9 * step)
