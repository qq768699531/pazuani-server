# v63000 探索地图

## 已核对的客户端数据

原版 `QuestMap/map_001.assetbundle` 到 `map_050.assetbundle` 全部可读。50 张图的网格各不相同，共 819200 格。每包包含同名 TextAsset，头部按小端读取版本 1、宽 128、高 128，后接 16384 个按行排列的单字节地形码。资源按需发布到 `/~app03/AssetBundles/v63000/Android/QuestMap/map_NNN.assetbundle`。客户端 `map_id` 直接对应三位资源编号。地图文件随定义库从同一运行目录的 `resource/QuestMap` 读取。

- `MyPageQuestTop.GetQuestMapCell`（0x613810）按 `(y-1)*width+x-1` 查格子，协议坐标从 1 到 128。
- `GetQuestMapMass`（0x619234）用地形码精确匹配 `mass_type`。50 张图共出现 57 种码，分别是 7、12 至 22、50 至 60、80 至 90、110 至 120、140 至 150 和 200。
- `GetQuestMapBaseObj`（0x619294）拼接 `chip_<image_no>`。v63000 导出的 `GameObject/ui_quest.prefab` 只有 1 至 10 和 12 至 24 对应的精灵。地图本身不能提供地形码到贴图号的映射。
- `IsMovableCell`（0x619D34）允许 `move_flag=0`，其他值必须出现在 `movable_flag_array` 中。四个方向对应 `WhiteCellKind`。普通移动调用 `AddSearchPoint(ONE_STEP)`（0x6102F0），分数来自 `search_point_id=1` 的 `get_point`。

## 正式定义

当前客户端资料只有协议结构、资源和读取逻辑，未找到原服 `QuestParam` 响应。服务端从定义库同级的 `quest_v63000.json` 读取单个已核对的活动，默认路径为 `runtime/quest_v63000.json`。文件为 UTF-8，可直接提供去除个人状态的 `QuestParam`，或使用外层对象，包含以下字段。

| 字段 | 数据要求 |
| --- | --- |
| `quest` | 已核对的 `request_quest.php` 响应正文，包含 `quest_id`、`map_id`、`start_pos_id_x/y`、`end_time`、`is_outside_period` 和下述数组。 |
| `initial_player` | 已确认的新玩家初始参数。若原响应含账号身份、进度、钥匙、受伤状态或位置与起点不同，必须单独提供此项。 |
| `boards` | 可选。以十进制 `board_id` 字符串为键、正式看板文案为值的对象。 |

`initial_player` 使用 `QuestPlayer` 字段，坐标 `pos_id_x`、`pos_id_y` 必须等于地图起点。还需 `remaining_step_num`、`search_point`、`hp_rate`、`movable_flag_array`、`damage_reduce_rate_array`、`key_num_array`、`encount_adjust_rate`、`auto_recover_rate`。减伤数组至少两项，钥匙数组至少五项。未提供独立初始值时，仅接受无身份、无积分、无钥匙、满血且在起点的 `quest_player`。正式定义应在导入前脱敏，明确核实初始步数、能力和地图对象，不能从他人存档推断。

- `quest_map_mass` 必须覆盖当前地图的每种地形码，每个 `mass_type` 只能出现一次。行字段还包括 `image_no`、`move_flag`、`damage_value`、`ene_encount_rate`、`ene_encount_table_id`。
- `quest_map_obj` 按 `QuestMapObj` 提供 `type`、`map_id`、`pos_id_x`、`pos_id_y`、`param1` 至 `param5`、`name`、`icon_id` 和无符号 64 位 `uid`。不向其他玩家复制好友宝箱、好友列表、礼物、助战步数或来源账号身份。玩家名和出战武将取当前存档。
- `quest_search_point` 按 `QuestSearchPoint` 提供 `search_point_id` 和 `get_point`，普通移动条目须恰有一项。

## 行为与限制

缺失或无效的活动定义、地图、地形映射会返回业务码 2502。达到 `end_time`（Unix 秒）或原定义已标记过期时，初始化与地图查询返回 `is_outside_period=true`，停止移动和看板请求。普通步行使用当前账号、活动和地图各自保存的位置、剩余步数和积分，移动预览不写入，坐标更新校验原位置后在事务中结算。

目前未接入正式排期切换、步数补充、门锁、地形伤害、传送、遭遇战、赠送或奖励发放。缺少相应定义时不生成入口对象、虚构奖励或代扣资源。协议定向测试见 `backend.test.test_quest_maps` 和 `backend.test.test_quest_map_assets`，使用隔离的测试数据。
