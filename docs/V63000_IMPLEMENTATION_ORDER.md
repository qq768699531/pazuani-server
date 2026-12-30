# v63000 接口实现顺序

进度见[签名接口审核清单](V63000_ROUTES.md)。本轮扩展任务与武将管理、非付费商城、讨伐、生存、强敌、觉醒、双六和探索。仍需核对原服完整活动表、关卡与配方。已开放只表示该路径存在可用分支。

## 如何使用

- [路由索引](V63000_ROUTES.md)共 189 条。当前开放 185 条签名 POST，其余 2 条关闭。前两条是 GET，其余 187 条为签名 POST。基础部分列出已开放的 45 条 POST。后续表保留原顺位，含 140 条已开放，035、151 保持关闭。原号沿用 6fb99a1 审核清单，001–005 已开放。
- 表内三位数字引用原号，表示建议先具备的能力。无编号的条件来自存档、资源、配置或已有接口。顺序按开发风险和复用关系安排，不能据此认定客户端必然按该顺序发请求。并列分支可以独立核实，遇到缺失数据可跳到不依赖它的条目。
- 客户端列给出 Android v63000 的请求定位，格式为类名和行号，文件在 `evidence/unity-recovery/cpp2il-recovery/types/Assembly-CSharp/method_dumps/<类名>_methods.txt`。仅定位 URL，未命中标为待查。具体调用、参数、回包、分支和状态须逐项复核。表内未注明已确认的条件均为工程分析或待查项。
- 当前开放范围取自 [signed_dispatch.py](../src/game/signed_dispatch.py)，存档和定义边界见[架构记录](ARCHITECTURE.md)。即使已有历史实现，也不能以模拟规则或空成功响应开放。基础组内按核对顺序排列，独立功能之间没有强制先后。

## 先解决的跨组依赖

