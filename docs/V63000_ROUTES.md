# v63000 本地接口清单

[原包 43 个返回码与各场景处理](V63000_RESPONSE_IDS.md)覆盖 HTTP 状态、签名头、客户端响应和库存变化。新增接口或分支时同步核对。邮件失效通知、容量不足预览和批量跳过超限邮件使用 RESPONSE_OK，出售及合成遇到收藏素材使用 RETCODE_FAVORITE_ERROR，详见场景表。あに玉兑换 2013–2016 的显示、触发条件和重读顺序也见该表。

见[服务端测试设计与 009 验收场景](V63000_TDD.md)，按 HTTP 契约和重登流程核对全部路径。[客户端验收记录](CLIENT_ACCEPTANCE.md)另列个人版操作与已观察的入口。[条件接口核对](CLIENT_TRIGGERS.md)区分本轮从游戏内触发的 4 条及仍仅经协议验证的 20 条。

## 签名接口审核进度

[签名白名单](../src/game/signed_dispatch.py)已开放 **185/187**，另有 2 条 GET。其余 2 条签名 POST 有明确拒绝分支。计数按路径计算，不能据此换算整款游戏完成度。

本轮接通 089–098 的十个原包入口。客户端确认后走本服免费交付，不连接支付平台。此前从 97 条增至 175 条的 78 条按原审核号分组，入口以当前白名单为准。活动和成长数值未取得原服完整配置时，按本轮授权推定，范围与限制见各专题和签名测试。

| 范围 | 新增审核号 | 可用分支和限制 |
| --- | --- | --- |
| [任务、武将、社交](SECONDARY_LIVE.md) | 030、033、044–046、051–053、062–065、099–102 | 查询及保存设置、加护、可用外观、队伍与邀请记录。任务按实际达成记录结算，未接外部邀请平台。 |
| [道具、券抽、兑换和商品](SHOP_LIVE.md) | 071、076、079–081、083–098 | 已接通商品、福袋、券抽、免费订单和换装。确认时按订单和持有人交付，禁止真实扣款。活动箱与幻玉按期互斥。 |
| [讨伐](CHALLENGE_BATTLES.md) | 028、103–109 | 按首领、参与人、时限和斗志结算，保留求援和历史。 |
| [钥匙、招募、生存、强敌](CHALLENGE_BATTLES.md) | 029、082、117–127 | 限有效钥匙、通关目标和活动场次。 |
| [觉醒、双六](BOARD_EVENTS.md)和[探索](QUEST_V63000.md) | 110–116、128–150 | 普通及特殊觉醒、双六和 50 张探索地图的项目路线。按持有目标、付费场次或合法移动结算。 |

关闭项目为 035（[旧教程武将 381](SECONDARY_LIVE.md) 在新版流程不可达）与 151（调试缓存删除）。两条均返回签名业务错误 DATABASE_NO_RESOURCE，不发武将、不清缓存。[清单测试](../tests/test_interface_index.py)按方法、路径、启用状态逐行核对白名单。

上一阶段从 82 条增加至 97 条，新增 15 条如下。

| 范围 | 新增审核号 | 条件和限制 |
| --- | --- | --- |
| [武将养成](GROWTH_LIVE.md) | 031、041–043、047–050 | 武将页、强化、觉醒、加护合成、进化及素材出售。进化须有匹配的武将定义和已发布素材。加护合成要求有效槽位。 |
| [寄存、取回和出售](STOCK_LIVE.md) | 034、038–040 | 按武将和实例序号检查归属、保护状态与容量。 |
| [助战与通知](SUPPORT_NOTICE.md) | 066、006 | 普通合战胜利后领取双方友情点，被借用者读取实际入账通知。 |
| [友情抽取](FRIEND_DRAW_LIVE.md) | 077 | 普通友情单抽、十连与每日免费单抽。当前新库默认启用有完整资料的友情池。 |

上一阶段还增加[首战教学](FIRST_PLAY.md)、[默认普通合战](NORMAL_CAMPAIGN.md)和[真实掉落](BATTLE_DROPS.md)。普通合战随包提供 35 个合战、137 个区域、880 波。关卡编排、战斗数值、掉率与助战恢复等包含项目推断。另见[物语与赠礼](STORY_V63000.md)、[编队与好友](FORMATION_LIVE.md)、[邮件](MAIL_LIVE.md)和[黑卷抽取](GUIDE_030.md)。此后又扩展了[曜日合战](WEEKDAY_BATTLES.md)、[五属性素材](STOCK_LIVE.md)和[进化链](GROWTH_LIVE.md)。原服全部关卡、活动排期、配方和外部支付尚未完整还原。

后续可按[全部接口依赖与建议实现顺序](V63000_IMPLEMENTATION_ORDER.md)选择下一项，保留原审核编号。

