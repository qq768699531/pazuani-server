# v63000 探索地图

## 已核对的客户端数据

原版 `QuestMap/map_001.assetbundle` 到 `map_050.assetbundle` 全部可读。50 张图的网格各不相同，共 819200 格。每包包含同名 TextAsset，头部按小端读取版本 1、宽 128、高 128，后接 16384 个按行排列的单字节地形码。资源按需发布到 `/~app03/AssetBundles/v63000/Android/QuestMap/map_NNN.assetbundle`。客户端 `map_id` 直接对应三位资源编号。地图文件随定义库从同一运行目录的 `resource/QuestMap` 读取。

- `MyPageQuestTop.GetQuestMapCell`（0x613810）按 `(y-1)*width+x-1` 查格子，协议坐标从 1 到 128。
- `GetQuestMapMass`（0x619234）用地形码精确匹配 `mass_type`。50 张图共出现 57 种码，分别是 7、12 至 22、50 至 60、80 至 90、110 至 120、140 至 150 和 200。
- `GetQuestMapBaseObj`（0x619294）拼接 `chip_<image_no>`。v63000 导出的 `GameObject/ui_quest.prefab` 只有 1 至 10 和 12 至 24 对应的精灵。地图本身不能提供地形码到贴图号的映射。
- `IsMovableCell`（0x619D34）允许 `move_flag=0`，其他值必须出现在 `movable_flag_array` 中。四个方向对应 `WhiteCellKind`。普通移动调用 `AddSearchPoint(ONE_STEP)`（0x6102F0），分数来自 `search_point_id=1` 的 `get_point`。

## 探索活动与操作

### 双端移动、赠礼和补步复验

Android 6.3.0，PazuA 用个人试玩版地图等待修复的隔离地址包，PazuB 用原等待逻辑的桥接包。两端登录同一临时 MySQL 8 实例，各自使用独立存档。以下图片与服务端记录在 `artifacts/duo19/`，原始请求不随服务发布。

- 首图的告示牌 (35,101) 先请求 `quest_board`，移动上报 `obj_type=41,param1=1`。从这里、宝箱 (37,101) 和钥匙 (36,100) 走回 (36,101)，原包均将起点标记 40 当作空格，在 `quest_user_move` 后以 `obj_type=-1,param1=0` 上报 `quest_user_update`。修复前返回 2502 并阻断后续操作。现在只把这对值用于空格和起点，其他对象仍按各自类型检查。见 B98claimed、A98returnkey 和[回归](../tests/test_board_events.py)。
- A 在宝箱先赠 B 再给自己入箱，最后确认移动。B 重新入图后以 `uid_list="[1]"` 取件，余额 50001000 → 50001020。随后踩到入图时显示 A 的钥匙格，原包同时上报 `search_point_id_list="[1,10,5]"`、`friendStepItemIdList="[1]"` 和 `friendStepItemNumList="[20]"`，余额变为 50001040，探索点 2 → 7，宝箱收件数仍为零。见 B98inbox、B98claimed、B98hello。
- A 走完最后一步在 (36,102) 普通遇敌，确认战果后重取地图，剩余 0 步。点「残り歩数」请求 `quest_charge`，显示基础 5、额外 0。确认才发 `use_bp_quest`，沿用 `helper_id`、`help_chara_id`、`help_chara_awake`，不带 `quest_id`。随后刷新 `mypage`，剩余 5 步，斗志减少 1。见 A98threshold、A98stepquote、A98stepbuy 与 server98d.log。

### 地图状态与规则

起点也可能发生普通遇敌。MyPageQuestTop 在 0x6110EC 清除检查标记，CheckObj 之后的空格分支在 0x612354 置位，0x6118EC 调用 IsEncount。0x613E60 读取地形遇敌率，0x610064 取对应遭遇表。A98toGuard 从 (36,102) 返回 (36,101) 后移动已成功，紧接着 `quest_event_start(ene_encount_table_id=1)` 却收到 2502。现在以双方已核对的空格上报处理标记 40，按地形与队伍原有条件登记遭遇。无效表号、不能移动或不能遇敌的格子不会取得战斗资格。

PazuB 在 server99d 的隔离定义中仅将首图起点地形的遇敌率从 10 调到 100 以稳定触发，游戏服务和正式配置不含这个调整。B99sign → B99backfight → B99backwin → B99backsettled 实测从告示牌走回起点，正常消耗两步、通关普通遇敌后得 50 両、10 经验和 5 探索点。原包分别发送 `battle_clr`、`quest_user_update_for_result`（普通战 obj_type 为 0）、`support_bonus`，再取 `quest_init` 和 `quest`。余额 50001050，剩余 3 步，探索点 7。

