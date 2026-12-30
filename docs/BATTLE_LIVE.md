# v63000 物语战与普通合战

## 哪些流程能用

默认排期的 75 话物语沿用[项目指定规则](STORY_V63000.md)，每话单敌 1 HP，不扣士气，不发奖。已完成教程的存档从 101 开始。重放可重新战斗，推进物语仍取决于 START 回执。显式排期若只给出预览数据，就只支持预览。不会从预览猜结算。

普通合战完成教程后开放。随包提供[35 个合战、137 个区域、880 波](NORMAL_CAMPAIGN.md)，默认从区域 2001 开始。关名、士气和波数依据玩家关卡表，缺失的敌阵、数值和概率采用项目推断。支持同波多敌、限时加倍、首通奖励、士气扣除、通关钱与统帅经验、[武将和进化素材掉落](BATTLE_DROPS.md)及[助战双方入账](SUPPORT_NOTICE.md)。实际取得的武将与素材可用于[养成](GROWTH_LIVE.md)和[库存管理](STOCK_LIVE.md)。

已接入配置内的钥匙战、原地复活和[总大将捕获](SHOP_LIVE.md)。战败时由原包使用不屈の薬续战或放弃。当前范围不含原服全部关卡、活动加成和排行。旧演习场的随机敌军、固定掉率发卡和任务奖励均不再使用。

## 资料与证据边界