沿用[原始审核清单](file:///C:/Users/Administrator/.codex/visualizations/2026/12/20/01a2941e-a65f-7940-a837-28b1303ca46e/v63000-review.md)编号。每次覆盖本节的当前进度和下一项，历史细节保留在专题文档和 Git 提交中。后续会话只需读取本节及 [AGENTS.md](../AGENTS.md)，按需查阅相关资料。

## 历史实现与原始路由分类

> 当前[商店与卡池](SHOP_LIVE.md)已移除创建订单即发货的旧试验行为。关卡与活动以文首专题及[曜日合战](WEEKDAY_BATTLES.md)为准。

本节至路径索引前保留历史实现和测试假设，包含已关闭和已替换的逻辑。当前开放状态见[路径索引](#路径索引)，可用模式及发放规则以各专题记录为准。

基于 Android v63000 的 IL2CPP URL 常量、请求方法和响应类型整理。路径前缀为 `/~app03/v63000/`，保留原有拼写及大小写。189 条路径包括 72 条原有路由和 117 条新增路由。原有路由沿用各自的权限、配置及存档要求，部分仍是教程或测试数据。

| 新增路由 | 数量 | 历史行为 |
| --- | ---: | --- |
| 好友模拟 | 10 | 查询好友、搜索、申请、审批、删除、撤回、助战、队伍和邀请码 |
| 库存模拟 | 9 | 收藏、已读、寄存、取回、出售、换装与兑换查询。兑换目录按本地卡池计算 |
| 训练模拟 | 6 | 普通区域、开战、体力、战斗序列、返回检查与结算 |
| 抽卡模拟 | 1 | 活动单抽，与原有好友单抽、十连共用武将定义和库存 |
| 玩法模拟 | 35 | 查询、任务、地图移动、斗志和抽卡 |
| 本地订单 | 8 | 与原有道具下单组成 9 条创建和确认接口 |
| 玩法扩展 | 46 | 讨伐、活动战、武将养成、兑换、道具和任务同步 |
| 未开放 | 2 | 账号删除和调试缓存删除 |

### 早期规则

- 新增 POST 沿用本机签名协议和存档检查。业务未开放时 HTTP 为 200，响应头 `id` 为非零的客户端错误码。签名或会话字段不合法返回 400，需要存档的玩法缺少存档返回 409。[标题续战查询](V63000_RESPONSE_IDS.md#创档前的续战查询)允许在创档前读取。白名单外的地址仍返回 404。共享签名不能认证真实玩家身份。
- 首页和道具商店刷新共用普通商品列表，按项目规则返回原价和 `sale_info: null`。v63000 的 `MyPageShopItemDataTask` 会为非空特卖信息读取结束时间。填入 0 会让每次刷新都重新触发特卖结束提示。
- 好友列表 `FriendsResponse` 包含 `friends`、收到的 `friend_req` 和助战使用记录 `friendUseList`。当前使用记录表示[尚未恢复满的候选](SUPPORT_NOTICE.md)，登录时间取最近一次登录奖励请求。优先沿用正整数玩家 ID，其他账号通过邀请码接口取得持久化数字 ID。申请需要对方批准，新环境双方好友上限均为 50。查无玩家时返回业务错误。
- 已配置武将定义时，友情抽卡按配置权重从可用定义中抽取，消耗和每日首抽见 [游玩指南](GUIDE_030.md#抽取消耗)，允许重复。首次获得按持有记录与本地抽卡序号判断。活动箱每轮最多 10 张，不放回抽取，可重置。没有原服概率或保底数据。可选的 `local_request_id` 在同一账号内应唯一，缺少它时重复请求会重复抽取。保留原有开关及库存上限。
- 寄存上限为 100，已寄存角色不参与编队、出售和合成。出售按持久化 `em_money` 与 `anitama + anitama_awake × 觉醒等级` 结算，详见[觉醒售价](AWAKENED_SALE.md)，拒绝初始、编队、收藏或带加护的角色。批量操作失败时整批回滚。
- 图鉴、库存、编队与战斗使用定义中的武将 ID、模型 ID 和图鉴编号。副本按 char_id 和 serial_no 区分。按本地假设，StockChara.uid 取资源文件 No_<model_id>.assetbundle 的模型编号，同模型可重复。图鉴发现包括库存、历史发放、实际战斗遭遇和借入助战。预览敌人不会登记发现。未持有武将可查看公开图鉴详情，查看不会发卡。
- 数据库与管理端保存资源文件编号 N。客户端收到的模型索引为 N−1，原版路径函数会加 1。未换装的 costume_change_id 必须为 −1，0 会选中第一套资源。武将 ID、图鉴号、副本序号和本地 UID 均不做此偏移。
- 本地模拟选敌优先从可用池抽取未持有武将，有其他候选时排除上一轮。演习、活动与讨伐按玩法和轮次保存选择，教程按初始选择匹配其他可用武将。敌方生命和攻击采用本地关卡平衡值。没有原服关卡表和掉率表。
- [普通合战](BATTLE_LIVE.md)按随包排期或运行目录覆盖文件生成多波序列并结算。旧演习场的固定奖励、随机敌军和模拟掉落已移除。
- 另为 `/~app03/HTML/` 的公告、帮助、抽卡说明和活动页面提供本地日文内容。未接入真实第三方 SDK、支付和网页服务。

### 玩法和本地订单

- 026 仅记录物语和普通战的任务上报，不能单凭客户端计数发放奖励。妖魔、活动、付费等未开放分支的下文描述只保留为历史资料。
- 阶梯单抽消耗一张稀有券（本地道具 3），无券走模拟订单，每三次保底当前池最高稀有度。指定武将招募消耗 30 点。[物语战](STORY_V63000.md) 根据明确的剧情定义、解锁条件和播放记录返回章节。进化候选取自持有角色，进化使用本地配方。讨伐和活动各自记录进度。无记录的历史和礼物仍返回空列表。
- v63000 的 `GachaBase.getResultChara` 按 `chara_array` 长度逐项读取 `first_flag` 和非 null 的 `daruma_type`。没有指定达摩类型时返回 `null`，由客户端使用默认值 −1。空数组会使有武将的结果越界。
- 抽卡页无可用卡池时发送 `stepup: null`。每个展示面板必须提供 `evoCharaModelIdList[0]`。没有原版进化映射时复用展示武将模型，两个字段均采用客户端从零开始的索引。
- 阶梯模拟池从资源齐全且稀有度编号为正的可见武将中，按稀有度编号降序、武将编号升序取前五名。普通轮等概率有放回抽取，第三轮在最高档内等概率抽取。券抽和模拟订单共用进度。详情页固定读取五个 items 字符串，缺项补空字符串。名单与概率均为本地规则。
- [探索钥匙和守卫](QUEST_KEYS.md)按地图路线结算。[探索武将](QUEST_ABILITIES.md)可从前 15 张图和魂玉兑换获得。
- [强化猫活动](CAT_BATTLES.md)开放两档五波关卡。
- [银钥匙和狸狩](SILVER_BATTLE.md)把双六奖励接到觉醒素材获取。
- [加护战场和金钥匙](GRACE_ROAD.md)可以掉落带宝珠的狐狸，胜利后还可能向参战队长提供加护。[加护合成](GRACE_LIVE.md)说明同卡开槽、选择与技能效果。
- [普通合战首通道具](STAGE_REWARDS.md)与该区域的首次胜利在同一事务结算。
- 探索从 [QuestParam 和 QuestMap](QUEST_V63000.md) 读取地图与地形。缺少定义时返回业务码 2502。
- 双六采用待核实棋盘。v63000 的 drawInit 按 1 起算的位置匹配格子，当前地图的 pos_id 为 1 至 8，起点为 1，路线 index 为 0 至 7。每次消耗 1 斗志，前进 1 至 6 格，落到位置 3、5、7 分别得 20、40、60 两，绕过起点奖励 100 两。地图坐标和资源匹配尚未实机验证。双六每天可向每位好友送 20 两，收件人按编号领取，重复领取整批回滚。
- 用户指定首领召唤保留非零报价和下单流程，无实际扣费或赠币。创建返回订单编号，确认时实际入库并按收据重放。其余模拟订单只适用于隔离测试环境。创建订单返回 `local-` 加 32 位十六进制编号。每份道具订单奖励 1000 两和 100 魂玉（anitama），同时发道具、扩容或福袋。其余模拟抽卡订单同样先发 1000 两和 100 魂玉，确认时入库武将。道具确认返回 `{"status":"OK"}`。订单归属、商品类别和抽卡结果持久化。删除存档同时清理订单。模拟货币没有真实价值。
- 推荐传唯一 `local_request_id`。无此字段时，同一账号和商品参数的请求在首单后 60 秒内共用交易号，已确认的道具和抽卡订单不再参与此合并。道具在创建测试订单时发放，重复确认同一交易号不会再次发放。超过时间窗口可再次入账。[MobageSDK 测试包](SERVER.md#mobagesdk) 将 `MobageBankDebit.continueTransaction` 交给服务端验证收据、归属及状态，未接入桥接的客户端仍可能循环。商店底部的硬币余额由客户端调用 `Mobage.Bank.Account.GetBalance` 取得，失败时显示 Error。商品和道具列表不提供该余额。

### 讨伐和活动

- 妖魔讨伐按首页、列表、准备、编队、战斗序列、结算和历史串联。列表每页 10 条，求援使好友可见。每只首领存在 1 小时，初始血量为 500，每级增加 500，最高 50000。使用 1、2、3 点斗志分别对应 1、2.5、4 倍攻击。序列请求扣费，重试和后续 useBp 不重复扣。标题恢复分开返回 battle 和 bigboss。
- 实际扣血上限为剩余血量，每 10 伤害向上取整计 1 分，发现者自己击杀加 10 分。造成伤害但未击杀发 25 两与 5 经验，击杀发 100 两与 20 经验。只保留当前和前一只首领的历史，参战编队按查询时的存档展示。本服每七天独立排名，积分相同并列。每跨过 50 分再发 100 两。旧版累计积分保留在旧字段。结果包只有伤害与倍率，同一场可以重试，跨场迟到的无标识结果无法区分。
- 觉醒、强敌、生存、双六各提供一条本地活动战路线，复用转珠棋盘和武将定义。活动和演习各自按通关次数升至最高 100 级。首场 50 两与 10 经验，每级再加 5 两和 1 经验。棋盘按场次键生成，排除开场三连。斗志或士气、返回键、血量和奖励写入存档。活动头像、敌方属性、时间、掉落、进度和数值属于测试规则。活动战的胜负依赖客户端回报。默认顺序物语的战斗采用零消耗、零奖励的项目规则。未恢复原服活动表、剧情关卡配置和完整的失败退出处理。
- 魂玉兑换按[客户端三个分页](EXCHANGE_ANITAMA.md)列出武将、进化素材和其他道具。基础价为 50 魂玉，武将和抽取券另计可出售的魂玉额度，不限次数。进化要求目标满级，消耗两名未保护的同款武将和 100 两，目标按已核对的进化分支确定。图鉴或相同模型本身不是进化链证据。加护装备验证本场候选和既有效果，宝珠合成只允许已持有的有效材料，换装仅接受定义中存在的模型。旧教程请求的 381 号 13 级武将在当前流程不发放。
- 业务失败时查看服务端日志中的 `Signed business error` 及 `response_id`。URL 已登记不表示所有分支已实机验证。部分老接口只有常量，参数或响应为本地推定。

### 本地规则与边界

- [礼包](GIFTS.md)和[登录奖励](LOGIN_BONUS.md)按配置发放。饭屋规则见[饭屋](RESTAURANT_HOME.md)。
- 七日周期从 Unix 纪元起算。演习通关后按持有列表选择本期特效武将，向客户端下发攻击倍率 1.2。当期曜日合战胜利三次后，周期最后 48 小时普通强化费用暂定减半，按整批向上取整。大成功独立提供 1.5 倍新增经验，详见[强化规则](SYNTHESIS_BONUS.md)。主页只列已配置且满足前置条件的未读首页剧情。
- 189 条路径的索引测试检查路由登记。账号注销申请和撤销已接入，调试清缓存保持关闭。

## 路径索引

响应类型和业务字段来自可识别的请求写入及回调反序列化代码，供核对协议使用。省略通用身份字段，破折号表示未提取。该列不表示已验证每个参数或已实现全部业务。

| 方法 | 文件名 | 状态 | 响应类型线索 | 请求字段线索 |
| --- | --- | --- | --- | --- |
| POST | `apply_bill_boss_gacha.php` | 已开放 | `BossGachaResponse` | `transaction_id` |
| POST | `apply_bill_gacha.php` | 已开放 | `GachaGetResponse` | `transaction_id` |
| POST | `apply_bill_item.php` | 已开放 | `ApplyBankTransactionResponse` | `transaction_id` |
| POST | `apply_bill_item_unity.php` | 已开放 | `ApplyBankTransactionResponse` | `transaction_id` |
| POST | `apply_bill_stepup_gacha.php` | 已开放 | `StepUpGachaResponse` | `transaction_id, select_stepup, real_gacha_id` |
| POST | `create_bill_boss_gacha.php` | 已开放 | `CreateBankTransactionResponse` | `chara_id, area_id` |
| POST | `create_bill_gacha.php` | 已开放 | `CreateBankTransactionResponse` | `gacha_id, num, use_item, app_time` |
| POST | `create_bill_item.php` | 已开放 | `CreateBankTransactionResponse` | `sale_id, quantity, sub_id` |
| POST | `create_bill_stepup_gacha.php` | 已开放 | `CreateBankTransactionResponse` | `gacha_id, isUseItem, select_stepup, real_gacha_id` |
| POST | `request_CharaParameter.php` | 已开放 | — | `em_id` |
| POST | `request_adv_part_all_user_stock_home.php` | 已开放 | `AdvPartAllUserStockHomeResponse` | — |
| POST | `request_adv_part_chara_get.php` | 已开放 | `AdvPartCharaGetResponse` | `chara_id_list` |
| POST | `request_adv_part_data.php` | 已开放 | `AdvPartDataResponse` | `adv_part_id, area_id` |
| POST | `request_adv_part_present_item_list.php` | 已开放 | `AdvPartPresentItemListResponse` | `adv_part_id, event_type` |
| POST | `request_adv_part_present_item_user_add.php` | 已开放 | `AdvPartPresentItemUserAddResponse` | `presentParam, adv_part_id, event_type` |
| GET | `request_app_version.php` | 原有路由 | — | — |
| POST | `request_approval_friend.php` | 已开放 | [FriendApprovalResponse](V63000_RESPONSE_IDS.md#好友申请与审批) | `tgt_id` |
| POST | `request_awake_event.php` | 已开放 | `AwakeEventResponse` | — |
| POST | `request_awake_event_reward.php` | 已开放 | — | — |
| POST | `request_awake_event_special.php` | 已开放 | `AwakeEventSpecialResponse` | — |
| POST | `request_awake_event_special_reward.php` | 已开放 | `AwakeEventSpecialRewardResponse` | — |
| POST | `request_awake_event_special_start.php` | 已开放 | `AwakeEventSequence` | `area_id, help_user_id, cam_mode` |
| POST | `request_awake_event_start.php` | 已开放 | `AwakeEventSequence` | `area_id, help_user_id, cam_mode` |
| POST | `request_awake_synth.php` | 已开放 | `SynthesisResponse` | `synth_json` |
| POST | `request_battleSeq.php` | 已开放 | `BattleSequence` | `area_id, help_user_id, cam_mode` |
| POST | `request_battle_clr.php` | 已开放 | `BattleClrResponse` | `btlclr_json, b_survival, b_sugoroku, sugoroku_id, puzzle_mission_clear_num, medal_boost_rate` |
| POST | `request_battle_compo.php` | 已开放 | `BattleCompoResponse` | `help, discovery, big_boss` |
| POST | `request_battle_friend_list.php` | 已开放 | `BattleFriendListResponse` | `big_boss` |
| POST | `request_battle_return_check.php` | 已开放 | [BattleReturnCheckResponse](V63000_RESPONSE_IDS.md#创档前的续战查询) | `return_key` |
| POST | `request_bigboss_battleSeq.php` | 已开放 | `INetReqBigBossBattleSequence.BigBossSeq` | `uid, finder_id, lv, use_bp, helper_id` |
| POST | `request_bigboss_help.php` | 已开放 | — | `uid` |
| POST | `request_bigboss_history.php` | 已开放 | `BigBossHistoryResponse` | `uid, finder_id, lv, page_no` |
| POST | `request_bigboss_list.php` | 已开放 | `BigBossListResponse` | `page_no` |
| POST | `request_bigboss_ready.php` | 已开放 | `BigBossReadyResponse` | `uid, finder_id, lv` |
| POST | `request_bigboss_result.php` | 已开放 | [BigBossResultResponse](V63000_RESPONSE_IDS.md#协战者删档) | `damage, medal_boost_rate` |
| POST | `request_bigboss_top.php` | 已开放 | `BigBossTopResponse` | — |
| POST | `request_boss_gacha.php` | 已开放 | `BossGachaResponse` | `chara_id, chara_lv, area_id` |
| POST | `request_boss_get_gacha_param.php` | 已开放 | `BossGachaParamResponse` | `area_id, chara_id` |
| POST | `request_boss_get_persuasion.php` | 已开放 | `BossGetPersuasionResponse` | `itemNo, charId, charLv` |
| POST | `request_box_gacha_reset.php` | 已开放 | `INetBoxGachaReset.ResponseParam` | `vc` |
| POST | `request_campaign_gacha.php` | 已开放 | `GachaGetResponse` | `gacha_id` |
| POST | `request_chara_boost_data.php` | 已开放 | `CharaBoostResponse` | `session_id`、`user_id`、`device_id` |
| POST | `request_chara_costume_list.php` | 已开放 | `MyPageCharaCostumeListResponse` | `em_id, serial_no, awake` |
| POST | `request_chara_description.php` | 已开放 | `MyPageCharaDescriptionResponse` | `em_id` |
| POST | `request_chara_name_model_id_list.php` | 已开放 | `MyPageCharaNameModelIdListResponse` | `chara_id_list` |
| POST | `request_chara_status.php` | 已开放 | `MyPageCharaStatusResponse` | `em_id` |
| POST | `request_check_friend.php` | 已开放 | `FriendChkResponse` 或[搜索无结果的空正文](V63000_RESPONSE_IDS.md#好友搜索) | `tgt_id` |
| POST | `request_costume_change.php` | 已开放 | — | `em_id, serial_no, costume_change_id` |
| POST | `request_costume_change_bill.php` | 已开放 | `CreateBankTransactionResponse` | `em_id, serial_no, costume_change_id, payment` |
| POST | `request_costume_change_bill_apply.php` | 已开放 | — | `transaction_id, transaction_param_1, transaction_param_2, transaction_param_3` |
| POST | `request_costume_change_bill_unity.php` | 已开放 | — | `transaction_id` |
| POST | `request_costume_change_cancel.php` | 已开放 | — | `em_id, serial_no` |
| POST | `request_debug_cache_delete.php` | 关闭 | — | — |
| POST | `request_delete_friend.php` | 已开放 | [空对象](V63000_RESPONSE_IDS.md#好友撤回与删除) | `tgt_id` |
| POST | `request_dukan.php` | 已开放 | `CharaCollectionResponse` | — |
| POST | `request_equip.php` | 已开放 | — | `equip_tbl_id` |
| POST | `request_equip_data.php` | 已开放 | `EquipDataResponse` | `session_id`、`user_id`、`device_id` |
| POST | `request_evo_chara.php` | 已开放 | `EvoCharaResponse` | — |
| POST | `request_evo_chara_id.php` | 已开放 | `EvoCharaIdResponse` | `em_id, awake_lv` |
| POST | `request_evo_compo.php` | 已开放 | `EvoCompoResponse` | `src_id, dst_id, src_sn, material_array` |
| POST | `request_evo_item_stock.php` | 已开放 | `EvoItemStockResponse` | — |
| POST | `request_exchange_anitama.php` | 已开放 | `ExchangeAnitamaList` | `exchange_type` |
| POST | `request_exchange_anitama_chara_status.php` | 已开放 | `StockChara` | `em_id` |
| POST | `request_exchange_anitama_execute.php` | 已开放 | `ExchangeAnitamaExecute` | `em_id` |
| POST | `request_exec_asset_update.php` | 已开放 | — | `ver_code, dl_status, type_device` |
| POST | `request_explorer_event_start.php` | 已开放 | — | `area_id` |
| POST | `request_finish_asset_update.php` | 已开放 | — | `ver_code, val00, val01, val02, val03` |
| POST | `request_friend_gacha.php` | 已开放 | `GachaGetResponse` | `gacha_id, use_item, num, app_time` |
| POST | `request_friend_pending.php` | 已开放 | `FriendPendingResponse` | — |
| POST | `request_friend_pending_delete.php` | 已开放 | [空对象](V63000_RESPONSE_IDS.md#好友撤回与删除) | `friend_id` |
| POST | `request_friend_top.php` | 已开放 | `FriendTopResponse` | — |
| POST | `request_gacha_param.php` | 已开放 | `GachaParamResponse` | — |
| POST | `request_gacha_param2.php` | 已开放 | `GachaParamResponse2` | — |
| POST | `request_get_select_stepup_gacha.php` | 已开放 | `GetSelectStepUpGachaParam` | — |
| POST | `request_gift_param_list.php` | 已开放 | `GiftParamListResponse` | — |
| POST | `request_grace_equip.php` | 已开放 | — | `chara_id, chara_serial_no, grace_id_array` |
| POST | `request_grace_hoju_synthesis.php` | 已开放 | — | `fox_chara_id1, fox_chara_serial_no1, fox_chara_id2, fox_chara_serial_no2, chara_id, chara_serial_no, grace_id_array` |
| POST | `request_grace_synth.php` | 已开放 | `SynthesisResponse` | `synth_json` |
| POST | `request_home_param.php` | 已开放 | — | `vc` |
| POST | `request_init_savedata.php` | 已开放 | 空正文 | `session_id`、`user_id`、`device_id` |
| POST | `request_invite_code.php` | 已开放 | `InviteCodeResponse` | `invite_code` |
| POST | `request_invitecode_check.php` | 已开放 | `InviteCheckResponse` | `invite_code` |
| POST | `request_item_param.php` | 已开放 | `ItemParamResponse` | `itm_id` |
| POST | `request_loginbonus_itemget.php` | 已开放 | `INetLoginBonusItemGetParam.ResponseParam` | `rmode` |
| POST | `request_lvup_param.php` | 已开放 | `CharacterLvupResponse` | — |
| POST | `request_mail_all_open.php` | 已开放 | `MailAllOpenResponse` | — |
| POST | `request_mail_list.php` | 已开放 | `MailListResponse` | `page` |
| POST | `request_mail_num.php` | 已开放 | `MailNumResponse` | — |
| POST | `request_mail_open.php` | 已开放 | `MailOpenResponse` | `uid` |
| POST | `request_mission.php` | 已开放 | `MissionParam` | — |
| POST | `request_mission_cancel_sheet.php` | 已开放 | — | `difficulty, mode` |
| POST | `request_mission_element_data_update.php` | 已开放 | — | `em_difficulty, em_pos_no, em_mission_id, em_mission_type, em_mission_value, em_mission_quota, em_mission_clear, em_mission_reward` |
| POST | `request_mission_update_battle_param.php` | 已开放 | — | `max_chain_num, sp_attack_num, enemy_dead_num, delete_block_fire_num, delete_block_ice_num, delete_block_storm_num, delete_block_holy_num, delete_block_magic_num, delete_block_life_num, defeat_enemy_array` |
| POST | `request_mission_userdata_update.php` | 已开放 | — | `em_difficulty, em_special_mission_id, em_new_sheet, em_mission_line_status_0, em_mission_line_status_1, em_mission_line_status_2, em_mission_line_status_3, em_mission_line_status_4, em_mission_line_status_5, em_mission_line_status_6, em_mission_line_status_7, em_mission_line, em_reward_line1, em_reward_line3, em_reward_line5, em_reward_complete, em_mission_complete, em_mission_complete_num` |
| POST | `request_moba_req.php` | 已开放 | `MobatomoReqResponse` | `mobafriend` |
| POST | `request_my_friend_data.php` | 已开放 | `MyFriendDataResponse` | `session_id`、`user_id`、`device_id` |
| POST | `request_mypage.php` | 已开放 | `MyPageResponse` | — |
| POST | `request_mypage_area.php` | 已开放 | `MyPageAreaResponse` | `stage_id, cam_mode` |
| POST | `request_mypage_battle_start.php` | 已开放 | `MyPageBattleResponse` | `area_id, cam_mode` |
| POST | `request_mypage_chara.php` | 已开放 | `MyPageCharaResponse` | — |
| POST | `request_mypage_chara_stockchara.php` | 已开放 | `MyPageCharaStockCharaResponse` | — |
| POST | `request_mypage_chara_storage_room_chara.php` | 已开放 | `MyPageCharaStorageRoomCharaResponse` | — |
| POST | `request_mypage_stage.php` | 已开放 | `MyPageStageResponse` | `cam_mode, adv_event_mode` |
| POST | `request_new_tutorial.php` | 已开放 | `NewTutorialResponse` | `cam_mode` |
| POST | `request_num_stock_chara.php` | 已开放 | `NumStockCharaResponse` | — |
| POST | `request_option_get.php` | 已开放 | `OptionGetResponse` | `get_user_id` |
| POST | `request_option_set.php` | 已开放 | — | `awake_picture` |
| POST | `request_quest.php` | 已开放 | `QuestParam` | `helper_id, help_chara_id, help_chara_awake` |
| POST | `request_quest_board.php` | 已开放 | `QuestBoardParam` | `board_id` |
| POST | `request_quest_charge.php` | 已开放 | `QuestChargeParam` | `quest_id, helper_id, help_chara_id, help_chara_awake` |
| POST | `request_quest_event_start.php` | 已开放 | `QuestEventSequence` | `help_user_id, cam_mode, em_quest_id, ene_encount_table_id` |
| POST | `request_quest_event_start_symbol_encount.php` | 已开放 | `QuestEventSequenceSymbolEncount` | `help_user_id, cam_mode, em_quest_id, map_id, pos_id_x, pos_id_y, obj_type` |
| POST | `request_quest_init.php` | 已开放 | `QuestInitParam` | — |
| POST | `request_quest_open_door.php` | 已开放 | `QuestOpenDoorParam` | `quest_id, map_id, pos_id_x, pos_id_y, obj_type, helper_id, help_chara_id, help_chara_awake` |
| POST | `request_quest_user_add_present.php` | 已开放 | `QuestUserAddPresentResponse` | `quest_id, send_user_id, em_item_type, em_id, em_num, em_level, em_awake, obj_uid` |
| POST | `request_quest_user_get_present.php` | 已开放 | `QuestPresentBox` | `uid_list` |
| POST | `request_quest_user_move.php` | 已开放 | `QuestUserMoveParam` | `quest_id, map_id, is_return` |
| POST | `request_quest_user_update.php` | 已开放 | `QuestUserUpdateParam` | `quest_id, map_id, pos_id_x, pos_id_y, old_pos_id_x, old_pos_id_y, search_point_id_list, obj_type, param1, set_hp_rate, help_user_id, help_chara_id, help_chara_awake, is_symbol_encount, friendStepItemIdList, is_warp, friendStepItemNumList` |
| POST | `request_quest_user_update_for_lose.php` | 已开放 | — | `quest_id` |
| POST | `request_quest_user_update_for_result.php` | 已开放 | `QuestUserUpdateForResultParam` | `quest_id, set_hp_rate, is_symbol_encount, obj_type` |
| POST | `request_quest_user_update_symbol_encount.php` | 已开放 | — | `quest_id, map_id, pos_id_x, pos_id_y, obj_type, damage` |
| POST | `request_remote_get.php` | 已开放 | `RemoteGetResponse` | `get_user_id` |
| POST | `request_remote_set.php` | 已开放 | — | `rem_gacha, rem_gacha_10, rem_gacha_boss, rem_battle, rem_friend, rem_help, rem_evo` |
| POST | `request_request_friend.php` | 已开放 | [FriendRequestResponse](V63000_RESPONSE_IDS.md#好友申请与审批) | `tgt_id` |
| POST | `request_restaurant.php` | 已开放 | `RestaurantParam` | — |
| POST | `request_restaurant_exit.php` | 已开放 | — | — |
| POST | `request_restaurant_give.php` | 已开放 | `RestaurantGiveParam` | `osyokuji_type` |
| POST | `request_restaurant_home.php` | 已开放 | `RestaurantHomeParam` | `is_realtime_countdown_end` |
| POST | `request_return_chara_wating_room.php` | 已开放 | — | `chara_list` |
| POST | `request_root_flag_update.php` | 已开放 | — | `root_flag` |
| POST | `request_savedata_check.php` | 已开放 | `SavedataCheckResponse` | — |
| POST | `request_savedata_create.php` | 已开放 | — | — |
| POST | `request_sell_evo_item.php` | 已开放 | `SellEvoItemResult` | `evo_item_id, evo_item_num` |
| POST | `request_send_chara_storage_room.php` | 已开放 | — | `chara_list` |
| POST | `request_set_adv_part_play_flag.php` | 已开放 | — | `adv_part_id, event_type` |
| POST | `request_shop_item.php` | 已开放 | `ShopItemsResponse` | — |
| POST | `request_shop_lucky_bag.php` | 已开放 | `SengokuLuckyBagList` | — |
| POST | `request_shop_lucky_bag_contents.php` | 已开放 | `SengokuLuckyBagContentsList` | `bag_id` |
| POST | `request_stepup_gacha.php` | 已开放 | `StepUpGachaResponse` | `gacha_id, isUseItem, select_stepup, real_gacha_id` |
| POST | `request_stock.php` | 已开放 | — | — |
| POST | `request_stock_add.php` | 关闭 | — | `chara_id, chara_lv` |
| POST | `request_stock_friend.php` | 已开放 | `FriendsResponse` | — |
| POST | `request_stock_sell.php` | 已开放 | `CharaSellResponse` | `chara_list` |
| POST | `request_sugoroku.php` | 已开放 | `SugorokuParam` | `helper_id, help_chara_id, help_chara_awake` |
| POST | `request_sugoroku_dice_throw_again.php` | 已开放 | `SugorokuDiceThrowAgain` | `sugoroku_id` |
| POST | `request_sugoroku_event_start.php` | 已开放 | `SugorokuEventSequence` | `help_user_id, cam_mode, em_sugoroku_id, area_id` |
| POST | `request_sugoroku_user_add_present.php` | 已开放 | `SugorokuUserAddPresentResponse` | `sugoroku_id, friend_id, em_item_type, em_id, em_num, em_level, em_awake` |
| POST | `request_sugoroku_user_get_present.php` | 已开放 | `SugorokuPresentBox` | `uid_list` |
| POST | `request_sugoroku_user_update.php` | 已开放 | `SugorokuUserUpdateParam` | `sugoroku_id, pos_id, mass_id, add_lap_num, move_cnt, friendStepItemIdList` |
| POST | `request_support_bonus.php` | 已开放 | [SupportBonusResponse](V63000_RESPONSE_IDS.md#战后零点助战确认) | `myId, tgtId, isFriend, point` |
| POST | `request_support_notice.php` | 已开放 | `SupportNoticeResponse` | — |
| POST | `request_survival.php` | 已开放 | `SurvivalParam` | — |
| POST | `request_survival_area_clear.php` | 已开放 | `SurvivalAreaClear` | `survival_id, difficulty, area_index, reward_id, cam_mode` |
| POST | `request_survival_event_start.php` | 已开放 | `SurvivalEventSequence` | `area_id, help_user_id, cam_mode, del_item, last_area` |
| POST | `request_survival_reward.php` | 已开放 | — | — |
| POST | `request_survival_stage.php` | 已开放 | — | — |
| POST | `request_survival_user_update.php` | 已开放 | — | `survival_id, difficulty, times, stage_num` |
| POST | `request_syn_cam.php` | 已开放 | — | — |
| POST | `request_synth.php` | 已开放 | `SynthesisResponse` | `synth_json` |
| POST | `request_teaminfo.php` | 已开放 | `TeamInfoResponse` | `tgt_user_id` |
| GET | `request_temporary_credential.php` | 原有路由 | — | — |
| POST | `request_title_param.php` | 已开放 | — | `vc` |
| POST | `request_token_credential.php` | 已开放 | — | — |
| POST | `request_tough_enemy.php` | 已开放 | `ToughEnemyParam` | — |
| POST | `request_tough_enemy_event_start.php` | 已开放 | `ToughEnemyEventSequence` | `area_id, help_user_id, cam_mode, attack_rate, em_tough_enemy_id, em_difficulty` |
| POST | `request_tough_enemy_ready.php` | 已开放 | `ToughEnemyReady` | `tough_enemy_id, difficulty, area_id` |
| POST | `request_tough_enemy_useBp.php` | 已开放 | [`m_bp_rec_all`](TOUGH_BP.md) | `useBp` |
| POST | `request_tough_enemy_user_update.php` | 已开放 | — | `tough_enemy_id, difficulty, damage, medal_log10, medal_boost_rate` |
| POST | `request_tutorial_clear.php` | 已开放 | — | — |
| POST | `request_tutorial_init_chara_id.php` | 已开放 | `TutorialInitCharaIdResponse` | `select_chara_no` |
| POST | `request_tutorial_progress.php` | 已开放 | `TutorialProgressResponse` | — |
| POST | `request_tutorial_progress_update.php` | 已开放 | — | `progress` |
| POST | `request_unlock_keybattle.php` | 已开放 | `INetUnlockKeyBattle.ResponseParam` | `val00` |
| POST | `request_update_favorites_user_stock.php` | 已开放 | — | `chara_list, isStorageRoom` |
| POST | `request_update_mobaname.php` | 已开放 | — | — |
| POST | `request_update_money.php` | 已开放 | `GetMoneyResponse` | — |
| POST | `request_update_newflag_user_stock.php` | 已开放 | — | `chara_list, isStorageRoom` |
| POST | `request_update_tutorial_topics.php` | 已开放 | — | `saw_tutorial_topics` |
| POST | `request_useBp.php` | 已开放 | — | — |
| POST | `request_useStamina.php` | 已开放 | — | `area_id, user_id, cam_mode, use_stamina` |
| POST | `request_use_bp_awake_event.php` | 已开放 | — | — |
| POST | `request_use_bp_quest.php` | 已开放 | `QuestUseBattlePointResponse` | `helper_id, help_chara_id, help_chara_awake` |
| POST | `request_use_bp_sugoroku.php` | 已开放 | — | — |
| POST | `request_use_item.php` | 已开放 | [妖魔符召唤](V63000_RESPONSE_IDS.md#协战者删档) | `item_id, num` |
| POST | `request_user_account_delete.php` | 已开放 | — | `is_delete_cancel` |
| POST | `request_user_account_delete_check.php` | 已开放 | `UserAccountDeleteCheckResponse` | — |
| POST | `request_user_item.php` | 已开放 | — | — |
| POST | `request_user_stock_chara_setting_get.php` | 已开放 | `UserStockCharaSettingGetResponse` | `em_id, serial_no` |
| POST | `request_user_stock_chara_setting_update.php` | 已开放 | — | `em_id, auto_sell, auto_awake` |
