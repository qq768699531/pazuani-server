# 服务架构与兼容边界

## MySQL 与事务范围（第二轮复审）

- 正式入口使用 MySQLDatabase，不再将玩家和定义文件路径传给运行模块。离线导入保留原定义来源。SQL 按语句名选择 MySQL 实现，登录先锁设备再分配账号。道具扣除成功后在同一事务读取类型。常规测试不连接线上库。
- 原版 6.3.0 dump.cs 第 67005、72769 和 68883–68914 行，结合 [005](GIFTS.md) 与 [004](LOGIN_BONUS.md) 的调用和回调依据，礼包与登录分别构造列表和单次奖励。只共享实际入账、友情点上限及溢出邮件。资格、邮件编号、计数、重试和事务仍归原入口。项目在发布前允许清理存档，不迁移旧素材。保存前校验库存素材字段，冲突时提示编号与字段，不在编辑活动时自动清档。
- 009 已开放，见[编队、好友与助战](FORMATION_LIVE.md)。INetReqBattleCompo 与 BattleCompoResponse（dump.cs 第 65997、72052 行）的助战、发现、首领标记和编队等级保持原处理。隔离测试中的本队、助战、统帅等级与饭屋加成复用同一事务，仅修改出战副本，延续已有相遇记录。
- INetReqAdvPartData（dump.cs 第 67632 行）的剧情编号和区域参数、解锁与回放规则不变。后台一次加载关卡、角色和编辑版本。保存仍按原版本条件更新，提交后重新读取。

## 服务端入口与后台编辑约束

- 原版 6.3.0 的 dump.cs 第 66704–66739、71022 行区分 INetCheckSaveData 和 INetCreateSaveData。检查读取 SavedataCheckResponse.result 判断存档是否存在，创建携带选择与邀请码。v63000 的 routes.json 单列两条请求。签名路径按处理组唯一登记，开放表独立控制。未知路径维持 HTTP 404，已登记未开放维持签名错误 400。已放行却无处理逻辑属于服务端配置故障，返回 HTTP 503，不查询存档。
- 服务启动时读取持久配置，游戏、资源与后台共用同一监听地址和来源范围。后台邮件详情和编辑按相同顺序计算版本，uid 不参与版本。玩家分区写入仅核对目标及必要依赖，保留事务和冲突检查。这些是项目内部约束。
- 原版 dump.cs 第 66205–66244、71431–71454 行的 INetReqBossGachaParam 与 INetReqBillBossGacha 区分面板与召唤，面板读取价格、库存和展示角色，召唤读取 get_chara、first_flag 和 boss_get。四条首领线路共用库存启用检查，不依赖其他抽取的测试开关。免费请求仍按原请求键校验目标，需建单的入口按[本服免费订单与收据](SHOP_LIVE.md)兑现。重放先于新抽取，不更改卡池、费用或历史记录。

### 002 武将升级经验表

签名请求 `request_lvup_param.php` 需已有可读取的存档。v63000 ARM64 的 INetReqCharaLvupParam.req（0x6A2520）调用公共会话参数构造器，无额外业务参数。callback（0x6A25D0）成功后将 CharacterLvupResponse 写到 0x30。查询只读，不消耗素材、不改变等级，强化、觉醒、加护合成及进化走[武将养成](GROWTH_LIVE.md)的独立入口。

CharacterLvupResponse.getExp（0x6D6CD0）按 rarity_id 查 rarity，再按 em_uptableid 查 lvupNew。等级低于 2 或未匹配时返回 0。LvupNew.getExp（0x6D6BAC）读 exp_array[等级−2] 后加 1，下标超出时取末项。getExpRate（0x6D6FE8）用本级与下级累计门槛计算进度，差值非正时返回 1。服务端沿用共享表 0，从 2 级写到最高 em_maxlv 的下一档，各项为累计门槛减 1。多出的一档供计算进度，不提高武将等级上限。

用户指定沿用项目武将成长公式和素材配置，按定义库 star_level 生成 ★N，star_id 仅用作 rarity_id。上述配置不代表原服数值。目录缺失、星级冲突或累计门槛超出客户端有符号整数范围时返回 HTTP 503。

