# v63000 探索地图

## 已核对的客户端数据

原版 `QuestMap/map_001.assetbundle` 到 `map_050.assetbundle` 全部可读。50 张图的网格各不相同，共 819200 格。每包包含同名 TextAsset，头部按小端读取版本 1、宽 128、高 128，后接 16384 个按行排列的单字节地形码。资源按需发布到 `/~app03/AssetBundles/v63000/Android/QuestMap/map_NNN.assetbundle`。客户端 `map_id` 直接对应三位资源编号。地图文件随定义库从同一运行目录的 `resource/QuestMap` 读取。

- `MyPageQuestTop.GetQuestMapCell`（0x613810）按 `(y-1)*width+x-1` 查格子，协议坐标从 1 到 128。
- `GetQuestMapMass`（0x619234）用地形码精确匹配 `mass_type`。50 张图共出现 57 种码，分别是 7、12 至 22、50 至 60、80 至 90、110 至 120、140 至 150 和 200。
- `GetQuestMapBaseObj`（0x619294）拼接 `chip_<image_no>`。v63000 导出的 `GameObject/ui_quest.prefab` 只有 1 至 10 和 12 至 24 对应的精灵。地图本身不能提供地形码到贴图号的映射。
- `IsMovableCell`（0x619D34）允许 `move_flag=0`，其他值必须出现在 `movable_flag_array` 中。四个方向对应 `WhiteCellKind`。普通移动调用 `AddSearchPoint(ONE_STEP)`（0x6102F0），分数来自 `search_point_id=1` 的 `get_point`。

## 探索活动与操作

