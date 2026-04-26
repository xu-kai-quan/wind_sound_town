# Kenney 美术资源包集成指南

## 1. 下载（手动）

访问 [kenney.nl](https://kenney.nl) 搜索并下载（CC0 公共领域，免登录）：

| 包名 | 下载页 | 解压到 |
|---|---|---|
| Toon Characters 1 | https://kenney.nl/assets/toon-characters-1 | `assets/characters/` |
| Roguelike Indoors | https://kenney.nl/assets/roguelike-indoors | `assets/interiors/` |
| UI Pack RPG Expansion | https://kenney.nl/assets/ui-pack-rpg-expansion | `assets/ui/` |

每个包大小 ~3-10 MB，解压后约 50-200 个 PNG。

## 2. 使用方式（玩家无需自己写代码）

下载完成后，启动 Godot：
1. 打开 `Project > Reimport`
2. 编辑 `npc.tscn`：把 ColorRect 删掉，加 Sprite2D，texture 设为 `assets/characters/Sprites/Skin01_idle.png`
3. 在 `state_manager.py` 的每个 NPCState 上加 `sprite_path: str` 字段映射（已预留）

## 3. NPC 头像建议映射

| NPC | 角色文件 |
|---|---|
| 陈守拙（老所长） | `Skin01_idle.png` 灰发男 |
| 周维特（买方研究员） | `Skin04_idle.png` 戴眼镜 |
| 韩稳（风控） | `Skin08_idle.png` 黑西装 |
| 老K（量化） | `Skin12_idle.png` 卷发 |
| 阿炳（chartist） | `Skin13_idle.png` 帽衫 |
| Vita（DeFi） | `Skin15_idle.png` 紫发 |
| 林筱（数据科学家） | `Skin18_idle.png` 马尾女 |
| 沈宏（宏观） | `Skin23_idle.png` 学者风 |
| 苏明远（哲学家） | `Skin25_idle.png` 黑袍 |
| 陈心怡（咨询师） | `Skin27_idle.png` 长发暖色 |
| 阿May（咖啡师） | `Skin31_idle.png` 围裙 |
| 小周（实习生） | `Skin34_idle.png` 学生装 |

## 4. 场景：办公室

用 Roguelike Indoors 的 tilemap.png（16×16 像素 tile）：
- 地砖：木地板 tiles 1-4
- 墙：tiles 30-50
- 家具：tiles 100-200（桌子/椅子/电脑/书架/沙发）

在 `main.tscn` 加 TileMap 节点 + 设置 TileSet 资源。

## 5. UI：对话框

UI Pack 提供 NinePatch 边框：
- 替换 `dialogue_ui.tscn` 的 PanelContainer → NinePatchRect 用 `panel_brown.png`
- 按钮：`button_blue.png` 系列