> **当前开放范围**　Android 6.3.0 的 [187 条签名 POST 中开放 185 条](V63000_ROUTES.md)。各路径仍校验模式、配置和存档。新档可以从[教程](FIRST_PLAY.md)进入[普通合战和物语](BATTLE_LIVE.md)。[曜日限定合战](WEEKDAY_BATTLES.md)、[讨伐与挑战](CHALLENGE_BATTLES.md)、[探索与双六](BOARD_EVENTS.md)、[任务](SECONDARY_LIVE.md)和[商店](SHOP_LIVE.md)各自校验活动状态、资源和结算资格。排期、掉率和部分成长数值包含项目推断。

启动与安全配置见[服务操作说明](SERVER.md)。新闻、资源及客户端接口由同一 HTTP 服务提供；数据库保存游戏状态。接口与数据结构以服务代码为准，不将本文作为最终协议契约。

## 武将资料

[武将资料文件](../src/game/character_sources.json)统一保存原版图鉴、媒体报道、立绘参照、技能依据与帖子链接。按区段维护资料，编号、武将、模型和图片各自独立。来源未确认的关联仍按待核实处理。

领域类 [CharacterSources](../src/game/domain/character_sources.py) 汇总来源证据并核对立绘参照。文件读取与重复键校验由 [加载模块](../src/game/character_sources.py) 负责。觉醒门槛由独立玩法配置维护，玩家发现记录和定义库编辑仍由原事务处理。

## 后端规则与事务

`src/game/domain` 处理数值校验与计算、抽取序号分配、资源恢复和钱包余额，不读取时钟、HTTP 或数据库。`src/game/numeric_rules.py` 负责读取定义库并保留原计算入口。`src/game/recovery.py` 在写锁内取时并保存结算结果；`src/game/wallet.py` 复用调用方事务，不自行提交。

- [普通合战](NORMAL_CAMPAIGN.md)从随包数据或运行目录的完整排期创建候选序列。按账号和区域保存[掉落判定](BATTLE_DROPS.md)，扣士气后固定已付费场次。结算事务同时更新武将、素材、钱、统帅经验、通关次数和助战领取资格。
- [066](SUPPORT_NOTICE.md)按账号顺序锁定双方存档，消费本场资格并分别入账。006 只消费被借用者的通知。普通[友情抽取](FRIEND_DRAW_LIVE.md)使用同一余额，在抽取事务中核对名单、次数、点数和库存容量。
- [养成](GROWTH_LIVE.md)和[仓库](STOCK_LIVE.md)按武将 ID 与实例序号检查保护状态和编队。进化交易还要替换全部引用该实例的队伍并复查 Cost。新库的[进化素材定义](../src/database/evolution_materials.py)由合战掉落、进化和库存共同使用。

管理端修改经验时，`database/admin_player.py` 在同一写事务内检查版本并提供读写接口，`src/game/admin_progress.py` 协调经验变更、按旧上限结算和保留未编辑资源的计时。其他管理区段仍通过现有数据库模块处理。

## 自建规则与数据安全