[巴哈姆特玩家的能力整理](https://forum.gamer.com.tw/C.php?bsn=23829&snA=221)记录了以 1 斗志增加 5 步及额外步行能力。客户端 6.3.0 的 `MyPageQuestChargeTask` 119–168 行显示基础与加成步数，第 227、396 行分别涉及充能和消耗。服务端的充能请求保存一次步数预览，随后 `use_bp_quest` 复核当前队伍，在同一事务扣 1 斗志、增加基础和加成步数、注销预览。

同版 `dump.cs` 52130–52233、74342–74675 给出对象、积分类型和地图字段。`MyPageQuestTop` 在 0x61179C 开门，在 0x611E18、0x612410 更新普通及符号移动，在 0x613E4C 判定遇敌。`MyPageQuestStart` 180–212 行选取普通或符号开战请求。`MyPageDirector` 1071、1382 行和 `MyPageResult` 3405 行分别涉及伤害、失败及胜利后的血量上报。`INetReqExplorerEventStart` 发送 `area_id`，没找到证明必经此入口的调用链，暂按 62004 的独立进入记录处理，不授予开战或领奖资格。

原版 `INetReqQuestInit` 不选图，`QuestInitParam` 给出地图编号和开放状态。`QuestUserUpdateParam` 仅回传期间与探索点奖励，未提供换图字段。`INetReqQuestUserUpdateForResult` 发送活动号、HP 比例、符号战标志与对象类型，不发送地图号。客户端 `IsEncount`（0x613E4C）以当前地形遇敌率乘 `QuestPlayer.encount_adjust_rate` 再乘 0.01，因此通常倍率为 100，填 0 会使客户端无法随机遇敌。`AutoRecover`（0x613CF0）读取 `auto_recover_rate`，乘以 0.01 后调用 `Recover`（0x613D9C）。

### 战斗后重新进入时的生命比例

6.3.0 arm64 的 MyPageResult 在 0x5EFCBC–0x5EFCD8 将单精度比例传给 INetReqQuestUserUpdateForResult。其 req 第 30–33 行写入 `set_hp_rate`。MyPageQuestStart 第 148–150 行重新读取 `quest_player.hp_rate`。GameDirector 在 0x78CE38–0x78CE3C 先用该比例乘每名武将的生命值，再向零取整。若将 1/32 存成 0.0312，3200 点生命会从 100 点变为 99 点。

服务端按账号、活动及地图用浮点快照保存胜利回报的比例。地形伤害和治疗沿用万分比单位计算，中间不取整，普通移动仍不采纳客户端自报的生命值。[守卫回归](../tests/test_quest_guard.py)覆盖重进、移动、重复战果、不同账号和下一场败退。旧存档的整数生命计数不迁移。

### 退出战斗与重登续战

原包暂停菜单的「諦める」说明战利品会丢弃。MyPageDirector 分别在 0x5C9574 构造守卫伤害报告、0x5C9AC4–0x5C9AF0 检查探索和战果标志、0x5C9CB8 构造普通战败报告。[玩家攻略](https://forum.gamer.com.tw/C.php?bsn=23829&snA=221)和[问卷](V63000_PLAYER_FEEDBACK.md)不足以还原撤退后的坐标和生命值。下表按原包请求区分，位置、生命和保留伤害的规则由用户指定。两种败退均不退步数、不发战利品。

| 原包 6.3.0 实测 | 服务端处理 |
| --- | --- |
| A99normalfresh 主动退出普通遇敌，A101qdefeat 在测试存档以 2.5% 生命进入普通遇敌后耗尽生命。两者均发 `quest_user_update_for_lose(quest_id)` | 普通遇敌回起点满血，重发不重复处理。守卫战不得用这个请求回满血。 |
| A98qquitlast 守卫主动退出和 A99afterloss 守卫耗尽生命，都只上报 `quest_user_update_symbol_encount`，随后 `quest_init`、`quest` | 伤害按开战时的生命扣一次，保留落脚格和入战前生命。在同一张图重新初始化时，仅清除已报伤害、未胜利的守卫场次和入场资格。单独报伤害、读地图、未上报或查询断线返回键都不结束战斗。 |
| A101qreturn 强停后恢复原棋盘，没有重新取地图。胜利上报 `battle_clr`、`mission_update_battle_param`、`quest_user_update_for_result`、`support_bonus` | 结算 50 両、10 经验、5 探索点。累计 10 探索点触发 20 両里程碑邮件，重新进图剩 2 步。 |

GameDirector 从 GameSaveData 读回 `_userFriendId`，未恢复 MyPageQuestHelper 和 MyPageQuestStart 设置的 `m_questFriendCharaId`、`m_questFriendCharaAwakeLv`。INetReqQuest.req 分别写出这三项。A99normalfresh 原包在续战后的下一战传入正数好友号和两个 0，旧服务误报 2502。现在仅当本账号在本次探索已验证选择同一个助战，且好友资格、当前队长编号与觉醒等级均未改变时，接受这对 0。重新选择无助战会清除记录。移动更新的账号字段是 `help_user_id`，其余接口用 `helper_id`。见[助战测试](../tests/test_quest_helper.py)。

PazuA 与 PazuB 在 server101d 互为好友。A101qretreat 确认守卫退出后位于 (36,99)，剩 1 步。A101qretstep 用原包传回的 0/0 成功南移并再次遇敌，A101qretlose 退出普通战后回 (36,101)，满血、0 步。A101qempty、A101qadded 仍带 0/0 查询和使用斗志，实际扣 1 斗志、获得 5 步。为稳定触发初始地形的普通战，此次仅在隔离地图将该地形遇敌率调到 100。

守卫再战复用[强敌的血条读法](CHALLENGE_BATTLES.md)。`BattleSlot.getHp` 在 0x78D574 决定上限，0x78D7C8 另读 `em_hpnow`。仅更新后者，避免将受伤后的数值显示为满血。A102qinjured 用原包和预置守卫剩 90、玩家剩 75% 的隔离存档，实际显示守卫 90/100、本人队伍 222/296。A102qdamaged 受击后为 212/296，A102qresume 重启续战仍为 212/296。A102qretreat 主动撤退后落脚格 (36,99) 剩 3 步，生命比例 0.75。A102qretry 离开再进入守卫格，显示队伍 222/296、守卫 90/100。本例为观察守卫再战，隔离库将初始地形的普通遇敌率设为 0。正式服的初始血量和遇敌率未改。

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

### 当前验收范围

按用户后续要求，探索继续使用原版建图逻辑核对服务端。禁止将下方历史等待修复用于当前验收或随服务发布。[原包实测](QUEST_PRELOAD_TRACE.md#2026-12-30-原版建图逻辑复验)仍出现首次进图黑屏。

### 历史个人试玩版的单项修复

2026-12-30 用户明确批准修正首次建图的资源等待。原 APK 和上一版个人包均保留。新版只改 6.3.0 arm64 的 OneTimeInitMap.MoveNext。状态 2 恢复时由 0x70BBCC 跳至已有的状态 1 入口 0x70BCC8，重新装载 SystemIO 并调用 RequestExist。请求仍在队列时按原协程让出一帧，完成后走原建图逻辑。没有重复提交地图、跳过错误分支、改变战斗或调整服务器步数。其他客户端更改仍受项目原有限制。

同版本隔离包在 PazuA 全新安装。首次点击クエスト，单次 quest_init、map_001 GET、battle_friend_list，直接选无助战并确认后发 quest，首图显示 5 步。北行拾铜钥匙，首图守卫 21 实收伤害上报 372，胜利后正常结算。西行开门、拾取 20 両，回本阵再单击クエスト，新图请求 map_002 并显示 6 步。再拾银钥匙、击败守卫 25。两张图首次进入均未重新点入口。依据为 `artifacts/duo19` 下 A86first、A86guard1、A86door、A86nextmap、A86ice、A86icewin 及 server86d.log。没有据此宣称逐张实测了 50 张图。

个人包 `Pazuani-6.3.0-personal-map.apk` 的 SHA-256 为 `35a224097f9ed72be38a9a4f849830e7c446708f39f1ff46e7de50da8bfc42b9`。构建工具见 [quest_client_wait.py](../tools/quest_client_wait.py)，独立签名后调用 verify 比对所有非签名文件。正式版沿用旧版签名证书，adb install -r 覆盖成功，firstInstallTime 保持不变。无端口转发时已验证新包从公网冷启至标题、下载教学资源和返回标题，见 A86publicold、A86publicnew、A86prodsize、A86proddone。请勿卸载安装绑定的旧版。

### 原包与旧试玩版诊断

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
