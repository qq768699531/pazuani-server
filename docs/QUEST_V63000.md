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

### 战斗后重新进入时的生命比例

6.3.0 arm64 的 MyPageResult 在 0x5EFCBC–0x5EFCD8 将单精度比例传给 INetReqQuestUserUpdateForResult。其 req 第 30–33 行写入 `set_hp_rate`。MyPageQuestStart 第 148–150 行重新读取 `quest_player.hp_rate`。GameDirector 在 0x78CE38–0x78CE3C 先用该比例乘每名武将的生命值，再向零取整。若将 1/32 存成 0.0312，3200 点生命会从 100 点变为 99 点。

服务端按账号、活动及地图用浮点快照保存胜利回报的比例。地形伤害和治疗沿用万分比单位计算，中间不取整，普通移动仍不采纳客户端自报的生命值。战败回到起点并恢复满血。[守卫回归](../tests/test_quest_guard.py)覆盖重进、移动、重复战果、不同账号和下一场败退。旧存档的整数生命计数不迁移。

## 项目路线与推定规则

本轮检索原版官网、日文公告与巴哈姆特玩家攻略，未找到完整的原服活动对象表、开放顺序、掉落表和每图参数。以下[地图路线](../src/game/quest_campaign.py)、贴图、文字和数值按用户授权推定。日文术语参考 6.3.0 的 `mypage_msg.txt` 第 915、920–937 行。

- 新档首图从 (36,101) 出发，初始 5 步。向北拾铜钥匙，再向北击败守卫，向西开铜门，再向西领取 20 两。起点东为好友宝箱，西为看板。物品按对象 UID 记账。赠受规则见[活动记录](BOARD_EVENTS.md)。
- 50 图各自使用原地形中的单入口支路。沿路依次经过钥匙、守卫、门、钱，另两个邻格摆放赠礼和看板。[路线与库存刷新](QUEST_KEYS.md)列出地形核验及门窗显示依据。铜、银、金、黑、虹五色按图号轮换。
- 必须击败守卫、开门并拿钱才可在下一次 `quest_init` 换图。开门前断线不能跳过守卫，拿钱前退出可以回来继续。新图保留剩余步数，另给 5 步并重置位置、HP、积分和地图道具。旧图迟到的战果不会改变新图 HP。第 50 图保留完成状态。
- 普通路面采用四组原版贴图。障碍 14、21、22 直接按编号展示分别接近纯白、全黑与纯青，改用林地、泥岩山、沙丘山（3、23、24），不改变阻挡规则。参考原版 UI_quest.png 和模拟器。每个有效移动仅可开一场匹配战斗。普通遇敌由客户端随机触发，服务端核对地形、表号与移动资格。符号战同时核对地图、位置和对象类型。胜利移除符号对象，败退回起点并保留敌方已受伤害。双方血量与伤害上报不能替代战斗回放。
- 每图首次打赢符号战固定掉 1 件对应属性的进化素材。五图一组，按丸薬、枝、般若仮面、家紋、魂、印籠、神酒循环。每张图只有一波守卫。前 15 图通过首胜弹窗发素材，战果栏另显示一名可编队的[探索武将](QUEST_ABILITIES.md)。第 16–50 图仍在战果栏显示素材。败退不发，胜利与复报只入库一次。
- 每步 1 分，取得钥匙或钱、开门和获得好友宝箱各加 2 分，普通和符号胜利分别加 5 和 10 分。每跨过 10 分发 20 两。`mypage_msg.txt` 第 960–961 行明确探索点奖励通过邮件发放，地上的钱仍立即入账。积分、战果和奖励按服务端记录结算。
- [探索队伍技能](QUEST_ABILITIES.md)说明 108–113、118 的通行、伤害、回血、遇敌、充能和开锁计算及证据范围。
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

## 地面物品与伤害格

原包 MyPageQuestTop 在 0x6103CC–0x6103DC 为地面物品计入探索点类别 5。0x610448–0x61046C 和 0x612120–0x612148 按对象类型读取地图定义中的 param1。19 为两，20 为あに玉，23 为药草恢复的最大生命百分比。0x613DE8–0x613DF8 把生命比例封顶为 1。服务端按地图对象 UID 一次性结算，忽略请求自报金额及血量。新增的 20 和 23 仅用于已配置这些对象的地图，未调整内置路线的发放。见[地面物品签名测试](../tests/test_quest_maps.py)。

毒沼或岩浆经过减伤后仍产生负值，0x611034–0x611078 才触发伤害过程。MyPageQuestDokunumaTask 结束后 0x610224–0x610240 会追加探索点类别 6，完全免疫时跳过。内置积分表中该项为 1 分。见[毒沼与岩浆测试](../tests/test_quest_abilities.py)。

## 好友同格

Android 6.3.0 在移动后由 IsFriendExist（0x613B50、0x613C14）筛选同坐标、尚未访问的好友。CHECK_FRIEND 在 0x60FEF0–0x60FF34 直接索引 `friend_step_param`。0x610788 和 0x6116CC 分别读取奖励编号和数量，INetReqQuestUserUpdate 第 115–130 行将两组整数以 JSON 字符串写入 `friendStepItemIdList` 和 `friendStepItemNumList`。0x611A34 处理金钱，0x611A48–0x611A54 加 GREETING（10）积分，0x611A60–0x611A88 循环使用奖励表。