- 服务支持 HTTP 直连，默认端口为 80。trusted_proxies 为空时使用 TCP 对端地址，非空时只接受指定代理转发。两种入口共用原有 v63000 路由与访问范围。来源校验不验证 Mobage、账号或会话，管理入口由 Directus 负责鉴权。协议共享签名不认证玩家身份，`user_id` 可被冒用。固定测试会话、空 OAuth 占位、设备状态响应，以及教程、抽取、餐厅、邮件、剧情赠礼等测试规则都不是原服务规则。未完成的认证、战斗和养成等不能据此视为可用或 APK 可玩。
- 原客户端没有已确认的抽取幂等标识；未携带自建 `local_request_id` 时重复请求会再次授予角色。餐厅喂食请求也没有幂等标识，重复请求会再次扣款或消耗物品。[新教程](FIRST_PLAY.md)不经过讨伐 BP 或首领结算。
- 按项目规则，图鉴仅展示存档中当前持有或曾经获得的公开武将。角色属性可暂定 100，但不是原版数据。角色等级有上限，统帅没有游戏等级上限。
- 角色设置按用户及角色类型保存，自动卖出、自动觉醒和高清默认关闭；现有客户端更新请求只保存前两项，高清尚无对应写入接口。[饭屋](RESTAURANT_HOME.md)按第一队队长实例核验，详情登记进店并结算满腹奖励，喂食限在店期间并与详情共享每日奖励，首次退出消费进店资格。
- signed 请求的 `user_id` 直接作为存档和玩家数据的键，`device_id` 不关联本地账号；同一 `user_id` 不因设备变化而切换存档，不同客户端使用同一 ID 会共享存档。独立的测试包通过 MobageSDK 桥接生成测试身份并回调，原 signed 请求仍直接使用传入的 ID。旧数据不迁移。真实显示名的 Mobage 同步提供方尚未实现。
- 账号显示名独立于游戏存档，按 signed `user_id` 保存在用户库 `account_display_names`。`request_update_mobaname.php` 没有名称字段，本地以定义库中的自建初始显示名 `Player` 初始化缺失账号名，已有账号名不覆盖；无存档时只持久化账号名并返回原版空正文，不创建存档，随后创建的新存档优先使用该账号名。已有存档进入首页时，在同一业务写事务内校验已有设置和编队，仅对 NULL 名称复用条件更新并重新读取持久值，提交成功后才返回首页；名称更新请求复用同一补名逻辑，已有名称不覆盖，后续首页不再更新名称行；缺失或无效设置、真实编队错误和存储错误不会被补造或吞掉。此初始化按首页使用触发，不是旧库批量迁移；Mobage 名称同步仍未实现。
- v63000 的 `INetReqCharaBoostData.req`（0x6C27B0）调用 `CreateJsonText4SessionID_UserID(true)` 与签名 `BaseRequest`。回调反序列化并保存 `CharaBoostResponse`（0x6C28CC）。`MyPageDirector.GetCharaBoostDataNum`（0x5CB540）读取 `boost_list.Count`，无活动返回空数组。`GameDirector.isCharaBoost`（0x7A2C60）按玩法和武将 ID 匹配，普通、讨伐、生存、强敌标记分别见 0x7A2E48、0x7A2E9C、0x7A2EDC、0x7A2F1C。客户端将 `atk_rate` 转成单精度（0x7A2F74），按 `StockChara.char_id` 乘入攻击（0x7A52A4），服务端不重复乘算。觉醒、双六、探索及奖牌效果未核实，保持关闭。
- 用户指定全服加成，不检查持有、演习进度或周次。按服务器 Unix 秒筛选，含开始、不含结束，同一武将的不同活动不可重叠。后台整组校验后在事务中核对版本并替换配置，不修改玩家实例。初始无活动。
- v63000 的 `MyPageDirector.m_netEquipData` 使用 `INetReqEquipData.req`（0x6C1910），通过 `CreateJsonText4SessionID_UserID(true)` 和 `BaseRequest` 发送签名请求。回调（0x6C19C4）在正文引用非空时反序列化 `EquipDataResponse`，将 `equipData` 存入 `GlobalWork.m_equipData`（0x6C1A6C）。`equip_tbl_id` 标识选中队伍，`tbl_list` 中每个 `EquipCharaTable` 包含 `tbl_id` 和 `charaList`。
- `request_equip_data.php` 按存档读取所有队伍，以武将 ID 和实例序号关联玩家库存，按槽位位置返回五项，空槽用 `char_id=-1`。查询不初始化库存或写入编队。库存功能或角色目录未配置时返回 503，缺少存档、库存初始化记录、选中编队或引用的实例时返回 409。编队编辑按[032 保存规则](FORMATION_LIVE.md)校验。
- 角色库存仍保存参数快照。库存和编队读取会校验实例的身份和必需技能对象。缺少必需对象、身份冲突、空值或类型错误时均拒绝，不从旧存档补齐。内置技能为暂定规则，不能视为原版技能，也不能据缺字段推断存档来源或客户端故障原因。

## 原版客户端证据与未知

以下保留迁移说明中对离线客户端声明和静态逻辑的观察；仓库未随附可定位到具体文件或偏移的原始证据，不能将本地测试响应视为原服务证据：