[巴哈姆特玩家的能力整理](https://forum.gamer.com.tw/C.php?bsn=23829&snA=221)记录了以 1 斗志增加 5 步及额外步行能力。客户端 6.3.0 的 `MyPageQuestChargeTask` 119–168 行显示基础与加成步数，第 227、396 行分别涉及充能和消耗。服务端的充能请求保存一次步数预览，随后 `use_bp_quest` 复核当前队伍，在同一事务扣 1 斗志、增加基础和加成步数、注销预览。

同版 `dump.cs` 52130–52233、74342–74675 给出对象、积分类型和地图字段。`MyPageQuestTop` 在 0x61179C 开门，在 0x611E18、0x612410 更新普通及符号移动，在 0x613E4C 判定遇敌。`MyPageQuestStart` 180–212 行选取普通或符号开战请求。`MyPageDirector` 1071、1382 行和 `MyPageResult` 3405 行分别涉及伤害、失败及胜利后的血量上报。`INetReqExplorerEventStart` 发送 `area_id`，没找到证明必经此入口的调用链，暂按 62004 的独立进入记录处理，不授予开战或领奖资格。

原版 `INetReqQuestInit` 不选图，`QuestInitParam` 给出地图编号和开放状态。`QuestUserUpdateParam` 仅回传期间与探索点奖励，未提供换图字段。`INetReqQuestUserUpdateForResult` 发送活动号、HP 比例、符号战标志与对象类型，不发送地图号。客户端 `IsEncount`（0x613E4C）以当前地形遇敌率乘 `QuestPlayer.encount_adjust_rate` 再乘 0.01，因此通常倍率为 100，填 0 会使客户端无法随机遇敌。`AutoRecover`（0x613CF0）读取 `auto_recover_rate`，乘以 0.01 后调用 `Recover`（0x613D9C）。

## 项目路线与推定规则

本轮检索原版官网、日文公告与巴哈姆特玩家攻略，未找到完整的原服活动对象表、开放顺序、掉落表和每图参数。以下[地图路线](../src/game/quest_campaign.py)、贴图、文字和数值按用户授权推定。日文术语参考 6.3.0 的 `mypage_msg.txt` 第 915、920–937 行。

- 在 (64, 64) 出发，初始 5 步。东侧依次为铜钥匙、铜门和 20 两。西侧为一次性的好友宝箱。南侧有看板 1，北侧是符号武将熱血足軽。钥匙、钱和宝箱按对象 UID 记录，开门检查邻格和所持钥匙，开启后不会重复扣除。赠受规则见[活动记录](BOARD_EVENTS.md)。
- 第 2–50 图在原包网格中选择四邻可通行的位置，按图号分区选起点，沿广度优先搜索所得的 5–9 步最短路径摆放钥匙、门、钱和符号。另两个邻格为赠礼和看板，提示坐标与通关条件。铜、银、金、黑、虹五组钥匙与门按图号轮换，敌方分别是炎、氷、嵐、聖、魔属性的五位足轻。
- 过图条件是开门、赢得符号战，两者可任意排序。`battle_clr` 落库后就能通过下一次 `quest_init` 切换原包，重复初始化不跳图。新图保留剩余步数，额外给 5 步并重置位置、HP、探索点与道具。上一图的迟到战果只确认相应战斗，不改变新图 HP。第 50 图保留通关状态和普通探索，不循环刷符号。
- 地形 50–60、80–90、110–120、140–150 依次映射到贴图号 1 至 4，200 映射到 1，其余沿用同号且默认禁止通行。首图 112 地形及其余地图四组通路给客户端遇敌率 10、表号 1。每个有效移动仅可开一场匹配战斗。普通遇敌由客户端随机触发，服务端核对地形、表号与移动资格。符号战同时核对地图、位置和对象类型。胜利移除符号对象，败退回起点并保留敌方已受伤害。双方血量与伤害上报不能替代战斗回放。
- 每图首次打赢符号战固定掉 1 件对应属性的进化素材。五图一组，按丸薬、枝、般若仮面、家紋、魂、印籠、神酒循环。使用正式素材目录和合战掉落库存逻辑，开战展示，败退不发，胜利与复报只入库一次。
- 每步 1 分，取得钥匙或钱、开门和获得好友宝箱各加 2 分，普通和符号胜利分别加 5 和 10 分。每跨过 10 分发 20 两。`mypage_msg.txt` 第 960–961 行明确探索点奖励通过邮件发放，地上的钱仍立即入账。积分、战果和奖励按服务端记录结算。
- `PuzzleSkillType` 108、112、113 对应加步、遇敌修正和自动回血。按项目技能预设使用队伍生效技能的 `em_cnat_ci`，同类用最高值，分别作为额外步数、降低的遇敌百分点和每步回血百分比。这三项的数值与叠加方式均属推定，未给没有依据的武将添加技能。尚未覆盖所有技能、好友步数、地形伤害、地图内其他传送或全部对象类型。
- `MyPageQuestTop` 的 0x610374、0x61180C–0x611814 在无当前地图格引用时以 `obj_type=-1, param1=0` 上报，服务端只在空格接受该值。0x60FCE4–0x60FD7C 调用 `Warp` 后以 `is_warp=true` 更新，0x61B888–0x61B898 显示新旧坐标的来源。参照 `mypage_msg.txt` 第 962–963 行，仅允许四邻地形都不可通行的玩家回起点。返程不扣步、不加分、不重置对象或血量，不保留原格遇敌资格。

## 外部活动定义

提供 `runtime/quest_v63000.json` 时，使用该文件替代整个项目路线。无效文件不会切回项目地图。文件为 UTF-8，可直接提供去除个人状态的 `QuestParam`，或使用外层对象，包含以下字段。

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

## 安卓冷启动限制

6.3.0 arm64 在 `MyPageQuestInit.update`（0x60EA7C）收到 `quest_init` 的地图号后执行 `OneTimeInitQuestMap`。`SystemTask.<OneTimeInitMap>d__47.MoveNext` 在 0x70BC94 开始加载，0x70BD20 只检查一次全局队列。即使仍有请求，下一帧也直接在 0x70BD9C 取对象。此时若为空，地图初始化就会抛异常。后续 `request_quest` 成功也无法补做初始化。

全新安装直进探索时，服务端返回地图 HTTP 200，模拟器记录空引用后 13 毫秒才完成资源加载。单独预下载首图后也出现过晚 20 毫秒才从磁盘加载完成。资源清单下载只写文件，不能预先创建内存中的地图对象。仅为定位原因，另用一次性测试副本在请求未完成时逐帧复查，冷启动直接入图成功。此实验不进入构建流程或服务器，正式适配仍用原有测试包和按需下载。

原有测试包可先打开普通合战首关，到助战选择页后回本阵，再进探索。全新安装、按需下载首图和已有磁盘缓存两种情况下，此顺序都实测成功。该操作无需开战或消耗士气，但不能保证每次加载都赶得上。

## 钥匙数量显示

 Android 6.3.0 模拟器在首图连续向东拾铜钥匙、开铜门时，弹窗仍显示「所持数：0」。确认后能正常开门、扣步并获得探索点。两次移动之间只有 `quest_user_update`，没有重新请求 `quest`。服务端在拾取后返回的下一份地图快照中，`quest_player.key_num_array[0]` 为 1，开门后为 0，见 [开门签名测试](../tests/test_board_events.py)。

`MyPageQuestTop` 进页时创建 `INetReqQuest` 并读取地图快照（0x6189CC、0x618A40）。拾取分支（0x6103DC–0x610470）显示道具文本，对钥匙类型 13–17 没有本地数量增量。弹窗 `QuestMapObjWork.GetItemText`（0x60C544–0x60C554）直接读取快照中铜钥匙的第 0 项，开门成功才扣减（0x6121AC–0x6121C4）。移动和更新回调分别按 `QuestUserMoveParam`、`QuestUserUpdateParam` 反序列化，前者仅有步数，后者只有期间状态及探索点奖励。此流程中服务端无法在弹窗前刷新钥匙数量，须重新加载地图快照才能显示最新库存。

导入的协议只提供地图、初始状态和看板，不从任意外层字段导入项目的里程奖励、充能和遭遇表。这些能力只随完整的项目路线启用。测试见 [外部配置](../tests/test_quest_maps.py)、[地图资源](../tests/test_quest_map_assets.py)、[实际活动](../tests/test_board_events.py)和[50 图连续签名通关](../tests/test_quest_campaign.py)。连续通关测试只在隔离环境推进服务器时间，令斗志自然恢复。移动、补步、开门、开战、结算和换图都通过签名协议完成。
