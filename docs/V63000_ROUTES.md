# v63000 本地接口清单

见[服务端测试设计与 009 验收场景](V63000_TDD.md)，按 HTTP 契约和重登流程核对全部路径。

## 签名接口审核进度

本轮开放 012 教程提示、027 余额、036 收藏、037 已读、067 立绘设置、068 通知偏好。[签名白名单](../backend/account/signed_dispatch.py)已开放 **51/187**，剩余 136 个。见[测试和原版证据](V63000_TDD.md#首批接入与证据边界)。

009 战斗编队待[安卓版问题清单](V63000_PLAYER_QUESTIONS.md)的 G03、G08、F01、I06、K04 及[第一轮反馈](V63000_PLAYER_FEEDBACK.md)的 G09、G10 与原版资料交叉核实。006 等 066，007 等 017 及播放依赖。证据不足的分支继续关闭，下一步核对 010 教程重播与 014 剧情角色。

后续可按[全部接口依赖与建议实现顺序](V63000_IMPLEMENTATION_ORDER.md)选择下一项，保留原审核编号。

沿用[原始审核清单](file:///C:/Users/Administrator/.codex/visualizations/2026/12/20/01a2941e-a65f-7940-a837-28b1303ca46e/v63000-review.md)编号。每次覆盖本节的当前进度和下一项，历史细节保留在专题文档和 Git 提交中。后续会话只需读取本节及 [AGENTS.md](../AGENTS.md)，按需查阅相关资料。

## 路由索引

下表包含已关闭接口的历史实现，不能据此判断开放状态。

基于 Android v63000 的 IL2CPP URL 常量、请求方法和响应类型整理。路径前缀为 `/~app03/v63000/`，保留原有拼写及大小写。189 条路径包括 72 条原有路由和 117 条新增路由。原有路由沿用各自的权限、配置及存档要求，部分仍是教程或测试数据。

| 新增路由 | 数量 | 当前行为 |
| --- | ---: | --- |
| 好友模拟 | 10 | 查询好友、搜索、申请、审批、删除、撤回、助战、队伍和邀请码 |
| 库存模拟 | 9 | 收藏、已读、寄存、取回、出售、换装与兑换查询。兑换目录按本地卡池计算 |
| 训练模拟 | 6 | 普通区域、开战、体力、战斗序列、返回检查与结算 |
| 抽卡模拟 | 1 | 活动单抽，与原有好友单抽、十连共用武将定义和库存 |
| 玩法模拟 | 35 | 查询、任务、地图移动、斗志和抽卡 |
| 本地订单 | 8 | 与原有道具下单组成 9 条创建和确认接口 |
| 玩法扩展 | 46 | 讨伐、活动战、武将养成、兑换、道具和任务同步 |
| 未开放 | 2 | 账号删除和调试缓存删除 |

## 本地规则

- 新增 POST 沿用本机签名协议和存档检查。业务未开放时 HTTP 为 200，响应头 `id` 为非零的客户端错误码。签名或会话字段不合法返回 400，缺少存档返回 409。白名单外的地址仍返回 404。共享签名不能认证真实玩家身份。
- 首页和道具商店刷新共用普通商品列表，按项目规则返回原价和 `sale_info: null`。v63000 的 `MyPageShopItemDataTask` 会为非空特卖信息读取结束时间。填入 0 会让每次刷新都重新触发特卖结束提示。
- 好友列表 `FriendsResponse` 包含 `friends`、收到的 `friend_req` 和助战使用记录 `friendUseList`。使用记录来自当日助战，登录时间取最近一次登录奖励请求。优先沿用正整数玩家 ID，其他账号通过邀请码接口取得持久化数字 ID。申请需要对方批准，新环境双方好友上限均为 50。查无玩家时返回业务错误。
- 已配置武将定义时，友情抽卡按配置权重从可用定义中抽取，消耗和每日首抽见 [游玩指南](GUIDE_030.md#抽取消耗)，允许重复。首次获得按持有记录与本地抽卡序号判断。活动箱每轮最多 10 张，不放回抽取，可重置。没有原服概率或保底数据。可选的 `local_request_id` 在同一账号内应唯一，缺少它时重复请求会重复抽取。保留原有开关及库存上限。
- 寄存上限为 100，已寄存角色不参与编队、出售和合成。出售按持久化 `em_money` 与 `anitama` 结算，拒绝初始、编队、收藏或带加护的角色。批量操作失败时整批回滚。
- 图鉴、库存、编队与战斗使用定义中的武将 ID、模型 ID 和图鉴编号。副本按 char_id 和 serial_no 区分。按本地假设，StockChara.uid 取资源文件 No_<model_id>.assetbundle 的模型编号，同模型可重复。图鉴发现包括库存、历史发放、实际战斗遭遇和借入助战。预览敌人不会登记发现。未持有武将可查看公开图鉴详情，查看不会发卡。
- 数据库与管理端保存资源文件编号 N。客户端收到的模型索引为 N−1，原版路径函数会加 1。未换装的 costume_change_id 必须为 −1，0 会选中第一套资源。武将 ID、图鉴号、副本序号和本地 UID 均不做此偏移。
- 本地模拟选敌优先从可用池抽取未持有武将，有其他候选时排除上一轮。演习、活动与讨伐按玩法和轮次保存选择，教程按初始选择匹配其他可用武将。敌方生命和攻击采用本地关卡平衡值。没有原服关卡表和掉率表。
- 教程完成后普通关卡提供演习场。每名玩家同时保留一场训练，首次请求消耗或战斗序列时扣 1 士气，重复请求复用同一场。v63000 在单敌末波根据敌方 `param.em_race` 选择开战请求（GameDirector.EnemyRenewGameBattleData，0x78D6C0、0x78E0D4）。演习场按项目规则仅将战斗副本的该值设为 1，避免误走妖魔讨伐的 `useBp`。普通合战开放转珠前的 `useStamina` 接受整数 -1 或关卡消耗值。首次生成序列时有空位则按本地 30% 概率判定掉落该敌将，通关发放基础实例、首场 50 两、10 统帅经验和 10 友情点。原版结算请求未携带场次 ID，无法识别下一场开始后才到达的上一场结算重放。这里没有原版地图或战斗胜负校验。
- 另为 `/~app03/HTML/` 的公告、帮助、抽卡说明和活动页面提供本地日文内容。未接入真实第三方 SDK、支付和网页服务。

## 玩法和本地订单

- 演习场按场次接收连击、必杀、击杀与六色消珠数据，通关时更新九宫格。每条首次连线额外奖励 20 友情点。客户端上报值按任务目标封顶，服务端不重演棋盘。好友助战按 UTC 日每人奖励一次 10 点。邀请仅统计本地列表，不外发。
- 阶梯单抽消耗一张稀有券（本地道具 3），无券走模拟订单，每三次保底当前池最高稀有度。指定武将招募消耗 30 点。[物语战](STORY_V63000.md) 根据明确的剧情定义、解锁条件和播放记录返回章节。进化候选取自持有角色，进化使用本地配方。讨伐和活动各自记录进度。无记录的历史和礼物仍返回空列表。
- v63000 的 `GachaBase.getResultChara` 按 `chara_array` 长度逐项读取 `first_flag` 和非 null 的 `daruma_type`。没有指定达摩类型时返回 `null`，由客户端使用默认值 −1。空数组会使有武将的结果越界。
- 抽卡页无可用卡池时发送 `stepup: null`。每个展示面板必须提供 `evoCharaModelIdList[0]`。没有原版进化映射时复用展示武将模型，两个字段均采用客户端从零开始的索引。
- 阶梯模拟池从资源齐全且稀有度编号为正的可见武将中，按稀有度编号降序、武将编号升序取前五名。普通轮等概率有放回抽取，第三轮在最高档内等概率抽取。券抽和模拟订单共用进度。详情页固定读取五个 items 字符串，缺项补空字符串。名单与概率均为本地规则。
- 探索从 [QuestParam 和 QuestMap](QUEST_V63000.md) 读取地图与地形。缺少定义时返回业务码 2502。
- 双六采用待核实棋盘。v63000 的 drawInit 按 1 起算的位置匹配格子，当前地图的 pos_id 为 1 至 8，起点为 1，路线 index 为 0 至 7。每次消耗 1 斗志，前进 1 至 6 格，落到位置 3、5、7 分别得 20、40、60 两，绕过起点奖励 100 两。地图坐标和资源匹配尚未实机验证。双六每天可向每位好友送 20 两，收件人按编号领取，重复领取整批回滚。
- 用户指定首领召唤保留非零报价和下单流程，无实际扣费或赠币。创建返回订单编号，确认时实际入库并按收据重放。其余模拟订单只适用于隔离测试环境。创建订单返回 `local-` 加 32 位十六进制编号。每份道具订单奖励 1000 两和 100 魂玉（anitama），同时发道具、扩容或福袋。其余模拟抽卡订单同样先发 1000 两和 100 魂玉，确认时入库武将。道具确认返回 `{"status":"OK"}`。订单归属、商品类别和抽卡结果持久化。删除存档同时清理订单。模拟货币没有真实价值。
- 推荐传唯一 `local_request_id`。无此字段时，同一账号和商品参数的请求在首单后 60 秒内共用交易号，已确认的道具和抽卡订单不再参与此合并。道具在创建测试订单时发放，重复确认同一交易号不会再次发放。超过时间窗口可再次入账。[MobageSDK 测试包](../backend/SERVER.md#mobagesdk) 将 `MobageBankDebit.continueTransaction` 交给服务端验证收据、归属及状态，未接入桥接的客户端仍可能循环。商店底部的硬币余额由客户端调用 `Mobage.Bank.Account.GetBalance` 取得，失败时显示 Error。商品和道具列表不提供该余额。

## 讨伐和活动

- 妖魔讨伐按首页、列表、准备、编队、战斗序列、结算和历史串联。列表每页 10 条，求援使好友可见。每只首领存在 1 小时，初始血量为 500，每级增加 500，最高 50000。使用 1、2、3 点斗志分别对应 1、2.5、4 倍攻击。序列请求扣费，重试和后续 useBp 不重复扣。标题恢复分开返回 battle 和 bigboss。
- 实际扣血上限为剩余血量，每 10 伤害向上取整计 1 分，发现者自己击杀加 10 分。造成伤害但未击杀发 25 两与 5 经验，击杀发 100 两与 20 经验。只保留当前和前一只首领的历史，参战编队按查询时的存档展示。本服每七天独立排名，积分相同并列。每跨过 50 分再发 100 两。旧版累计积分保留在旧字段。结果包只有伤害与倍率，同一场可以重试，跨场迟到的无标识结果无法区分。
- 觉醒、强敌、生存、双六各提供一条本地活动战路线，复用转珠棋盘和武将定义。活动和演习各自按通关次数升至最高 100 级。首场 50 两与 10 经验，每级再加 5 两和 1 经验。棋盘按场次键生成，排除开场三连。斗志或士气、返回键、血量和奖励写入存档。活动头像、敌方属性、时间、掉落、进度和数值属于测试规则。活动战的胜负依赖客户端回报。默认顺序物语的战斗采用零消耗、零奖励的项目规则。未恢复原服活动表、剧情关卡配置和完整的失败退出处理。
- 魂玉兑换按[客户端三个分页](EXCHANGE_ANITAMA.md)列出武将、进化素材和其他道具。项目规则为每次 50 魂玉，不限次数。进化要求目标满级，消耗两名未保护的同款武将和 100 两，目标为同属性中更高稀有度的最低档。图鉴或相同模型本身不是进化链证据。仅接受已持有加护和有效材料，换装仅接受定义中存在的模型。进化教程固定请求 381 号 13 级，每存档发一次。
- 业务失败时查看服务端日志中的 `Signed business error` 及 `response_id`。URL 已登记不表示所有分支已实机验证。部分老接口只有常量，参数或响应为本地推定。

### 本地规则与边界

- 礼包接口仍关闭。[登录奖励](LOGIN_BONUS.md)按 UTC 自然月独立配置，完成教程后每天可领一次，查看模式不领取。用餐处以第一队总大将为准。漏访一天减 20 个百分点，满腹领奖后再减 20 个百分点，每天最多发 1 魂玉。幅度与奖励为待核实值。
- 七日周期从 Unix 纪元起算。演习通关后按持有列表选择本期特效武将，向客户端下发攻击倍率 1.2。演习通过三次后，周期最后两天强化经验为 1.5 倍，向下取整。主页只列已配置且满足前置条件的未读首页剧情。
- 189 条路径的索引测试检查路由登记。静态协议确认、教程数据和资源目录没有改成随机内容。未配置的召唤页、缺少资料的技能、第三方邀请及回归礼仍有限制，删除账号与调试清缓存保持关闭。

## 路径索引

响应类型和业务字段来自可识别的请求写入及回调反序列化代码，供核对协议使用。省略通用身份字段，破折号表示未提取。该列不表示已验证每个参数或已实现全部业务。

| 方法 | 文件名 | 状态 | 响应类型线索 | 请求字段线索 |
| --- | --- | --- | --- | --- |
| POST | `apply_bill_boss_gacha.php` | 首领订单（免扣费兑现） | `BossGachaResponse` | `transaction_id` |
| POST | `apply_bill_gacha.php` | 本地订单 | `GachaGetResponse` | `transaction_id` |
| POST | `apply_bill_item.php` | 本地订单 | `ApplyBankTransactionResponse` | `transaction_id` |
| POST | `apply_bill_item_unity.php` | 本地订单 | `ApplyBankTransactionResponse` | `transaction_id` |
| POST | `apply_bill_stepup_gacha.php` | 本地订单 | `StepUpGachaResponse` | `transaction_id` |
| POST | `create_bill_boss_gacha.php` | 首领订单（免扣费创建） | `CreateBankTransactionResponse` | `chara_id, area_id` |
| POST | `create_bill_gacha.php` | 本地订单 | `CreateBankTransactionResponse` | `gacha_id, num` |
| POST | `create_bill_item.php` | 本地订单 | `CreateBankTransactionResponse` | `sale_id, quantity, sub_id` |
| POST | `create_bill_stepup_gacha.php` | 本地订单 | `CreateBankTransactionResponse` | `gacha_id, isUseItem, select_stepup, real_gacha_id` |
| POST | `request_CharaParameter.php` | 玩法扩展 | — | — |
| POST | `request_adv_part_all_user_stock_home.php` | 原有路由 | `AdvPartAllUserStockHomeResponse` | — |
| POST | `request_adv_part_chara_get.php` | 玩法模拟 | `AdvPartCharaGetResponse` | `chara_id_list` |
| POST | `request_adv_part_data.php` | 原有路由 | `AdvPartDataResponse` | `adv_part_id, area_id` |
| POST | `request_adv_part_present_item_list.php` | 原有路由 | `AdvPartPresentItemListResponse` | `adv_part_id, event_type` |
| POST | `request_adv_part_present_item_user_add.php` | 原有路由 | `AdvPartPresentItemUserAddResponse` | `presentParam, adv_part_id, event_type` |
| GET | `request_app_version.php` | 原有路由 | — | — |
| POST | `request_approval_friend.php` | 好友模拟 | `FriendApprovalResponse` | `tgt_id` |
| POST | `request_awake_event.php` | 玩法模拟 | `AwakeEventResponse` | — |
| POST | `request_awake_event_reward.php` | 玩法扩展 | — | — |
| POST | `request_awake_event_special.php` | 玩法模拟 | `AwakeEventSpecialResponse` | — |
| POST | `request_awake_event_special_reward.php` | 玩法扩展 | `AwakeEventSpecialRewardResponse` | — |
| POST | `request_awake_event_special_start.php` | 玩法扩展 | `AwakeEventSequence` | `area_id, help_user_id, cam_mode` |
| POST | `request_awake_event_start.php` | 玩法扩展 | `AwakeEventSequence` | `area_id, help_user_id, cam_mode` |
| POST | `request_awake_synth.php` | 原有路由 | `SynthesisResponse` | `synth_json` |
| POST | `request_battleSeq.php` | 训练模拟 | `BattleSequence` | `area_id, help_user_id, cam_mode` |
| POST | `request_battle_clr.php` | 训练模拟 | `BattleClrResponse` | `btlclr_json, b_survival, b_sugoroku, sugoroku_id, puzzle_mission_clear_num, medal_boost_rate` |
| POST | `request_battle_compo.php` | 原有路由 | `BattleCompoResponse` | `help, discovery, big_boss` |
| POST | `request_battle_friend_list.php` | 好友模拟 | `BattleFriendListResponse` | `big_boss` |
| POST | `request_battle_return_check.php` | 训练模拟 | `BattleReturnCheckResponse` | `return_key` |
| POST | `request_bigboss_battleSeq.php` | 玩法扩展 | `INetReqBigBossBattleSequence.BigBossSeq` | `uid, finder_id, lv, use_bp, helper_id` |
| POST | `request_bigboss_help.php` | 玩法扩展 | — | `uid` |
| POST | `request_bigboss_history.php` | 玩法模拟 | `BigBossHistoryResponse` | `uid, finder_id, lv, page_no` |
| POST | `request_bigboss_list.php` | 玩法模拟 | `BigBossListResponse` | `page_no` |
| POST | `request_bigboss_ready.php` | 玩法扩展 | `BigBossReadyResponse` | `uid, finder_id, lv` |
| POST | `request_bigboss_result.php` | 原有路由 | `BigBossResultResponse` | `damage, medal_boost_rate` |
| POST | `request_bigboss_top.php` | 玩法模拟 | `BigBossTopResponse` | — |
| POST | `request_boss_gacha.php` | 首领召唤 | `BossGachaResponse` | `chara_id, chara_lv, area_id` |
| POST | `request_boss_get_gacha_param.php` | 首领召唤 | `BossGachaParamResponse` | `area_id, chara_id` |
| POST | `request_boss_get_persuasion.php` | 玩法扩展 | `BossGetPersuasionResponse` | `itemNo, charId, charLv` |
| POST | `request_box_gacha_reset.php` | 玩法扩展 | `INetBoxGachaReset.ResponseParam` | `vc` |
| POST | `request_campaign_gacha.php` | 抽卡模拟 | `GachaGetResponse` | `gacha_id` |
| POST | `request_chara_boost_data.php` | 已开放全服武将加成 | `CharaBoostResponse` | `session_id`、`user_id`、`device_id` |
| POST | `request_chara_costume_list.php` | 库存模拟 | `MyPageCharaCostumeListResponse` | `em_id, serial_no, awake` |
| POST | `request_chara_description.php` | 原有路由 | `MyPageCharaDescriptionResponse` | `em_id` |
| POST | `request_chara_name_model_id_list.php` | 原有路由 | `MyPageCharaNameModelIdListResponse` | `chara_id_list` |
| POST | `request_chara_status.php` | 原有路由 | `MyPageCharaStatusResponse` | `em_id` |
| POST | `request_check_friend.php` | 好友模拟 | `FriendChkResponse` | `tgt_id` |
| POST | `request_costume_change.php` | 玩法扩展 | — | `em_id, serial_no, costume_change_id` |
| POST | `request_costume_change_bill.php` | 玩法扩展 | `CreateBankTransactionResponse` | `em_id, serial_no, costume_change_id, payment` |
| POST | `request_costume_change_bill_apply.php` | 玩法扩展 | — | `transaction_id` |
| POST | `request_costume_change_bill_unity.php` | 玩法扩展 | — | `transaction_id` |
| POST | `request_costume_change_cancel.php` | 玩法扩展 | — | `em_id, serial_no` |
| POST | `request_debug_cache_delete.php` | 未开放 | — | — |
| POST | `request_delete_friend.php` | 好友模拟 | — | `tgt_id` |
| POST | `request_dukan.php` | 原有路由 | `CharaCollectionResponse` | — |
| POST | `request_equip.php` | 原有路由 | — | `equip_tbl_id` |
| POST | `request_equip_data.php` | 已开放编队查询 | `EquipDataResponse` | `session_id`、`user_id`、`device_id` |
| POST | `request_evo_chara.php` | 玩法模拟 | `EvoCharaResponse` | — |
| POST | `request_evo_chara_id.php` | 玩法扩展 | `EvoCharaIdResponse` | `em_id, awake_lv` |
| POST | `request_evo_compo.php` | 玩法扩展 | `EvoCompoResponse` | `src_id, dst_id, src_sn, material_array` |
| POST | `request_evo_item_stock.php` | 原有路由 | `EvoItemStockResponse` | — |
| POST | `request_exchange_anitama.php` | 库存模拟 | `ExchangeAnitamaList` | `exchange_type` |
| POST | `request_exchange_anitama_chara_status.php` | 库存模拟 | `StockChara` | `em_id` |
| POST | `request_exchange_anitama_execute.php` | 玩法扩展 | `ExchangeAnitamaExecute` | `em_id` |
| POST | `request_exec_asset_update.php` | 原有路由 | — | `ver_code, dl_status, type_device` |
| POST | `request_explorer_event_start.php` | 玩法扩展 | — | `area_id` |
| POST | `request_finish_asset_update.php` | 原有路由 | — | `ver_code, val00, val01, val02, val03` |
| POST | `request_friend_gacha.php` | 原有路由 | — | — |
| POST | `request_friend_pending.php` | 好友模拟 | `FriendPendingResponse` | — |
| POST | `request_friend_pending_delete.php` | 好友模拟 | — | `friend_id` |
| POST | `request_friend_top.php` | 原有路由 | `FriendTopResponse` | — |
| POST | `request_gacha_param.php` | 玩法模拟 | `GachaParamResponse` | — |
| POST | `request_gacha_param2.php` | 原有路由 | `GachaParamResponse2` | — |
| POST | `request_get_select_stepup_gacha.php` | 玩法模拟 | `GetSelectStepUpGachaParam` | — |
| POST | `request_gift_param_list.php` | 原有路由 | `GiftParamListResponse` | — |
| POST | `request_grace_equip.php` | 玩法扩展 | — | `chara_id, chara_serial_no, grace_id_array` |
| POST | `request_grace_hoju_synthesis.php` | 玩法扩展 | — | `fox_chara_id1, fox_chara_serial_no1, fox_chara_id2, fox_chara_serial_no2, chara_id, chara_serial_no, grace_id_array` |
| POST | `request_grace_synth.php` | 原有路由 | `SynthesisResponse` | `synth_json` |
| POST | `request_home_param.php` | 原有路由 | — | `vc` |
| POST | `request_init_savedata.php` | 核验待教程存档 | 空正文 | `session_id`、`user_id`、`device_id` |
| POST | `request_invite_code.php` | 好友模拟 | `InviteCodeResponse` | — |
| POST | `request_invitecode_check.php` | 玩法扩展 | `InviteCheckResponse` | `invite_code` |
| POST | `request_item_param.php` | 原有路由 | `ItemParamResponse` | `itm_id` |
| POST | `request_loginbonus_itemget.php` | 已开放 | `INetLoginBonusItemGetParam.ResponseParam` | `rmode` |
| POST | `request_lvup_param.php` | 原有路由 | `CharacterLvupResponse` | — |
| POST | `request_mail_all_open.php` | 原有路由 | `MailAllOpenResponse` | — |
| POST | `request_mail_list.php` | 原有路由 | `MailListResponse` | `page` |
| POST | `request_mail_num.php` | 原有路由 | `MailNumResponse` | — |
| POST | `request_mail_open.php` | 原有路由 | `MailOpenResponse` | `uid` |
| POST | `request_mission.php` | 玩法模拟 | `MissionParam` | — |
| POST | `request_mission_cancel_sheet.php` | 玩法扩展 | — | `difficulty, mode` |
| POST | `request_mission_element_data_update.php` | 玩法扩展 | — | `em_difficulty, em_pos_no, em_mission_id, em_mission_type, em_mission_value, em_mission_quota, em_mission_clear, em_mission_reward` |
| POST | `request_mission_update_battle_param.php` | 原有路由 | — | `max_chain_num, sp_attack_num, enemy_dead_num, delete_block_fire_num, delete_block_ice_num, delete_block_storm_num, delete_block_holy_num, delete_block_magic_num, delete_block_life_num, defeat_enemy_array` |
| POST | `request_mission_userdata_update.php` | 玩法扩展 | — | `em_difficulty, em_special_mission_id, em_new_sheet, em_mission_line_status_0, em_mission_line_status_1, em_mission_line_status_2, em_mission_line_status_3, em_mission_line_status_4, em_mission_line_status_5, em_mission_line_status_6, em_mission_line_status_7, em_mission_line, em_reward_line1, em_reward_line3, em_reward_line5, em_reward_complete, em_mission_complete, em_mission_complete_num` |
| POST | `request_moba_req.php` | 玩法模拟 | `MobatomoReqResponse` | `mobafriend` |
| POST | `request_my_friend_data.php` | 已开放好友数据查询 | `MyFriendDataResponse` | `session_id`、`user_id`、`device_id` |
| POST | `request_mypage.php` | 原有路由 | `MyPageResponse` | — |
| POST | `request_mypage_area.php` | 训练模拟 | `MyPageAreaResponse` | `stage_id, cam_mode` |
| POST | `request_mypage_battle_start.php` | 训练模拟 | `MyPageBattleResponse` | `area_id, cam_mode` |
| POST | `request_mypage_chara.php` | 原有路由 | `MyPageCharaResponse` | — |
| POST | `request_mypage_chara_stockchara.php` | 原有路由 | `MyPageCharaStockCharaResponse` | — |
| POST | `request_mypage_chara_storage_room_chara.php` | 库存模拟 | `MyPageCharaStorageRoomCharaResponse` | — |
| POST | `request_mypage_stage.php` | 原有路由 | `MyPageStageResponse` | `cam_mode, adv_event_mode` |
| POST | `request_new_tutorial.php` | 原有路由 | `NewTutorialResponse` | `cam_mode` |
| POST | `request_num_stock_chara.php` | 原有路由 | `NumStockCharaResponse` | — |
| POST | `request_option_get.php` | 原有路由 | `OptionGetResponse` | `get_user_id` |
| POST | `request_option_set.php` | 已开放 | — | `awake_picture` |
| POST | `request_quest.php` | 玩法模拟 | `QuestParam` | `helper_id, help_chara_id, help_chara_awake` |
| POST | `request_quest_board.php` | 玩法模拟 | `QuestBoardParam` | `board_id` |
| POST | `request_quest_charge.php` | 玩法模拟 | `QuestChargeParam` | `quest_id, helper_id, help_chara_id, help_chara_awake` |
| POST | `request_quest_event_start.php` | 玩法扩展 | `QuestEventSequence` | `help_user_id, cam_mode, em_quest_id, ene_encount_table_id` |
| POST | `request_quest_event_start_symbol_encount.php` | 玩法扩展 | `QuestEventSequenceSymbolEncount` | `help_user_id, cam_mode, em_quest_id, map_id, pos_id_x, pos_id_y, obj_type` |
| POST | `request_quest_init.php` | 玩法模拟 | `QuestInitParam` | — |
| POST | `request_quest_open_door.php` | 玩法模拟 | `QuestOpenDoorParam` | `quest_id, map_id, pos_id_x, pos_id_y, obj_type, helper_id, help_chara_id, help_chara_awake` |
| POST | `request_quest_user_add_present.php` | 玩法模拟 | `QuestUserAddPresentResponse` | `quest_id, send_user_id, em_item_type, em_id, em_num, em_level, em_awake, obj_uid` |
| POST | `request_quest_user_get_present.php` | 玩法模拟 | `QuestPresentBox` | `uid_list` |
| POST | `request_quest_user_move.php` | 玩法模拟 | `QuestUserMoveParam` | `quest_id, map_id, is_return` |
| POST | `request_quest_user_update.php` | 玩法模拟 | `QuestUserUpdateParam` | `quest_id, map_id, pos_id_x, pos_id_y, old_pos_id_x, old_pos_id_y, search_point_id_list, obj_type, param1, set_hp_rate, help_user_id, help_chara_id, help_chara_awake, is_symbol_encount, friendStepItemIdList, is_warp, friendStepItemNumList` |
| POST | `request_quest_user_update_for_lose.php` | 玩法扩展 | — | `quest_id` |
| POST | `request_quest_user_update_for_result.php` | 玩法扩展 | `QuestUserUpdateForResultParam` | `quest_id, set_hp_rate, is_symbol_encount, obj_type` |
| POST | `request_quest_user_update_symbol_encount.php` | 玩法扩展 | — | `quest_id, map_id, pos_id_x, pos_id_y, obj_type, damage` |
| POST | `request_remote_get.php` | 原有路由 | `RemoteGetResponse` | `get_user_id` |
| POST | `request_remote_set.php` | 已开放 | — | `rem_gacha, rem_gacha_10, rem_gacha_boss, rem_battle, rem_friend, rem_help, rem_evo` |
| POST | `request_request_friend.php` | 好友模拟 | `FriendRequestResponse` | `tgt_id` |
| POST | `request_restaurant.php` | 原有路由 | `RestaurantParam` | — |
| POST | `request_restaurant_exit.php` | 原有路由 | — | — |
| POST | `request_restaurant_give.php` | 原有路由 | `RestaurantGiveParam` | `osyokuji_type` |
| POST | `request_restaurant_home.php` | 原有路由 | `RestaurantHomeParam` | `is_realtime_countdown_end` |
| POST | `request_return_chara_wating_room.php` | 库存模拟 | — | `chara_list` |
| POST | `request_root_flag_update.php` | 原有路由 | — | `root_flag` |
| POST | `request_savedata_check.php` | 原有路由 | — | — |
| POST | `request_savedata_create.php` | 原有路由 | — | — |
| POST | `request_sell_evo_item.php` | 原有路由 | `SellEvoItemResult` | `evo_item_id, evo_item_num` |
| POST | `request_send_chara_storage_room.php` | 库存模拟 | — | `chara_list` |
| POST | `request_set_adv_part_play_flag.php` | 原有路由 | — | `adv_part_id, event_type` |
| POST | `request_shop_item.php` | 玩法模拟 | `ShopItemsResponse` | — |
| POST | `request_shop_lucky_bag.php` | 玩法模拟 | `SengokuLuckyBagList` | — |
| POST | `request_shop_lucky_bag_contents.php` | 玩法模拟 | `SengokuLuckyBagContentsList` | `bag_id` |
| POST | `request_stepup_gacha.php` | 玩法模拟 | `StepUpGachaResponse` | `gacha_id, isUseItem, select_stepup, real_gacha_id` |
| POST | `request_stock.php` | 原有路由 | — | — |
| POST | `request_stock_add.php` | 玩法扩展 | — | `chara_id, chara_lv` |
| POST | `request_stock_friend.php` | 好友模拟 | `FriendsResponse` | — |
| POST | `request_stock_sell.php` | 库存模拟 | `CharaSellResponse` | `chara_list` |
| POST | `request_sugoroku.php` | 玩法模拟 | `SugorokuParam` | `helper_id, help_chara_id, help_chara_awake` |
| POST | `request_sugoroku_dice_throw_again.php` | 玩法扩展 | `SugorokuDiceThrowAgain` | `sugoroku_id` |
| POST | `request_sugoroku_event_start.php` | 玩法扩展 | `SugorokuEventSequence` | `help_user_id, cam_mode, em_sugoroku_id, area_id` |
| POST | `request_sugoroku_user_add_present.php` | 玩法模拟 | `SugorokuUserAddPresentResponse` | `sugoroku_id, friend_id, em_item_type, em_id, em_num, em_level, em_awake` |
| POST | `request_sugoroku_user_get_present.php` | 玩法模拟 | `SugorokuPresentBox` | `uid_list` |
| POST | `request_sugoroku_user_update.php` | 玩法模拟 | `SugorokuUserUpdateParam` | `sugoroku_id, pos_id, mass_id, add_lap_num, move_cnt, friendStepItemIdList` |
| POST | `request_support_bonus.php` | 玩法模拟 | `SupportBonusResponse` | `myId, tgtId, isFriend, point` |
| POST | `request_support_notice.php` | 原有路由 | `SupportNoticeResponse` | — |
| POST | `request_survival.php` | 玩法模拟 | `SurvivalParam` | — |
| POST | `request_survival_area_clear.php` | 玩法扩展 | `SurvivalAreaClear` | `survival_id, difficulty, area_index, reward_id, cam_mode` |
| POST | `request_survival_event_start.php` | 玩法扩展 | `SurvivalEventSequence` | `area_id, help_user_id, cam_mode, del_item, last_area` |
| POST | `request_survival_reward.php` | 玩法扩展 | — | — |
| POST | `request_survival_stage.php` | 玩法扩展 | — | — |
| POST | `request_survival_user_update.php` | 玩法扩展 | — | `survival_id, difficulty, times, stage_num` |
| POST | `request_syn_cam.php` | 玩法扩展 | — | — |
| POST | `request_synth.php` | 原有路由 | `SynthesisResponse` | `synth_json` |
| POST | `request_teaminfo.php` | 好友模拟 | `TeamInfoResponse` | `tgt_user_id` |
| GET | `request_temporary_credential.php` | 原有路由 | — | — |
| POST | `request_title_param.php` | 原有路由 | — | `vc` |
| POST | `request_token_credential.php` | 原有路由 | — | — |
| POST | `request_tough_enemy.php` | 玩法模拟 | `ToughEnemyParam` | — |
| POST | `request_tough_enemy_event_start.php` | 玩法扩展 | `ToughEnemyEventSequence` | `area_id, help_user_id, cam_mode, attack_rate, em_tough_enemy_id, em_difficulty` |
| POST | `request_tough_enemy_ready.php` | 玩法扩展 | `ToughEnemyReady` | `tough_enemy_id, difficulty, area_id` |
| POST | `request_tough_enemy_useBp.php` | 玩法扩展 | — | `useBp` |
| POST | `request_tough_enemy_user_update.php` | 玩法扩展 | — | `tough_enemy_id, difficulty, damage, medal_log10, medal_boost_rate` |
| POST | `request_tutorial_clear.php` | 原有路由 | — | — |
| POST | `request_tutorial_init_chara_id.php` | 原有路由 | `TutorialInitCharaIdResponse` | `select_chara_no` |
| POST | `request_tutorial_progress.php` | 原有路由 | `TutorialProgressResponse` | — |
| POST | `request_tutorial_progress_update.php` | 原有路由 | — | `progress` |
| POST | `request_unlock_keybattle.php` | 玩法扩展 | `INetUnlockKeyBattle.ResponseParam` | `val00` |
| POST | `request_update_favorites_user_stock.php` | 已开放 | — | `chara_list, isStorageRoom` |
| POST | `request_update_mobaname.php` | 原有路由 | — | — |
| POST | `request_update_money.php` | 已开放 | `GetMoneyResponse` | — |
| POST | `request_update_newflag_user_stock.php` | 已开放 | — | `chara_list, isStorageRoom` |
| POST | `request_update_tutorial_topics.php` | 已开放 | — | `saw_tutorial_topics` |
| POST | `request_useBp.php` | 原有路由 | — | — |
| POST | `request_useStamina.php` | 训练模拟 | — | `area_id, user_id, cam_mode, use_stamina` |
| POST | `request_use_bp_awake_event.php` | 玩法扩展 | — | — |
| POST | `request_use_bp_quest.php` | 玩法模拟 | `QuestUseBattlePointResponse` | `helper_id, help_chara_id, help_chara_awake` |
| POST | `request_use_bp_sugoroku.php` | 玩法模拟 | — | — |
| POST | `request_use_item.php` | 玩法扩展 | — | `item_id, num` |
| POST | `request_user_account_delete.php` | 申请或撤销删号 | — | `is_delete_cancel` |
| POST | `request_user_account_delete_check.php` | 原有路由 | `UserAccountDeleteCheckResponse` | — |
| POST | `request_user_item.php` | 原有路由 | — | — |
| POST | `request_user_stock_chara_setting_get.php` | 原有路由 | `UserStockCharaSettingGetResponse` | `em_id, serial_no` |
| POST | `request_user_stock_chara_setting_update.php` | 原有路由 | — | `em_id, auto_sell, auto_awake` |