[双六玩家记录](https://note.com/4ramak1/n/nafc99a29647f)只能证实双六有同格奖励。探索暂按项目规则，每个可见好友给 20 两（编号 1）和 2 分，可叠加钥匙。服务端按本次下发的好友坐标核对落点、数量与编号，确认后移除该格记录，再次请求地图会重新取好友位置。空列表不发奖励。外部地图没有配置同格奖励时不显示好友棋子，仍可收礼。见[签名回归](../tests/test_quest_greetings.py)。

## 安卓冷启动限制

首进、重复进入及好友助战的回包对照见[加载契约](QUEST_CONTRACT.md)。

6.3.0 arm64 在 `MyPageQuestInit.update`（0x60EA7C）收到 `quest_init` 的地图号后执行 `OneTimeInitQuestMap`。`SystemTask.<OneTimeInitMap>d__47.MoveNext` 在 0x70BC94 开始加载，0x70BD20 只检查一次全局队列。即使仍有请求，下一帧也直接在 0x70BD9C 取对象。此时若为空，地图初始化就会抛异常。后续 `request_quest` 成功也无法补做初始化。

全新安装直进探索时，服务端返回地图 HTTP 200，模拟器记录空引用后 13 毫秒才完成资源加载。单独预下载首图后也出现过晚 20 毫秒才从磁盘加载完成。资源清单下载只写文件，不能预先创建内存中的地图对象。仅为定位原因，另用一次性测试副本在请求未完成时逐帧复查，冷启动直接入图成功。此实验不进入构建流程或服务器，正式适配仍用原有测试包和按需下载。

**首次进入新地图**　点击「クエスト」，到「助っ人選択」关闭说明并等列表可操作。先再点一次右下「クエスト」，等列表重现后再选助战。无需返回本阵，也不扣步数或士气。启动公告和「お知らせ」中的按钮名取自原版，操作提醒为本项目编写。实测一次冷启动，两次初始化之间仅下载一次地图，随后进入首图时仍有 5 步。

- 6.3.0 的 MyPageQuestHelper.isEnableSelfMenu（0x60E8D0）允许重选当前菜单。0x60CC58–0x60CC74 启用探索按钮，0x5A5B54 选择菜单 23，0x60D768 重设子菜单 0，因而能再发 `quest_init`。SystemIO.RequestLoad 按资源编号查内存中的资源，同场景同图可复用 TextAsset。切场可能释放内存索引，新图也有独立的资源编号。
- 每次 OneTimeInitQuestMap 在 0x70600C 重置计数。0x70BF70 只有建格结束才设置初始化标记。MyPageQuestTop.isLoad 在 0x61891C–0x618954 等待此标记。迟到的下载不能再设置它。QuestInitParam 只有地图号与开放状态，助战回复只有候选列表。请求延迟、重发 `quest` 或只写入磁盘均无法要求客户端重跑建格。返回 2502 会误报活动结束，其他网络错误只会重试当前步骤。服务端没有找到可靠的自动重入指令。
- [签名流程测试](../tests/test_quest_helper.py)按两次初始化和助战列表、一次地图查询的顺序核对余额与位置。测试不模拟 Unity 帧时序。

隔离实验另测了预下载全部 50 图和改变传输封装。前者仍在读取首图后约 14 毫秒才完成加载，后者不被该版本读取。均不用于发布。服务端不伪造活动过期或强制退回标题。冷启动时若直接选助战，仍可能遇到黑屏。

## 钥匙数量显示

在内置路线，守卫战结束后原包自动重取 `quest`，门窗此时读取新钥匙数量。模拟器确认首图拾钥匙后显示「所持数：1」。外部定义若把钥匙和门相邻放置，原包仍可能显示旧数，详见[核对记录](QUEST_KEYS.md)。

取消开门时，原包在 0x611C54–0x611E18 的 MoveReturn 路径用 `is_return=true` 恢复预览步数，再把**未落地的门格**作为旧坐标、实际位置作为目标坐标，发送不加分的 `quest_user_update`。仅在原格仍有相邻门、当前位置一致、对象和积分列表匹配时确认返程，不创建新步数、钥匙、遭遇或奖励。重复确认和错误坐标见[断线和取消回归](../tests/test_quest_guard.py)。

导入的协议只提供地图、初始状态和看板，不从任意外层字段导入项目的里程奖励、充能和遭遇表。这些能力只随完整的项目路线启用。测试见 [外部配置](../tests/test_quest_maps.py)、[地图资源](../tests/test_quest_map_assets.py)、[实际活动](../tests/test_board_events.py)和[50 图连续签名通关](../tests/test_quest_campaign.py)。连续通关测试只在隔离环境推进服务器时间，令斗志自然恢复。移动、补步、开门、开战、结算和换图都通过签名协议完成。
