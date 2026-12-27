# v63000 探索地图

## 已核对的客户端数据

原版 `QuestMap/map_001.assetbundle` 到 `map_050.assetbundle` 全部可读。50 张图的网格各不相同，共 819200 格。每包包含同名 TextAsset，头部按小端读取版本 1、宽 128、高 128，后接 16384 个按行排列的单字节地形码。资源按需发布到 `/~app03/AssetBundles/v63000/Android/QuestMap/map_NNN.assetbundle`。客户端 `map_id` 直接对应三位资源编号。地图文件随定义库从同一运行目录的 `resource/QuestMap` 读取。

- `MyPageQuestTop.GetQuestMapCell`（0x613810）按 `(y-1)*width+x-1` 查格子，协议坐标从 1 到 128。
- `GetQuestMapMass`（0x619234）用地形码精确匹配 `mass_type`。50 张图共出现 57 种码，分别是 7、12 至 22、50 至 60、80 至 90、110 至 120、140 至 150 和 200。
- `GetQuestMapBaseObj`（0x619294）拼接 `chip_<image_no>`。v63000 导出的 `GameObject/ui_quest.prefab` 只有 1 至 10 和 12 至 24 对应的精灵。地图本身不能提供地形码到贴图号的映射。
- `IsMovableCell`（0x619D34）允许 `move_flag=0`，其他值必须出现在 `movable_flag_array` 中。四个方向对应 `WhiteCellKind`。普通移动调用 `AddSearchPoint(ONE_STEP)`（0x6102F0），分数来自 `search_point_id=1` 的 `get_point`。

## 探索活动与操作

[巴哈姆特玩家的能力整理](https://forum.gamer.com.tw/C.php?bsn=23829&snA=221)记录了以 1 斗志增加 5 步及额外步行能力。客户端 6.3.0 的 `MyPageQuestChargeTask` 119–168 行显示基础与加成步数，第 227、396 行分别涉及充能和消耗。服务端的充能请求保存一次步数预览，随后 `use_bp_quest` 在同一事务扣 1 斗志、增加 5 步、注销预览。暂不加算技能和好友步数。

同版 `dump.cs` 52130–52233、74342–74675 给出对象、积分类型和地图字段。`MyPageQuestTop` 在 0x61179C 开门，在 0x611E18、0x612410 更新普通及符号移动，在 0x613E4C 判定遇敌。`MyPageQuestStart` 180–212 行选取普通或符号开战请求。`MyPageDirector` 1071、1382 行和 `MyPageResult` 3405 行分别涉及伤害、失败及胜利后的血量上报。`INetReqExplorerEventStart` 发送 `area_id`，没找到证明必经此入口的调用链，暂按 62004 的独立进入记录处理，不授予开战或领奖资格。

未找到原服活动对象表和地图配套参数。本轮按用户授权在[第 1 张地图](../src/game/quest_campaign.py)配置一条探索路线，以下布局、贴图、文字和奖励均为项目推定。日文术语参考 6.3.0 的 `mypage_msg.txt` 第 859、915、932 行。

- 在 (64, 64) 出发，初始 5 步。东侧依次为铜钥匙、铜门和 20 两。西侧为一次性的好友宝箱。南侧有看板 1，北侧是符号武将熱血足軽。钥匙、钱和宝箱按对象 UID 记录，开门检查邻格和所持钥匙，开启后不会重复扣除。赠受规则见[活动记录](BOARD_EVENTS.md)。
- 地形 50–60、80–90、110–120、140–150 依次映射到贴图号 1 至 4，200 映射到 1，其余沿用同号。112 号地形给客户端遇敌率 10、表号 1。每个有效移动仅可开一场匹配战斗。普通遇敌仍依赖客户端触发，服务端只核对地形、表号与移动资格。符号战同时核对地图、位置和对象类型。胜利移除符号对象，败退回起点并保留敌方已受伤害。双方血量与伤害上报不能替代战斗回放。
- 每步 1 分，取得钥匙或钱、开门和获得好友宝箱各加 2 分，普通和符号胜利分别加 5 和 10 分。每跨过 10 分发 20 两。积分、战果和余额按服务端记录结算。胜利后单独上报剩余血量不会再次发钱。未覆盖传送、地形伤害、全能力、全部对象及其余地图的活动配置。

## 外部活动定义

提供 `runtime/quest_v63000.json` 时，使用该文件替代项目第 1 张地图配置。无效文件不会切回项目地图。文件为 UTF-8，可直接提供去除个人状态的 `QuestParam`，或使用外层对象，包含以下字段。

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

导入的协议只提供地图、初始状态和看板，不从任意外层字段导入项目的里程奖励、充能和遭遇表。这些能力只随完整的项目路线启用。测试见 [外部配置](../tests/test_quest_maps.py)、[地图资源](../tests/test_quest_map_assets.py)和[实际活动](../tests/test_board_events.py)。