| 联验范围 | 实施和开放条件 |
| --- | --- |
| 008 → 072 与 074 → 073 → 009 | [饭屋入口](../src/game/signed_player_routes.py)已开放首页、详情、喂食和退出。已联验[战斗编队](FORMATION_LIVE.md)的队长实例加成。 |
| 011、013、025 | [新教程](FIRST_PLAY.md)走 025 的模式 2。011 仅写 1，013 需已结算首战及剧情回执。028、108 走[讨伐线路](CHALLENGE_BATTLES.md)，不再参与新教程。 |
| 003、014–017、007 | 按脚本号查赠礼，按触发类型记回执。[首页待播](STORY_V63000.md#007-首页待播剧情)仅推送已配置且已解锁的 HOME。 |
| 004、005 → 069、070 | 从真实邮件验证附件入账。单领和批领共享已领取状态，避免重发。027 当前只读余额，不能代替入账。 |
| 003、018–026、066、006 | [默认合战](NORMAL_CAMPAIGN.md)按[场次](BATTLE_LIVE.md)扣费和结算。[掉落](BATTLE_DROPS.md)随序列确定，066 核验通关资格，006 按[被借用方入账记录](SUPPORT_NOTICE.md)消费通知。 |
| 031、034、038–043、047–050 | 从实际掉落核对[库存与寄存](STOCK_LIVE.md)、[养成和进化](GROWTH_LIVE.md)。配方须与当前武将和素材匹配。 |
| 006、066 → 075、077 | [友情抽取](FRIEND_DRAW_LIVE.md)与助战共享余额。核对开池、单抽与十连、免费次数和每日重置。 |
| 052、075、079、083 → 089–098 | 先做目录、持有权和非付费路径。付费分支按商品、普通抽取、阶梯、换装分别联验创建与确认。当前使用本服免费订单和防重，真实支付保持关闭。 |
| 103、115、119、124、132、146 | 各模式复用战斗记录、扣费与重试验证方法，单独核实活动消耗、战果和奖励。见[挑战与招募](CHALLENGE_BATTLES.md)、[觉醒和双六](BOARD_EVENTS.md)及[探索地图](QUEST_V63000.md)。 |

## 基础接口

### 版本、会话与账号

`request_app_version.php` → `request_temporary_credential.php` → `request_token_credential.php` → `request_root_flag_update.php` → `request_exec_asset_update.php` → `request_finish_asset_update.php` → `request_title_param.php` → `request_update_mobaname.php` → `request_user_account_delete_check.php` → `request_user_account_delete.php`

### 创档、教程读取与首页

`request_savedata_check.php` → `request_savedata_create.php` → `request_init_savedata.php` → `request_new_tutorial.php` → `request_tutorial_progress.php` → `request_mypage.php` → `request_home_param.php` → `request_option_get.php` → `request_remote_get.php` → `request_my_friend_data.php`

### 道具、邮件、库存与图鉴

`request_user_item.php` → `request_item_param.php` → `request_evo_item_stock.php` → `request_mail_num.php` → `request_mail_list.php` → `request_num_stock_chara.php` → `request_stock.php` → `request_equip_data.php` → `request_mypage_chara_stockchara.php` → `request_user_stock_chara_setting_get.php` → `request_dukan.php` → `request_chara_description.php` → `request_chara_status.php` → `request_chara_name_model_id_list.php`

### 首领召唤与订单

`request_boss_get_gacha_param.php` → `create_bill_boss_gacha.php` → `apply_bill_boss_gacha.php` → `request_boss_gacha.php`

### 已审核 001–005

`request_chara_boost_data.php` → `request_lvup_param.php` → `request_adv_part_data.php` → `request_loginbonus_itemget.php` → `request_gift_param_list.php`

### 顺位 1–4 已开放 008 首页、072 详情、074 退出与 073 喂食

`request_restaurant_home.php` → `request_restaurant.php` → `request_restaurant_give.php` → `request_restaurant_exit.php` 见[饭屋审核记录](RESTAURANT_HOME.md)。

## 后续接口的实施顺序

### 01 饭屋状态与战斗编队

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 5 | 009 | 已开放 · 战斗编队 `request_battle_compo.php` | 008 072 073 074 已存编队、统帅等级、饭屋加成，教程支援单独核对 | INetReqBattleCompo:9 |

### 02 教程与剧情播放

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 6 | 010 | 已开放 · 教程重播选将 `request_tutorial_init_chara_id.php` | 009 初选编号、重播队伍，不重复发放 | INetReqTutorialInitCharaId:9 |
| 7 | 012 | 已开放 · 教程提示更新 `request_update_tutorial_topics.php` | 已有教程提示位，确认跨设备合并 | INetReqUpdateTutorialTopics:9 |
| 8 | 011 | 已开放 · 教程进度更新 `request_tutorial_progress_update.php` | 010 教程检查点，防止直接越过完成条件 | INetReqTutorialProgressUpdate:9 |
| 9 | 014 | 已开放 · 剧情角色 `request_adv_part_chara_get.php` | 003 剧本角色、模型和名称映射 | INetReqAdvPartCharaGet:9 |
| 10 | 015 | 已开放 · 剧情赠礼列表 `request_adv_part_present_item_list.php` | 003 按实际剧情号和脚本事件号查礼物 | INetReqAdvPartPresentItemList:9 |
| 11 | 016 | 已开放 · 领取剧情赠礼 `request_adv_part_present_item_user_add.php` | 015 有礼物的脚本须验证归属、容量与重复领取 | INetReqAdvPartPresentItemUserAdd:9 |
| 12 | 017 | 已开放 · 记录剧情播放 `request_set_adv_part_play_flag.php` | 003 014 015 校验触发类型和解锁，含礼物脚本联验 016 | INetReqSetAdvPartPlayFlag:9 |
| 13 | 028 | 已开放 · 消耗战斗点 `request_useBp.php` | 103 讨伐已扣斗志确认，重试不重复扣点。新教程跳过，见[核对记录](FIRST_PLAY.md) | INetReqUseBp:9 |
| 14 | 026 | 已开放 · 上报战斗任务 `request_mission_update_battle_param.php` | 新教程跳过此请求，见[核对记录](FIRST_PLAY.md) | INetReqMissionUpdateBattleParam:9 |
| 15 | 108 | 已开放 · 讨伐结算 `request_bigboss_result.php` | 103 伤害、剩余血量与结算回执。新教程跳过，见[核对记录](FIRST_PLAY.md) | INetReqBigBossResult:9 |
| 16 | 013 | 已开放 · 完成教程 `request_tutorial_clear.php` | 017 025 核实教程完成条件与重试，联验已开放的登录奖励 | INetReqTutorialClear:9 |
| 17 | 007 | 已开放 · 首页待播剧情 `request_adv_part_all_user_stock_home.php` | 013 017 仅推送已解锁且未收到 HOME 回执的剧情 | INetReqAdvPartAllUserStockHome:9 |

### 03 邮件、余额与设置

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 18 | 027 | 已开放 · 更新货币 `request_update_money.php` | 存档钱包，核实余额读取和客户端刷新 | INetReqMoney:9 |
| 19 | 069 | 已开放 · 打开邮件 `request_mail_open.php` | 027 邮件归属、有效期、附件容量和已领凭据 | INetReqMailOpen:9 |
| 20 | 070 | 已开放 · 批量打开邮件 `request_mail_all_open.php` | 069 批量领取的部分失败规则及与单领并发 | INetReqMailAllOpen:9 |
| 21 | 067 | 已开放 · 选项更新 `request_option_set.php` | 选项读取与写入字段对照 | INetReqOptionSet:9 |
| 22 | 068 | 已开放 · 通知设置 `request_remote_set.php` | 通知偏好与可写范围 | INetReqRemoteSet:9 |
| 23 | 071 | 已开放 · 使用道具 `request_use_item.php` | 道具库存、作用目标、效果与消耗原子性 | INetReqUseItem:19 |

### 04 武将管理与仓库

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 24 | 030 | 已开放 · 武将参数 `request_CharaParameter.php` | 武将定义、属性公式和等级边界 | 待查 |
| 25 | 031 | 已开放 · 武将页 `request_mypage_chara.php` | 030 当前库存、队伍与容量 | INetReqvMyPageChara:9 |
| 26 | 036 | 已开放 · 收藏 `request_update_favorites_user_stock.php` | 031 按实例收藏，后续消耗检查 | INetUpdateFavoritesUserStock:9 |
| 27 | 037 | 已开放 · 已读标记 `request_update_newflag_user_stock.php` | 031 按实例清除新标记 | INetReqUpdateCharaNewFlag:9 |
| 28 | 033 | 已开放 · 单武将设置 `request_user_stock_chara_setting_update.php` | 031 对照设置读取，先明确自动出售和觉醒的生效点 | INetReqUserStockCharaSettingUpdate:9 |
| 29 | 032 | 已开放 · 保存编队 `request_equip.php` | 009 031 编队归属、空槽和队长校验 | INetSetEquip:9 |
| 30 | 038 | 已开放 · 寄存列表 `request_mypage_chara_storage_room_chara.php` | 031 仓库容量与寄存状态 | INetReqMyPageCharaStorageRoomChara:9 |
| 31 | 040 | 已开放 · 寄存武将 `request_send_chara_storage_room.php` | 032 038 保护编队和初始实例 | INetReqCharaSendStorageRoom:9 |
| 32 | 039 | 已开放 · 取回武将 `request_return_chara_wating_room.php` | 038 040 取回容量和重复取回 | INetReqCharaReturnWatingRoom:9 |
| 33 | 034 | 已开放 · 出售武将 `request_stock_sell.php` | 027 032 036 038 保护实例、核价、保留历史发现 | INetReqCharaSell:9 |
| 34 | 050 | 已开放 · 出售进化材料 `request_sell_evo_item.php` | 027 进化材料库存与售价 | INetReqSellEvoItem:9 |
| 35 | 035 | 武将追加待核 `request_stock_add.php` | 031 MyPageChara:249 与 MyPageCharaEvolution:71 可见固定参数 381、13，须核实调用可达性与授权来源，禁止直接发卡 | INetReqGetChara:9 |
| 36 | 051 | 已开放 · 换装列表 `request_chara_costume_list.php` | 031 外观资源、适用形态和持有权 | INetReqCharaCostumeList:9 |
| 37 | 052 | 已开放 · 换装 `request_costume_change.php` | 051 只使用已有权益，付费另验 | INetReqCostumeChange:9 |
| 38 | 053 | 已开放 · 取消换装 `request_costume_change_cancel.php` | 052 恢复原外观并核对模型索引 | INetReqCostumeChangeCancel:9 |

### 05 好友与助战候选

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 39 | 055 | 已开放 · 好友列表 `request_stock_friend.php` | 既有好友关系和申请记录 | INetReqFriend:9 |
| 40 | 054 | 已开放 · 好友首页 `request_friend_top.php` | 055 首页汇总与列表一致 | INetReqFriendTop:9 |
| 41 | 061 | 已开放 · 查看好友 `request_check_friend.php` | 055 身份、可见范围与申请状态 | INetReqFriendChk:9 |
| 42 | 062 | 已开放 · 查看队伍 `request_teaminfo.php` | 061 032 对方当前可借队伍 | INetReqTeamInfo:9 |
| 43 | 057 | 已开放 · 待处理申请 `request_friend_pending.php` | 055 区分发出与收到的申请 | INetReqFriendPending:9 |
| 44 | 056 | 已开放 · 提交好友申请 `request_request_friend.php` | 057 061 拒绝自申请和重复申请 | INetReqFriendRequest:20 |
| 45 | 058 | 已开放 · 撤销申请 `request_friend_pending_delete.php` | 056 撤回与审批并发 | INetReqFriendPendingDelete:9 |
| 46 | 059 | 已开放 · 审批申请 `request_approval_friend.php` | 056 双方名额和关系原子更新 | INetReqFriendApproval:20 |
| 47 | 060 | 已开放 · 删除好友 `request_delete_friend.php` | 059 双向解除与既有借用记录 | INetReqFriendDelete:20 |
| 48 | 063 | 已开放 · 邀请码 `request_invite_code.php` | 存档与持久数字身份映射 | 待查 |
| 49 | 064 | 已开放 · 邀请码校验 `request_invitecode_check.php` | 063 校验邀请码，不推定邀请奖励 | INetChkInviteCode:9 |
| 50 | 021 | 已开放 · 助战列表 `request_battle_friend_list.php` | 055 062 候选资格、陌生人规则及队长快照 | INetReqBattleFriendList:9 |

### 06 关卡、普通战与助战结算

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 51 | 018 | 已开放 · 关卡列表 `request_mypage_stage.php` | 003 013 017 排期、解锁和回执 | INetReqMyPageStage:9 |
| 52 | 019 | 已开放 · 区域列表 `request_mypage_area.php` | 018 区域配置、消耗与完成条件 | INetReqMyPageArea:9 |
| 53 | 029 | 已开放 · 钥匙战解锁 `request_unlock_keybattle.php` | 019 120 核对钥匙库存、解锁时段和重复消费 | INetUnlockKeyBattle:79 |
| 54 | 020 | 已开放 · 战斗预览 `request_mypage_battle_start.php` | 009 019 021 预览敌人与助战，预览不登记发现 | INetReqMyPageBattleStart:21 |
| 55 | 022 | 已开放 · 消耗体力 `request_useStamina.php` | 020 023 复查掉落空间，单场扣士气与免耗条件 | NetworkManager:398 |
| 56 | 023 | 已开放 · 战斗序列 `request_battleSeq.php` | 020 生成战斗实例、掉落和助战快照，供 022 确认 | NetworkManager:366 |
| 57 | 024 | 已开放 · 战斗返回检查 `request_battle_return_check.php` | 023 中断恢复、已结算和失效状态 | INetReqBattleReturnCheck:9 |
| 58 | 025 | 已开放 · 战斗结算 `request_battle_clr.php` | 023 024 胜负、收益、发现与重复结算，联验 026 | INetReqBattleClr:9 |
| 59 | 066 | 已开放 · 助战奖励 `request_support_bonus.php` | 021 025 核实真实借用关系与奖励来源，双方入账去重 | INetReqSupportBonus:9 |
| 60 | 006 | 已开放 · 助战通知 `request_support_notice.php` | 066 被借用方已入账批次，通知只消费一次 | INetReqSupportNotice:9 |

### 07 任务

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 61 | 099 | 已开放 · 任务列表 `request_mission.php` | 任务表、周期、领取状态 | INetReqMission:9 |
| 62 | 101 | 已开放 · 更新任务元素 `request_mission_element_data_update.php` | 099 026 025 战斗及其他事件的可信计数来源 | INetReqMissionElementDataUpdate:9 |
| 63 | 102 | 已开放 · 更新玩家任务 `request_mission_userdata_update.php` | 101 玩家进度、完成与领奖边界 | INetReqMissionUserDataUpdate:9 |
| 64 | 100 | 已开放 · 取消任务页 `request_mission_cancel_sheet.php` | 099 102 取消范围、已完成项及重入 | INetReqMissionCancelSheet:9 |

### 08 养成

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 65 | 046 | 已开放 · 合成活动 `request_syn_cam.php` | 合成活动时间与倍率来源 | 待查 |
| 66 | 041 | 已开放 · 强化合成 `request_synth.php` | 002 030 032 036 强化素材、经验封顶和费用 | INetReqCharaSynthesis:9 |
| 67 | 042 | 已开放 · 觉醒合成 `request_awake_synth.php` | 041 觉醒条件、目标实例与消耗 | INetReqAwakeSynthesis:9 |
| 68 | 045 | 已开放 · 宝珠合成 `request_grace_hoju_synthesis.php` | 进化材料和宝珠配方 | INetReqGraceHojuSynthesis:9 |
| 69 | 043 | 已开放 · 加护合成 `request_grace_synth.php` | 041 已有槽位、加护素材及合成结果 | INetReqGraceSynthesis:9 |
| 70 | 044 | 已开放 · 装备加护 `request_grace_equip.php` | 043 装备归属与替换 | INetReqGraceEquip:9 |
| 71 | 047 | 已开放 · 进化候选 `request_evo_chara.php` | 030 进化关系与可用材料 | INetGetEvoChara:9 |
| 72 | 048 | 已开放 · 进化对象 `request_evo_chara_id.php` | 047 目标形态、实例资格 | INetGetEvoCharaParam:9 |
| 73 | 049 | 已开放 · 进化组合 `request_evo_compo.php` | 048 032 036 进化配方、材料和结果入库 | INetEvoCompo:9 |

### 09 抽取、商品与兑换

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 74 | 075 | 已开放 · 抽取参数二 `request_gacha_param2.php` | 正式池配置、展示形态，去除测试默认值依赖 | INetReqGachaParam2:9 |
| 75 | 076 | 已开放 · 抽取参数 `request_gacha_param.php` | 核实与 075 的版本和入口差异 | INetReqGachaParam:9 |
| 76 | 077 | 已开放 · 友情抽取 `request_friend_gacha.php` | 075 031 友情点、免费次数、权重与入库 | NetworkManager:1268 |
| 77 | 078 | 已开放 · 活动抽取 `request_campaign_gacha.php` | 075 031 原包卷轴、神符和本期强敌幻玉 | INetReqCampaignGacha:9 |
| 78 | 081 | 已开放 · 重置箱池 `request_box_gacha_reset.php` | 078 重置条件与轮次隔离 | INetBoxGachaReset:83 |
| 79 | 080 | 已开放 · 阶梯选择 `request_get_select_stepup_gacha.php` | 075 阶梯选择、实际池和轮次 | INetReqGetSelectStepUpGacha:9 |
| 80 | 079 | 已开放 · 阶梯抽取 `request_stepup_gacha.php` | 080 券抽消耗、轮次推进与结果凭据 | 待查 |
| 81 | 082 | 已开放 · 首领招募 `request_boss_get_persuasion.php` | 025 目标关联通关记录，核对物品与单次招募资格 | INetReqBossGetPersuasion:9 |
| 82 | 083 | 已开放 · 商店商品 `request_shop_item.php` | 商品目录、价格与销售期 | 待查 |
| 83 | 084 | 已开放 · 福袋列表 `request_shop_lucky_bag.php` | 083 福袋销售条件和限购 | INetReqSengokuLuckyBag:9 |
| 84 | 085 | 已开放 · 福袋内容 `request_shop_lucky_bag_contents.php` | 084 内容与发放定义一致 | INetReqSengokuLuckyBagContents:9 |
| 85 | 086 | 已开放 · 魂玉兑换列表 `request_exchange_anitama.php` | 027 魂玉兑换目录与限额 | INetReqExchangeAnitama:9 |
| 86 | 087 | 已开放 · 兑换武将详情 `request_exchange_anitama_chara_status.php` | 086 030 兑换形态详情 | INetReqExchangeAnitamaCharaStatus:9 |
| 87 | 088 | 已开放 · 执行兑换 `request_exchange_anitama_execute.php` | 086 087 031 扣款、限额和入库同事务 | INetReqExchangeAnitamaExecute:9 |

### 10 讨伐

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 88 | 109 | 已开放 · 讨伐首页 `request_bigboss_top.php` | 025 讨伐排期、参与者与首领状态 | INetReqBigBossTop:9 |
| 89 | 106 | 已开放 · 讨伐列表 `request_bigboss_list.php` | 109 可参与战斗和时限 | INetReqBigBossList:19 |
| 90 | 107 | 已开放 · 讨伐准备 `request_bigboss_ready.php` | 106 021 参战资格、助战和目标快照 | INetReqBigBossReady:9 |
| 91 | 103 | 已开放 · 讨伐战斗序列 `request_bigboss_battleSeq.php` | 107 028 战斗序列，联验 108 的共享血量与结算 | INetReqBigBossBattleSequence:9 |
| 92 | 104 | 已开放 · 讨伐求援 `request_bigboss_help.php` | 106 055 求援对象和频次 | INetReqBigBossHelp:9 |
| 93 | 105 | 已开放 · 讨伐历史 `request_bigboss_history.php` | 103 108 真实战绩与奖励记录 | INetReqBigBossHistory:19 |

### 11 觉醒、生存与强敌

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 94 | 110 | 已开放 · 觉醒活动 `request_awake_event.php` | 025 觉醒活动配置及开放期 | INetReqAwakeEvent:9 |
| 95 | 116 | 已开放 · 觉醒消耗战斗点 `request_use_bp_awake_event.php` | 115 或 114 开战后扣 1 斗志，重发不多扣 | INetReqAwakeEventUseBp:9 |
| 96 | 115 | 已开放 · 觉醒开战 `request_awake_event_start.php` | 110 普通区域和战斗快照 | INetReqAwakeEventStart:9 |
| 97 | 111 | 已开放 · 觉醒奖励 `request_awake_event_reward.php` | 042 当前持有和寄存的目标觉醒值，超过最高已领值才入账 | INetReqAwakeEventReward:9 |
| 98 | 112 | 已开放 · 特殊觉醒 `request_awake_event_special.php` | 110 特殊觉醒条件 | INetReqAwakeEventSpecial:9 |
| 99 | 114 | 已开放 · 特殊觉醒开战 `request_awake_event_special_start.php` | 112 核对特殊场区域与当前目标 | INetReqAwakeEventSpecialStart:9 |
| 100 | 113 | 已开放 · 特殊觉醒奖励 `request_awake_event_special_reward.php` | 042 114 校验当前特殊目标与切换条件 | INetReqAwakeEventSpecialReward:9 |
| 101 | 117 | 已开放 · 生存活动 `request_survival.php` | 025 生存活动、难度和次数 | INetReqSurvival:9 |
| 102 | 121 | 已开放 · 生存关卡 `request_survival_stage.php` | 117 核实关卡入口与有效区域 | 待查 |
| 103 | 119 | 已开放 · 生存开战 `request_survival_event_start.php` | 117 121 续战状态、道具与最后区域 | INetReqSurvivalEventStart:9 |
| 104 | 122 | 已开放 · 生存进度 `request_survival_user_update.php` | 119 进度、次数与场次关联 | INetReqSurvivalUserUpdate:9 |
| 105 | 118 | 已开放 · 生存区域结算 `request_survival_area_clear.php` | 122 区域完成、难度和奖励资格 | INetReqSurvivalAreaClear:9 |
| 106 | 120 | 已开放 · 生存奖励 `request_survival_reward.php` | 118 核实奖励入口与防重 | 待查 |
| 107 | 123 | 已开放 · 强敌活动 `request_tough_enemy.php` | 025 强敌配置、时段和挑战资格 | INetReqToughEnemy:9 |
| 108 | 125 | 已开放 · 强敌准备 `request_tough_enemy_ready.php` | 123 021 准备目标和助战 | INetReqToughEnemyReady:9 |
| 109 | 126 | 已开放 · 强敌消耗战斗点 `request_tough_enemy_useBp.php` | 125 单场 BP 校验 | INetReqToughEnemyUseBp:9 |
| 110 | 124 | 已开放 · 强敌开战 `request_tough_enemy_event_start.php` | 125 126 开战与战斗实例 | INetReqToughEnemyEventStart:9 |
| 111 | 127 | 已开放 · 强敌进度 `request_tough_enemy_user_update.php` | 124 可信战果与进度更新 | INetReqToughEnemyUserUpdate:9 |

### 12 探索

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 112 | 129 | 已开放 · 探索首页 `request_quest.php` | 025 探索配置与地图资源 | INetReqQuest:9 |
| 113 | 134 | 已开放 · 探索初始化 `request_quest_init.php` | 129 首次状态、重进和存档归属 | INetReqQuestInit:9 |
| 114 | 130 | 已开放 · 探索看板 `request_quest_board.php` | 129 以看板编号读取当前地图文案 | INetReqQuestBoard:9 |
| 115 | 131 | 已开放 · 探索充能 `request_quest_charge.php` | 129 预览本次补充步数 | INetReqQuestCharge:9 |
| 116 | 143 | 已开放 · 探索消耗战斗点 `request_use_bp_quest.php` | 131 一次有效预览消耗 1 斗志并增加步数 | INetReqQuestUseBp:9 |
| 117 | 138 | 已开放 · 探索移动 `request_quest_user_move.php` | 129 移动预览与返回时剩余步数 | INetReqQuestUserMove:9 |
| 118 | 139 | 已开放 · 探索进度 `request_quest_user_update.php` | 138 四邻域移动、旧坐标、对象领取及积分 | INetReqQuestUserUpdate:15 |
| 119 | 135 | 已开放 · 探索开门 `request_quest_open_door.php` | 129 邻格门与相应钥匙 | INetReqQuestOpenDoor:9 |
| 120 | 128 | 已开放 · 探索活动登记 `request_explorer_event_start.php` | 129 独立登记探索区域，不能代替遭遇资格 | INetReqExplorerEventStart:9 |
| 121 | 132 | 已开放 · 探索开战 `request_quest_event_start.php` | 139 位置与普通遭遇表匹配 | INetReqQuestEventStart:9 |
| 122 | 133 | 已开放 · 探索遭遇战 `request_quest_event_start_symbol_encount.php` | 139 核对当前位置和符号类型 | INetReqQuestEventStartSymbolEncount:9 |
| 123 | 142 | 已开放 · 探索遭遇状态 `request_quest_user_update_symbol_encount.php` | 133 同一场符号伤害回报 | INetReqQuestUserUpdateSymbolEncount:9 |
| 124 | 140 | 已开放 · 探索失败 `request_quest_user_update_for_lose.php` | 132 133 失败状态、重进和保留项 | INetReqQuestUserUpdateForLose:9 |
| 125 | 141 | 已开放 · 探索结算 `request_quest_user_update_for_result.php` | 025 132 或 133 胜利后登记剩余生命和积分 | INetReqQuestUserUpdateForResult:9 |
| 126 | 136 | 已开放 · 探索赠礼登记 `request_quest_user_add_present.php` | 139 055 赠礼对象、来源与额度 | INetReqQuestUserAddPresent:9 |
| 127 | 137 | 已开放 · 探索领取赠礼 `request_quest_user_get_present.php` | 136 归属、批量领取与重试 | INetReqQuestUserGetPresent:9 |

### 13 双六

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 128 | 144 | 已开放 · 双六首页 `request_sugoroku.php` | 025 021 正式棋盘、路线、格子与助战 | INetReqSugoroku:9 |
| 129 | 150 | 已开放 · 双六消耗战斗点 `request_use_bp_sugoroku.php` | 146 未结算的双六场次扣 1 斗志 | INetReqSugorokuUseBp:9 |
| 130 | 145 | 已开放 · 重新掷骰 `request_sugoroku_dice_throw_again.php` | 149 落在重掷格，重试读取同一结果 | INetReqSugorokuDiceThrowAgain:9 |
| 131 | 149 | 已开放 · 双六进度 `request_sugoroku_user_update.php` | 025 146 按已保存点数复算落点、剩余步数及过圈 | INetReqSugorokuUserUpdate:9 |
| 132 | 146 | 已开放 · 双六开战 `request_sugoroku_event_start.php` | 144 核对棋盘身份、区域与未完成投掷 | INetReqSugorokuEventStart:9 |
| 133 | 147 | 已开放 · 双六赠礼登记 `request_sugoroku_user_add_present.php` | 149 055 赠礼资格、额度与来源 | INetReqSugorokuUserAddPresent:9 |
| 134 | 148 | 已开放 · 双六领取赠礼 `request_sugoroku_user_get_present.php` | 147 按收件人校验领取凭据 | INetReqSugorokuUserGetPresent:9 |

### 14 交易和外部平台

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| 135 | 089 | 已开放 · 免费交付 · 创建道具订单 `create_bill_item.php` | 083 商品订单归属，福袋另验 085 | 待查 |
| 136 | 090 | 已开放 · 免费交付 · 确认道具订单 `apply_bill_item.php` | 089 有效交易凭据、数量与单次履约 | 待查 |
| 137 | 091 | 已开放 · 免费交付 · 确认道具订单（Unity） `apply_bill_item_unity.php` | 089 Unity 确认分支与 090 共享防重 | 待查 |
| 138 | 092 | 已开放 · 免费交付 · 创建抽取订单 `create_bill_gacha.php` | 075 真实池、数量和订单快照 | 待查 |
| 139 | 093 | 已开放 · 免费交付 · 确认抽取订单 `apply_bill_gacha.php` | 092 031 对账、抽取结果持久化与重放 | 待查 |
| 140 | 094 | 已开放 · 免费交付 · 创建阶梯订单 `create_bill_stepup_gacha.php` | 080 阶梯选择和下单轮次 | 待查 |
| 141 | 095 | 已开放 · 免费交付 · 确认阶梯订单 `apply_bill_stepup_gacha.php` | 094 079 确认时避免重复推进轮次 | 待查 |
| 142 | 096 | 已开放 · 免费交付 · 换装订单 `request_costume_change_bill.php` | 051 外观、实例和付款方式 | INetReqCostumeChangeBill:9 |
| 143 | 097 | 已开放 · 免费交付 · 确认换装订单 `request_costume_change_bill_apply.php` | 096 052 核验交易并发放权益 | 待查 |
| 144 | 098 | 已开放 · 免费交付 · 换装订单（Unity） `request_costume_change_bill_unity.php` | 096 Unity 分支与 097 共享防重 | 待查 |
| 145 | 065 | 已开放 · 平台邀请 `request_moba_req.php` | 063 持久化邀请码记录，不调用外部平台或直接建立好友 | INetReqAddInviteMobatomoList:9 |

### 15 保留关闭

| 顺位 | 原号 | 用途与接口 | 前置能力与验收重点 | 客户端 |
| ---: | --- | --- | --- | --- |
| — | 151 | 删除调试缓存 `request_debug_cache_delete.php` | 调试删除入口无玩家流程依赖，排除在发布计划外 | 待查 |