- [Racjin 官方玩法页](https://www.racjin.co.jp/pazani/howto/index.html)介绍滑动消除与协力讨伐，未提供战斗消耗、关卡数值或服务端排期。
- [法米通 App 2013-02-19 的 2.10 更新记录](https://app.famitsu.com/20130219_131331/)确认普通合战「凌駕する紅蓮」以武田军火属性为主。仅此无法录入该关全部波次、等级、掉落及 6.3.0 的数值。
- [APK.TW 2012 年玩家记录](https://apk.tw/thread-123515-1-1.html)区分普通合战和事件合战，记载过关捕获总大将可触发抽取机会。捕获后不会直接获得该武将。早期记录不足以认定 6.3.0 的免费次数、捕获概率或资格边界。[巴哈姆特银钥匙攻略](https://forum.gamer.com.tw/C.php?bsn=23829&snA=71)仅覆盖特定活动，不能将其消耗套用普通关。
- [玩家反馈](V63000_PLAYER_FEEDBACK.md)提及断线后重进、普通战给钱、战败没有奖励。下述单场绑定和重试规则为服务端推断方案。回包字段与具体调用以本地提供的 Android 6.3.0 协议资料为准。

## 客户端调用核对

文件位于 Pazuani-6.3.0/evidence/unity-recovery/cpp2il-recovery/types/Assembly-CSharp/method_dumps，各类对应同名的 _methods.txt。以下仅做静态核对。

| 路径 | 客户端读取与状态 |
| --- | --- |
| 018、019、020 | MyPageBattle 第 113、925、1450、2356 行及 INetReqMyPageStage、INetReqMyPageArea、INetReqMyPageBattleStart。首个请求含 cam_mode 和 adv_event_mode，物语两者为真。后两项携带 stage_id 或 area_id 和 cam_mode。回调读取 stage_array、area_array 和 area_param。原版并行复查剧情的分支见[003](STORY_V63000.md)。 |
| 023 | GameDirector 第 1719、1751 行，MyPageDirector 第 420 行，NetworkManager 第 366–391 行写 area_id、help_user_id、cam_mode。INetReqBattleSequence 回调将 BattleSequence 与 return_key 写入全局。GameCockpit 按敌军槽位读取各波的 [drop_array](BATTLE_DROPS.md#原版证据)。 |
| 022 | GamePuzzle 第 3258 行，NetworkManager 第 398–427 行。原请求在会话的字符串 user_id 后再写整数 user_id，另传 area_id、cam_mode、use_stamina。INetReqUseStamina 回调不从正文恢复战斗序列。 |
| 024 | TitleDirector 第 159、444 行及 INetReqBattleReturnCheck 第 25、55 行。回读该账号的 return_key 是否仍可用于普通战或讨伐。回合盘面另由客户端保存，返回检查不授予奖励。 |
| 025、026 | MyPageResult 第 1055、3388 行。INetReqBattleClr 把 area_id 写入字符串 btlclr_json，另传模式、任务数与倍率。INetReqMissionUpdateBattleParam 另报连锁、必杀、敌人数、六种消块计数与击破数组。两者均无可绑定的单场 return_key。教程分支单独处理。 |
| 066、006 | MyPageResultFriendRequest 读取名单中的助战身份和点数，普通战通关后通过 066 结算。MyPageNews 读取 006 通知。双方余额与通知去重见[助战规则](SUPPORT_NOTICE.md)。 |

## 普通关配置

[排期读取](../src/game/normal_battles.py)优先使用运行目录下的 UTF-8 文件 `battle_v63000.json`。文件不存在时使用[随包排期](../src/game/normal_campaign.json)。覆盖文件必须提供完整的非空数组，一行一个区域。解析失败、空数组或无效区域会拒绝整份排期。

| 字段 | 约束 |
| --- | --- |
| stage_id、stage_name、adv_part_id | 同一关卡各区域必须同名、同剧情入口。非零剧情入口须在 MySQL 的 story_schedule 中有对应的 (adv_part_id, area_id)，并匹配 stage_id、消费和波数，实际事件至少一项为正，满足前置剧情才开放。0 仅表示没有绑定正数剧情号。 |
| no_story | 可选布尔值。仅在 adv_part_id 为 0 时可设为 true，明确允许[003 并行查询](STORY_V63000.md)返回当前已解锁区域的无事件状态。 |
| area_id、area_name、requires | 区域号全表唯一，不能与默认顺序物语、棋盘战 62001–62004、强敌 63001–63004、生存 63101–63103、钥匙战 63201 或[曜日关卡](WEEKDAY_BATTLES.md)重号。requires 为前置区域号数组，只能引用前面的行，全部通关后解锁。 |
| area_consumption、money、exp | 正整数士气和非负整数基础钱、统帅经验。 |
| bg_id、bgm_id、boss_bgm_id、game_time | 正整数，按已核对的资源和时间提供。当前只检查数值，不证明资源文件存在。 |
| enemies | 非空数组，按波次排列。每项包含 chara_id、lv，武将须有可用定义和模型，默认等级在定义范围内。提供 source_no 时须同时提供正整数 turns，资料号与武将模型必须匹配。可再成对配置正整数 hp、attack，允许战斗专用等级 1–100。companions 可列最多五名同波随军，格式与主将相同，禁止嵌套。 |
| evening_bonus | 可选。同一合战需一致。money 和 daruma 分别按[普通合战时段](NORMAL_CAMPAIGN.md)加倍基础両或达摩概率。 |
| first_clear_item | 可选。通关该区首次发一件[拠点扩充或召集令状](STAGE_REWARDS.md)，只接受道具主键 2 或 3。 |
| drops | 可选数组。每波每个敌军位置至多一项，每场最多十项。wave 从 1 起，slot 为 0 表示主将，1 至 5 按 companions 顺序对应实际随军。chance 为 0–100 的整数。char_id 和 material_id 只填一项，详见[掉落配置](BATTLE_DROPS.md#当前配置和推断)。 |

## 重试和结算推断

每个玩家可分别挂起一场普通战和一场物语战。预览不登记发现。首次取序列检查前置条件、队伍和士气，写入返回键、敌人及盘面快照。普通战记录助战身份、候选点数、掉落、队伍收益倍率、费用和基础收益。[登用达人](BATTLE_DROPS.md)按增量叠加，其余同类收益取最高倍率，再按整数截断。原服精确系数与随机盘面分布尚未核实。相同区域重试复用原序列，不能借重试更换助战。

TitleDirector 第 425–448 行从一个 BattleSaveData 读取返回键。GameGameOver 与 GamePause 未找到普通战专用放弃请求。服务端保留一场已扣费普通战和至多一份未扣费的候选序列。仅获取另一区域序列时仍可恢复已扣场次。换区不会重抽尚未扣费的掉落。确认扣除新区域士气后才替换旧战，此时旧战失效，不退已花士气。重复扣费请求以该玩家锁串行，在同区域再次开战前可避免重复扣减。

普通战用原版 -1 或确切消费值确认，扣费前复查掉落定义及容量，事务内只扣一次。已扣费且区域匹配才接受普通战通关，同一事务发放掉落、钱和经验，记录通关次数和助战资格并注销返回键。容量不足等错误会回滚结算，保留已扣费的场次。066 另行核对借用双方并入账，006 另行读取通知。失败不凭上报计数给奖。已结算的最近一场可接收一次 026，允许完全一致的重试。普通战和物语战均不因该回执单独发奖。没有单场标识，无法可靠识别跨场延迟回包或独立验证客户端战斗胜负，不应将这个流程当作防作弊证明。

## 服务端验证

Android 6.3.0 的 NetworkManager 第 462–473 行用 help 指定借入队长，GameDirector 第 665–716 行从 equip_array 读取出战属性。023 用 help_user_id 指定同一名助战。两名好友互借时，[双账号签名测试](../tests/test_support_live.py)验证 009 的第六槽、同时取 023、扣士气后的 024、通关后原键失效，以及双方 066 和 006 的入账。

临时 MySQL 的 InnoDB 死锁记录显示，互借时有一方等待好友关系，另一方等待在 battle_nodes 的空范围插入新战斗。即使双方都选不借助战，取序列和扣士气也分别可能在阵容行或空范围上互相等待。分别排除这两种情况后，两个单人请求同时结算也复现了丢失响应。项目单进程内将普通战处理器的 023、022 和 025 与[活动战写入](BOARD_EVENTS.md)在取数据库连接前排队，每次事务结束即释放。借用时先按账号顺序锁定双方存档，与好友操作及 066 一致。预览、读档和实际战斗不占用此队列。另以两个单人请求并行核对不同返回键、扣费成功及各自首次通关。

Android 6.3.0 的 `MyPageResult.ApplyLevelUp2GlobalData` 在 ARM64 RVA 0x5E9F78–0x5E9FA8 分别调用 `FindLvBaseStatus(L)` 和 `FindLvBaseStatus(L+1)`。缺任一项就提前返回。0x5E9FB4–0x5EA008 逐级更新统帅等级、经验区间、各项上限和当前士气、斗志。因此结算 `lv_param` 要包含结算前等级至结算后等级之间的每一级。签名回归用隔离排期的 400 经验验证 1–4 级，并与回到主页后的等级、余额和上限对照。经验曲线仍取项目配置。

[正式分派测试](../tests/test_battle_live.py)覆盖排期错误、剧情关联、重复扣费、重复结算和任务冲突。[默认排期测试](../tests/test_normal_campaign.py)使用新库逐区解锁，[掉落测试](../tests/test_battle_drops.py)检查换区、容量、并发和养成，[助战测试](../tests/test_support_live.py)核对双方入账与通知。[75 话顺序测试](../tests/test_story_stages.py)逐话执行选关、预览、剧情查询与回执、取序列、确认士气、结算和任务上报，复查余额和另一存档的进度。仅验证服务端，未操作游戏客户端。

## 普通战战果丢包

Android 6.3.0 的 INetReqBattleClr_methods.txt 第 25–67 行只在 btlclr_json 中写入 area_id，另写 b_survival、b_sugoroku、sugoroku_id、puzzle_mission_clear_num 和 medal_boost_rate。DirectorBase 在 0x6FB0C8 经 NetworkManager.retryNetRequest 重发原请求。普通战与物语战共用同一套核对逻辑，仅在战斗已结算且尚未换场时，按玩法、区域和完整请求重读已保存的真实战果。新序列或新扣费使旧回执失效。战果请求没有 return_key，同一区域新战已经扣费后，无法凭完全相同的参数区分前后两次上报。

[普通战掉落测试](../tests/test_battle_drops.py)验证两个同步重发收到相同的武将序号，库存只增加一次，原返回键关闭，重新开战须重新确认士气。报告、友情点和通关掉落不在重读时重复执行。非原包自带的金额或掉落列表不参与重试授权。