- 版本检查路径为 `GET /~app03/v63000/request_app_version.php`，正文声明整数 `app_version`。传输使用 UTF-8、RC4、Base64 和 HMAC-SHA1；携带数据的请求使用 `data` 表单字段，签名开启时还携带 `signature`，解密响应按签名、响应头、响应正文分行。完整认证和服务行为仍未知。
- 对原版客户端调用链的分析显示，Mobage SDK 的 `PlatformListener.onLoginComplete(userId)` 经 UnityProxy 和 Unity 委托原样传入 `NetworkManager.onLoginComplete`；其 `user_id` 不等同于设备 ID 或自建账号 ID。20261219 测试包固定返回 `"1"`。新构建的测试包从测试服获取绑定的 ID，见 [SDK 接入说明](SERVER.md#mobagesdk)。SDK 与原服务如何创建、持久化该 ID 仍未知。
- 创建存档的 `character_id` 是教程选择编号，不是角色 ID；红、黄、绿按钮分别为 0、2、1。v63000 的 `INetCreateSaveData.req`（0x6A51E8）把选择和 `inviteCode` 传给 `NetworkManager.RequestSavedataCreate`（0x6CFD7C），回调（0x6A5254）检查响应头，不读取业务正文。按用户确认的定义库配置，创档事务初始化所选武将、编队、钱包、体力、BP 和首页设置，成功返回 `{}`。同一选择和武将重试不重复发放，选择冲突拒绝，不发邀请码奖励。
- v63000 的 `MyPageDirector` 持有 `INetReqMyFriendData`。其 `req`（0x6BCDFC）调用 `CreateJsonText4SessionID_UserID(true)`，通过 `BaseRequest` 发送签名请求。回调（0x6BCEB0）在正文引用非空时反序列化 `MyFriendDataResponse` 并写入 `GlobalWork.m_myFriendData`（0x6BCF60）。`friendList` 的元素 `MyFriendDataWk` 包含整数 `id` 和七项 `rem_*`。
- 按用户确认的规则，`request_my_friend_data.php` 的 `userName` 取本人存档显示名，列表只含已确认的双向关系、好友公开号和该好友的七项设置，未设置默认关闭。好友关系确认时在同一事务登记双方公开号。查询不分配编号、不写设置，无好友返回空列表，缺失存档名、好友存档或公开号返回 409。好友申请、审批和删除见[054–061](FORMATION_LIVE.md)。
- v63000 的 `FirstPlayDirector` 持有 `INetNewTutorial`，其 `req`（0x6A52C0）写入布尔值 `cam_mode=false`（0x6A5340–0x6A5348）。回调（0x6A53AC）反序列化并保存 `NewTutorialResponse`，读取字段为 `battleSeq`、`areaParam`、`chara_id` 和 `friendChara`。服务端为首战或重播保存个人返回键，不推进进度、扣费或发奖。
- [教程首战](FIRST_PLAY.md)使用区域和背景 ID 1、四波单敌及 6×5 引导盘面。助战沿用初选武将。候选排除初选后按 ID 升序排列，以初选武将 ID 加从零开始的波次对候选数取模选敌。波次、敌人数值和引导盘面含项目推断。无候选返回 503，无有效存档返回 409。
- 无消除任务的战斗返回 `puzzle_mission: null`。v63000 的 LitJson 对列表类型保留空引用（0x7269B4）。非空引用会让 `CPuzzleMission.writeInit` 固定读取 30 项（0x6F7C30、0x6F7CB0），`GameDirector.update_puzzle_mission` 在必杀结算时也按当前任务索引读取（0x791D2C、0x791DA0）。空数组会导致越界。首领战和活动战重试仅调整响应中的无效任务列表，保留原战斗和扣费状态。
- `request_battle_compo.php` 按当前编队槽位返回五个武将实例或空槽，统帅等级由存档经验计算。v63000 的 GameDirector 在 0x78C594 检查列表长度并在 0x78C5E8 判断空槽，教程在 0x78EC70 分支自行添加支援。普通战和首领战按 `help` 选取好友或内置助战当前队长作为第六槽，使用其实际统帅等级。未选择助战时不追加槽位，助战等级取 0 是项目约定。缺失队伍或无效助战会拒绝请求。
- [教程重播](FIRST_PLAY.md)按插入下标组队，`firstTeamList` 提供五个位置，`stockCharaList` 提供本次演示队长和四个 `char_id=-1` 空槽。原包自行添加第六格助战。模拟器以弁丸存档改选五右衛門打完四波后返回本阵，存档初选和库存不变。
- 客户端声明了主页和战斗等路径，以及 `pp`、`bgno` 等字段，但不足以确定完整请求、认证和响应行为。`request_update_mobaname.php` 只携带会话、用户和设备标识，没有名称；原服务如何取得昵称未知。
- 客户端请求 `GET /~app03/AssetBundles/v63000/Android/Message/MessageTimeStamp.txt?datetime=...` 。服务端优先从 `runtime\resource\Message\MessageTimeStamp.txt` 原字节发布该精确静态路径，已配置资源目录且加载时缺少文件则返回五行 `0`。v63000 的 `MessageManager.SetTimeStampList`（0x541370）按 LF 拆分，`RequestDownLoad`跳过 SYSTEM，读取索引 1 至 4，缺项使用 0。未配置资源目录或登记后文件被删除仍返回 404。
- 物品列表未找到物品时客户端返回数量零；邮件数量声明为整数 `notOpenNum`；BP 响应声明整数 `m_bp_rec_all`，其原版语义未确认。剧情播放的 `event_type` 是播放类型（0 至 3），不是剧情事件编号。
- v63000 的 `FirstPlayDirector` 将 INIT_SAVEDATA 和等待步骤（23、24）列在创档与教程战斗数据请求之间。`INetInitSaveData.req`（0x6C2AAC）调用 `CreateJsonText4SessionID_UserID(true)`（0x6BB260），携带 `session_id`、`user_id`、`device_id`，通过 `BaseRequest` 发送签名请求。回调（0x6C2B60）只记录非空引用的正文，不反序列化。本站在创档事务内完成初始化，此处仅核验待教程存档和初始库存初始化记录，缺失返回 409，成功返回签名空正文。重试不发放、不重置进度。原服额外写入行为未知。
- 昵称更新和战斗任务参数上报的客户端回调不消费业务正文；战斗任务上报包含连击、技能次数、击败敌人数、六种消除数量和整数数组 `defeat_enemy_array`，数组各整数的含义及原版任务规则仍未知。
- 原版令牌响应的 `session_id` 已确认是字符串，实际格式、校验和过期规则未知。

## 外部定义

正式入口从同一个 MySQL 主库读取玩家状态、角色、技能、规则、教程映射和剧情赠礼。数据结构和校验分别以 [角色定义](../src/game/character_definitions.py)、[教程映射](../src/game/tutorial_catalog.py) 和 [剧情赠礼](../src/game/story_gifts.py) 为准；已领取的赠礼配置不得更改。

空库由发布包的 initialize 命令或仓库管理工具初始化。正式启动不会创建用户库或定义库文件。教程建档采用用户确认的自建映射，原服对应关系未核实。模板选择 0、1、2 分别对应慶次郎（图鉴 1）、弁丸（图鉴 5）、五右衛門（图鉴 9）。模板中对应武将 ID 分别为 1、5、9，建档只授予所选武将；缺少所引用角色时拒绝加载，不自动改选。

默认配置为三个选择定义 `(adv_part_id=1, area_id=-1)`，四事件为 TOP/START→1、END/HOME→2。这是用户明确授权的自建规则，允许重复播放，不是还原的原服映射。原客户端静态调用确认初始教程使用此请求键及 START/END；已解事件 1 引用 Tutorial001（战前），事件 2 引用 Tutorial002（战后），调试事件 900001 不参与映射。客户端没有通用的零或负事件 ID 跳过机制，不能用这些值代替未知事件。

[003 剧情事件](STORY_V63000.md)按关卡与区域或实际剧情号读取已解锁剧情，教程按初选及精确请求键匹配。普通战另允许已解锁且明确配置 `no_story=true` 的区域以 `(0, area_id)` 查询无事件状态。未配置的演习场 (0, 1)、未解锁的剧情或缺少事件的剧情映射返回 404。查询不记录播放、不发奖，播放回执和已配置剧情赠礼走独立签名请求。

播放标记接受该剧情的 `event_type=0至3`，按字符串 `user_id` 保存并去重；教程完成后仍允许读取剧情和记录战后/重播标记，不重新创建待教程状态。其他剧情或播放类型仍拒绝。未定义的教程剧情或区域返回 503，并记录 `Tutorial story unavailable reason=story_mapping_missing` 及选择、剧情和区域编号，不输出用户标识或密钥。运行资源目录须包含两事件的 `Event\xml\xml_Event_00000{1,2}.assetbundle` 和 `Event\txt\txt_Event_00000{1,2}.assetbundle`；原有资源索引按原字节发布它们，不把解出的文本替换成下载包。后续区域分支与实际 APK 播放仍未验证，不能据接口成功认定完整教程可用。

剧情赠礼没有新增默认定义。查询只接受已解锁且映射到对应事件号的剧情，未配赠礼时列表为空。无对应事件或领取不存在的赠礼返回 404。详见[剧情赠礼](STORY_V63000.md)。

## v63000 启动与账号删除

- SystemTask 在资源检查后创建 INetReqTutorialProgress 和 INetUpdateMobaName。后者 req（0x6C2BD4）仅写会话、用户、设备，callback（0x6C2C88）不解析业务正文。TitleDirector 等待 INetReqUserAccountDeleteCheck 完成，读取 isAccountDelete 决定是否提示。MyPageOtherTop 同样查询状态，确认后构造 INetReqUserAccountDelete(false)，写布尔 is_delete_cancel，沿用基类回调。true 表示撤销。启动链的两个接口必须经过正式白名单。NETWORK_RESPONSE_ID.DATABASE_NO_RESOURCE 为 400，即使 HTTP 成功也要记录协议错误。
- MobageBridge.java 将 AuthorizeTokenSuccess 的 message 交给原客户端。NetworkManager.onAuthorizeSuccess（0x6CFA94）传给 SendVerifier，MoveNext 在 0x6D54B0 读取 verifier 字段，随后读取响应 session_id。项目以当前 SDK 会话签发 verifier 和绑定游戏设备的会话，退出或重新登录后失效。空 verifier 的测试会话没有删号权限。桥接登录只按安装绑定，禁止 HTTP 自选账号。
- 用户指定 7 天冷静期和后台撤销。已有存档申请后保存 UTC 毫秒截止时间，重复不延期。玩家管理页按显示的截止时间条件撤销。到期不可撤销，签名服务启动时及每分钟扫描，SDK 登录也检查。事务清理玩家数据、好友关系、账号名称、所有设备绑定和账号，失败回滚重试。新登录重新分配 ID。未设等待期以外的奖励或玩法。

## 第四轮架构复核

- 01　v63000 dump.cs 66205–66244、71431–71454 区分报价、召唤与武将结果。用户指定首领下单不实际扣费、不赠币，确认后真实入库并返回原协议结果。保留资格、价格、取消与收据幂等检查。
- 02　首领面板、召唤和后台依次读取指定卡池、权重与报价。面板只读，发放共享锁定配置，编辑独占锁定配置。
- 03　INetRestaurantHome、INetReqRestaurant、Give 和 Exit（dump.cs 69123–69198）沿用 docs/RESTAURANT_HOME.md 的显示和结算规则。用户指定后台饱腹度为今天有效值，结清至当前 UTC 日，保留进店资格与领奖日。仅编辑倒计时不改变日期。
- 04　INetReqEquipData（dump.cs 67867）和仓库列表 INetReqMyPageCharaStorageRoomChara（67501）分开读取。后台库存按实例分页后加载节点，编队候选沿用保存校验的仓库排除规则，保留原有五槽和实例序号。
- 05　MyPageResponse（dump.cs 71783）同一请求读取体力、BP、编队和统计。沿用 4355b73 的提交规则，快照失败回滚，响应组装失败保留恢复。同一时点重试不得重复恢复。
- 06　正常关闭先停接请求，按 HTTP 套接字超时时长最多等待 10 秒，再关闭诊断流、预览和连接池。超时记在途数量，迟归请求跳过已关闭的诊断流。外部强制终止进程不保证完成收尾。

## 第五轮架构复核

- 01　v63000 dump.cs 65924、67005 和 docs/GIFTS.md 区分库存编号与使用类型。后台变更使用类型先核对已有库存，冲突时拒绝整次编辑，保留版本检查和领取事务内的二次校验。
- 02　dump.cs 67519–67555、73547–73573 按 em_id 读取名称与正文，状态读取必杀、四个技能字段和 has_description。公开详情不依赖库存或发现记录。当前目录无武将传记正文，描述缺失或技能不完整时返回 404，不生成占位文本。
- 03　回归资格与领取仍由 004、005 联动，用户指定仅过期重排的回归活动重新编号。详见 docs/GIFTS.md。
- 04　INetCreateSaveData（dump.cs 66722）选择值与武将编号分开校验。重试核对初始选择、角色和初始化标志，只有插入新存档的事务读取初始配置。缺配置时同事务回滚。
- 05 发布版通过 python server.py 在前台运行，开发机可用 start.bat。退出时关闭共用监听器，等待在途请求，关闭数据库连接池。配置变更后手动重启。

## 第六轮架构复核

- 01　v63000 dump.cs 73354、67867、71783 的稀有度、编队和主页读取共用实例身份。后台变更星级前检查所有持有实例（含仓库），有持有者时拒绝整批编辑。MySQL 入库在同一事务共享锁下复核星级，避免写入旧目录快照。不清档。
- 02　INetReqGiftParamList 和 GiftParamListResponse（dump.cs 67005、72769）一次返回多项奖励。后台下调武将等级上限前锁定礼包版本并核对未结束活动，复用发布和领取的等级校验。已到期活动在重新排期时重新校验。
- 03　武将数值编辑只锁目标参数行，锁定后从同一快照重建目录。玩家实例编辑先按武将编号共享读取定义，再按需共享读取成长或觉醒规则，保留实例写锁和原版本检查。仅调整存储访问顺序，客户端字段不变。
- 04　原版 6.3.0 ARM64 的 GlobalWork.IsStockCharaOver（0x731694–0x7316A8）判断 m_numStockChara > user_status.storage，MyPageBattle.Update 在 0x5B71C0 调用。普通抽卡另用 IsStockCharaOverLitleTooMuch。MyPageBossGet.Update 0x5BD2AC–0x5BD350 依报价创建召唤请求，未见上述判断。用户指定首领允许超额，主页分别返回实有数与扩容后的真实容量，礼包仍检查空间，已兑现重试不重复入库。
- 05　礼包武将授予批次只存活于一个玩家的一次领取事务。初始值与成长规则按需读取一次，每种武将独立维护序号、加护与首次获得标志。仍按原活动顺序返回 em_num 和 em_lv，领取失败整批回滚。
- 06　dump.cs 72124–72158、83482–83522，GlobalWork.GetUserItemNum 在 0x730C60 比较固定枚举和 item_id，0x730CB4 读取 num。GetUserItemData 在 0x730D90 也按 item_id 匹配。param.use_item_id 是独立字段。按用户决定固定已有映射，替代第五轮仅有库存时限制类型变更的规则。后台与写入均禁止更改类型，不重写存档。

## 第七轮架构复核

- 01　6.3.0 dump.cs 67005、72769、72913 区分礼包列表、图鉴号和持有状态。按项目已有礼包公开条件，活动中和未来的武将奖励都需要正数图鉴号。后台清零前先锁礼包版本再检查引用，冲突整次拒绝。过期活动仍在重新发布时校验。隔离存档曾复现清零导致同次领取的两和武将一起回滚并返回 503。
- 02　005 的玩家领取仍按 [礼包规则](GIFTS.md) 锁定版本和发放。后台查看用一致快照，发布按版本写入，不改变原版列表响应。
- 03　INetReqEquipData（67867）和 StockChara.grace_num（71859）沿用原槽位投影。后台调整上限时，按持有者和序号分批加载节点，完整解码含仓库的实例。批量大小只影响数据库读取。
- 04　图鉴、编队与召唤使用启动及后台提交后统一发布的目录。缺图、换装在发布时投影，卡池仍按当前名单和各池规则筛选，历史持有与发现标记不变。
- 05　首领面板与召唤（66205–66244、71431–71454）沿用原目标、凭据和 get_chara、first_flag、boss_get。兑现仅在抽取事务核单一次，已兑现先重放，新请求仍校验价格、名单和开放期，保留项目免扣费与超额入库规则。
- 06　INetReqAdvPartData（67632）按 [剧情规则](STORY_V63000.md) 读取关卡和角色。剧情存储统一版本条件，MySQL 条件写入。解锁、回放与脚本校验不变。

## 后台身份与游戏协议

按用户指定的后台权限，Directus 负责登录、会话和角色。游戏扩展只向回环地址转发许可的业务接口，写入还要求 HTTPS 同源和 JSON。同库后开放星级、武将加成、登录奖励、礼包、玩家存档、卡池、剧情、武将、道具、技能类型文案、技能、技能效果、必杀和必杀效果十四个可见原生集合，另有只读隐藏的武将身份集合供关联查询。道具使用 Directus 带锁单行更新。卡池、剧情、武将、技能与必杀的 Hook 校验权限后调用游戏服务，由 Python 独占写入、校验和缓存发布。其余游戏表通过 DB_EXCLUDE_TABLES 排除。公开图鉴按定义投影，不查询玩家。原客户端 v63000 的签名入口和存档发现状态仍由 signed_dispatch 与原图鉴逻辑处理。后台权限不会改变原客户端参数、回包或发现状态，详见 [部署说明](SERVER.md#管理门户)。


玩家管理沿用原版 6.3.0 的数据边界。只读核对 `INetReqMyPage_methods.txt`，请求以 CreateJsonText4SessionID_UserID(true) 构造身份，回调解析 MyPageResponse，涉及教程重放分支、GlobalWork.m_myPageResponse 和 user_status。后台分栏和自动保存由项目指定。Directus 通过 useItems 读取 player_saves 两列，按原列表范围展示，业务表单使用原管理接口校验存档、版本和权限，不调用客户端主页请求，不补建缺失分区。

运营管理核对 6.3.0 的 INetReqCharaBoostData、INetReqGiftParamList、INetLoginBonusItemGetParam 方法转储。前两者用会话和用户构造请求，回调分别读取 CharaBoostResponse 和 GiftParamListResponse。登录按 rmode 区分领取与预览，usedSheetNo 决定更新分支，见 [登录奖励](LOGIN_BONUS.md) 和 [礼包](GIFTS.md)。数据库自增编号仅供管理定位。加成在请求时按活动区间读取，月历按月读取版本，礼包发布与领取沿用原事务和领取凭据。管理界面保存后使用响应中的最新配置，不缓存玩家状态，也不重建无关的武将目录。

模型和星级核对 6.3.0 的方法转储。MyPageCharaStatusDetailTask 第 581、587、880 行用模型号缓存小图、大图并显示大图，第 480、795 行按 rarity_id 设置星级。Common/Utility 第 1489–1588 行分别经 GetLCharaFilePath、GetSCharaFilePath 请求贴图。后台模型书签直接绑定 character_models，独立按现有 atlas 服务查资源和关联。模型号、武将 ID 与图鉴号分别使用，不从文件名推导角色身份。星级表只读，补齐原已生效的映射不改变角色数值或玩家库存。

### 武将定义

四张表通过同一个武将 ID 一对一关联。characters 只维护武将 ID、名称、星级引用和图鉴号。character_models 保存基础、觉醒和换装模型，后两者的证据见[立绘核对](COSTUME_EVIDENCE.md)。character_parameters 保存数值、属性及初始状态。玩家选择的外观由每张卡独立保存。武将定义组装 param 时将 costume_change_id 置为 0，签名响应序列化时将未选择外观的值转换为 -1。character_skills 保存必杀引用与四个技能槽，技能内容仍由技能库管理。读取时组装客户端的 param 和 awake_param，图鉴号编辑会同步反映到库存和编队回包，玩家实例不承担武将定义的维护。此结构用于新建环境。
