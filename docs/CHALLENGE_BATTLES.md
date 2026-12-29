# 妖魔討伐、強敵戦、生き残り戦与首领招募

本页适用于用户提供的 Android 6.3.0。下列地址为 libil2cpp.so 的 RVA，字段名保留 dump.cs 的拼法。原客户端能确认请求顺序与数据类型。未找到同版原服排期、掉率表和完整奖励曲线，按本轮授权先采用下述推断值，供新库游玩。

## 妖魔討伐

[官方玩法说明](https://www.racjin.co.jp/pazani/howto/index.html)确认多人合作讨伐。客户端 MyPageRaidTop、MyPageRaidList、MyPageRaidConfirmation、MyPageRaidHelper、MyPageDirector、GamePuzzle、MyPageRaidResult 与 MyPageRaidHistory 分别读取首页、分页、准备及求援、助战、序列、斗志确认、伤害结算及历史。GameDirector 0x78D6C0、0x78E0D4 与 0x78F830 对单个敌人的 em_race 同 1 比较，再决定是否走首领路线。GamePuzzle 0x524170 走 useBp。

沿用[原有项目规则](V63000_ROUTES.md)的一小时、每级 500 体力上限 50000、斗志 1/2/3 对应倍率 1/2.5/4，在公开武将中生成战斗副本，用 em_race=2 区分妖魔。列表每页十只。只有发现者可发出求援，审批好友方可加入。开战按 uid、finder_id、lv 校验，序列扣斗志，重发序列及 useBp 不重扣。教程继续走专用入口。

按[项目暂定的发放规则](RAID_COOP.md#项目暂定的发放规则)，每次正伤害上报给个人両和经验。血量首次归零后，全体有效贡献者在同一事务中获得各自的周榜积分、等额幻玉和里程碑奖励。有贡献的发现者另加 10 点。逃跑不发讨伐点。

## 強敵戦

### 击杀后的战果与任务上报

Android 6.3.0 的 MyPageToughEnemyStart_methods.txt 第 52–73 行将返回的 m_area_param 放入关卡列表。GameDirector 在 0x78ED70–0x78EDB0 将选中 AreaParameter.area_id 写入 GlobalWork.m_areaId，MyPageResult 在 0x5EB858–0x5EB85C 读回此值作为 battleClr.area_id。强敌在 0x78E034–0x78E074 归入首领类型 3。通关后 StageClear 在 0x78FFC4 标记有战果，0x78FFF0–0x790004 仅将类型 2 标记为妖魔。

MyPageDirector 在 0x5C9368–0x5C93CC 先发 127 伤害上报，0x5C9184–0x5C91B8 按上述标记选择普通战果页 15。MyPageResult 在 0x5F09FC 发送 024（b_survival、b_sugoroku 均为 0），随后在 0x5EFC64 发送 026。原有 127 发奖时点不变。击杀时同一事务保存实际両、经验、等级、体力和斗志、累计击杀数及非普通合战任务回执。024 只读本场战果，026 复用活动回执，不给第二份奖励。未击杀没有通关战果。

[强敌签名回归](../tests/test_challenge_live.py)覆盖残血后再次出战、区域错配、模式错配、战果重读及任务冲突。网页和 W07 问卷未明确任务奖励，沿用项目现有活动处理。

[2024 年玩家记录](https://note.com/4ramak1/n/n3738307aaa79)记有四档难度及对应 200、1000、8000、16000 个强敌幻玉。活动采用已有伊達政宗 156，未确认为报道中的「極」形态。初、中、上、超级体力暂定 500、1500、4000、8000。随难度分别独立保存剩余体力和击杀数。以服务端配置结算击杀奖励，原请求 medal_log10、medal_boost_rate 不决定发放量。强敌幻玉写库存 19，击杀另按项目战斗奖励曲线给钱和经验。

MyPageToughEnemyTop 0x69EB88 按 em_difficulty 查找 em_area_id。0x6994E8 请求准备，0x69C53C 创建战斗序列，attack_rate 只接受本次列出的倍率。GameDirector 0x78E034 进入强敌分支。GamePuzzle 0x524ED0 再发 useBp 确认所选点数并扣费。MyPageDirector 0x5C93CC 发送 Int64 伤害，只有已扣费的当前场次可受理。相同结算重发不增加掉落。

## 生き残り戦

MyPageSurvivalTop 0x64FE54 取 em_need_morale 和 stage_data[0]，0x64D5FC 首战发送 del_item=1、last_area=0。GameDirector 0x78FDC8 续战发送 del_item=0，0x7A7BE0 比较关卡下标和长度减一来确定 last_area。GamePuzzle 0x523318 发送本关 area_index 和 reward_id。CGameSurvivalContinue 0x53E960–0x53EB34 以当前完成周数和区域下标加一查找奖励，em_item_type=3 且 em_id=9 为両。MyPageResult.updateItem 0x5F2410–0x5F27F4 把 m_area_reward 加一显示。最终列表使用原拼写 survivla_get_item。0x5F1820–0x5F1840 将末关完成后的 times 加一，stage_num 归零。

目前由炎、氷、嵐足轻组成三关，首战扣 3 士气，续战与 useStamina 确认不重扣。三关依次记录 50、55、60 両，全通或主动撤退时统一发放，过期及主动重开按[已完成关卡补发](SURVIVAL_EXIT.md)，末关另发铜钥匙和小型说服道具。结算以 10 经验为基础，应用首战队伍及[助战收益倍率](HELPER_REWARDS.md#独立活动)，并显示已取得奖励。每次完成后可重新挑战。原版仅发现 survival_stage 和 survival_reward 的 URL、回调枚举和数据类型，未发现单独请求入口，因此提供与顶层活动一致的 SurvivalStage、SurvivalReward 只读视图。

强敌和生存活动各用 ID 1，生存横幅与加护横幅按项目 UTC 周期显示，结束时自动进入下一期。每场允许恢复 24 小时，生存续关继承第一关时间。过期无法续战或领未发奖励，之前已入账的奖励和有效伤害保留。MyPageSurvivalHelper 0x64D1F4、MyPageToughEnemyHelper 0x69C0E8 均取普通助战列表。暂按强敌击杀和生存战果结算各签发一次原 066 资格，含[生存战中途退出](SURVIVAL_EXIT.md)，沿用[编队与助战规则](FORMATION_LIVE.md)。

## 钥匙合战和首领捕获

[2024 年すごろく玩家记录](https://note.com/4ramak1/n/nafc99a29647f)可确认銅ダルマの鍵存在。MyPageBattle 0x5B86BC–0x5B89D0 的 used_key_type=1 读取道具 25，0x5B8694 以 stage_id 发 val00。INetUnlockKeyBattle 0x6CB3B8 判 iResultNo 为零时解锁成功。暂定活动 632 用一把钥匙开 30 分钟，重复请求不消耗。关卡 63201 可重复花 2 士气挑战三支足轻，胜利发三名对应武将、150 両和 25 经验。开打扣费后过期仍可结算。

[银钥匙狸狩](SILVER_BATTLE.md)可用一把銀ダルマの鍵开启 60 分钟，重复挑战 25 或 35 士气关，获得强化猫和觉醒用狸。金钥匙开[加护花道](GRACE_ROAD.md)。

普通区域 2026、2056、2061 的末波首领分别为 142、149、156。只有当前首领卡池可抽取该目标才下发 BossGetInfo.get_flag。第一次挑战暂定必出现，重玩 20%，使用队伍的首领获取加成。预览和未付费重取序列保留抽选，真正完成付费战斗才保存 battle.capture。MyPageBossGet 在 0x5BDAAC 请求抽取面板，抽取及首次免费规则见[服务端说明](SERVER.md)。

INetReqBossGetPersuasion 0x6BB78C 发送 itemNo、charId、charLv，读取 success。未找到 v63000 直接调用这个构造函数的界面入口。暂按说服物品 5、6、7 的成功率分别为 25%、50%、100%，仅可尝试最近一次付费普通通关捕获的首领，验证武将 ID、等级、卡池和库存容量。道具扣除、资格消费及成功时发放库存实例在同一事务内。

## 验证边界

Android 6.3.0 的 MyPageSurvivalHelper 和 MyPageToughEnemyHelper 选定助战后写入 m_userFriendId，两种 Start 分别在 0x64D5FC、0x69C53C 使用该 ID。生存战首战直接扣士气，强敌战随后在 0x524ED0 确认斗志。读档按原返回键检查，强敌战结算走伤害上报，生存战先确认本关奖励再决定是否结算退出。

隔离 MySQL 双账号签名请求复现了互借助战开战时的无响应。独立出战同样可能在创建战斗记录、校验扣费前阵容及首次写入强敌击杀数时交叉加锁。当前单进程服务在取连接前串行处理两类活动开战、强敌扣斗志和强敌伤害结算，进入开战事务后按账号顺序锁定参与存档。查看难度、领奖、读档和实际游玩均不持有该串行锁。此项为本项目的并发处理方式。问卷 W07、W08 提到中断恢复和强敌残血，未确认重复退出对奖励的具体影响，本次未改动该部分规则。

见 [test_raid_live.py](../tests/test_raid_live.py)、[test_challenge_live.py](../tests/test_challenge_live.py) 及 [test_campaign_protocol.py](../tests/test_campaign_protocol.py)。测试使用隔离 MySQL、服务端签名入口和库存断言。未操作客户端。战斗伤害仍由原客户端上报，服务端封顶扣血并核对付费和前后状态，未重演每一步棋盘。原请求不带战斗键的场合，服务器只能根据当前场次和最后一次收据处理重试。

## 生存战士气确认与战果上报

Android 6.3.0 的 MyPageSurvivalStart 选择菜单类型 3，置活动标志并保存所选课程。首关 survival_event_start 使用 stage_data 中的关卡号。GamePuzzle.Update 在 0x524798–0x5247AC 取该课程的 em_need_morale，0x524810–0x524844 调 INetReqUseStamina，传 area_id=-1、数字用户 ID、cam_mode=true、use_stamina=em_need_morale。NetworkManager.RequestUseStamina 写出这些字段。正关卡号配 use_stamina=-1 来自另一分支 0x525130–0x525144，不能拿来验证生存战。

确认时只读本人仍有效且未结算的生存战，按活动页同一配置核对消耗。重复确认不扣费。首关扣 3 士气沿用项目配置。[原服合战介绍](https://app.famitsu.com/20130213_128457/)和玩家问卷均不足以确认生存战的具体费用与扣款时点。

MyPageResult.survivalUserUpdate 在 0x5F17A4–0x5F1840 按难度读取课程原通关次数。当前区域索引加一仍小于 em_stage_num 时，times 不变、stage_num 为该索引加一。末关完成后 times 加一、stage_num 归零。服务端以已结算进度核对，不依赖客户端上报来增发战果。

## 战斗副本的固定生命

Android 6.3.0 的 GameDirector_methods.txt 第 919 行从敌方战斗槽调用 getHp。ARM64 BattleSlot.getHp 在 0x6D7904–0x6D7960 从 em_hpmini 和 em_hpplus 取基础值与附加值，再加上 `trunc((min(9999, lv + em_lvbalance) - 1) * em_hprate)`。即使 em_hpmax 与 em_hpmini 相等，成长仍生效。[上轮协战](RAID_COOP.md)的原始截图 artifacts/duo19/A3board.png 在 3 级开战时显示 1500/1502。

妖魔、强敌开战时用 hp 传入完整生命、hp_now 传入剩余值。生存战只传入本关完整生命。battles.build 只对战斗副本置零生命成长，保留现有攻击、防御、敌人等级及玩家武将数值。双六、觉醒、探索和物语调用该函数时均为 1 级。普通合战和曜日活动另走 normal_battles.sequence，沿用[各自的成长设置](NORMAL_CAMPAIGN.md)。[签名回归](../tests/test_event_health.py)核对三档出现偏差的实际值。数值依据现有项目配置，原服攻略与玩家问卷均未规定这些生命值。

### 强敌与妖魔再战

Android 6.3.0 ARM64 GameDirector.SetGameBattleData 在 0x78D574 调用 BattleSlot.getHp，在 0x78D7C8 读取 em_hpnow，0x78D7F8–0x78D7FC 分开保存当前生命与上限。再战时 em_hpmini 和 em_hpmax 对应准备页的 m_hpMax（妖魔为 hpMax），em_hpnow 对应 m_hp（妖魔为 hp）。只改 em_hpmax 无法改变血条分母。

6.3.0 桥接包隔离档，单人强敌超級 63004。修正前首战上报 73，再战准备页为 7927/8000，开战错误显示 7927/7927。修正后从满血重新验证，首战上报 158，第二场显示 7842/8000，未造成新伤害时上报 0，服务端仍为 7842。两次 tough_enemy_useBp 各扣 1，未增加击杀数和强敌幻玉。战败直接走 tough_enemy_user_update。见 artifacts/duo19 下 B77againBoard、B78retry、server78d.log 及[妖魔再战](RAID_COOP.md)。

## 曜日初级与生存战实测

6.3.0 桥接包、独立教学完成档。按[原服帮助](https://www.racjin.co.jp/pazani/help/c.html)周一为魔属性。问卷 03:29:57 提到属性素材掉落，本次单场结果不证明掉率。活动列表「曜日限定合戦　魔」选初級，实发 mypage_stage → mypage_area → battle_friend_list → chara_boost_data → mypage_battle_start → adv_part_data → battleSeq → battle_compo → user_item → chara_boost_data → useStamina。area_id 为 64001，battleSeq 的 help_user_id 为 -1，useStamina 同名字段为本人 2，不能复用为同一个助战对象。

四波结束后 battle_clr 的 btlclr_json 只含 area_id，另有 medal_boost_rate=1.0。随后 mission_update_battle_param、update_money、mypage。战果显示 100 両、20 经验、武将和两件素材，11000→11100 両，士气 20→18。确认后 mypage、support_bonus（myId=2，tgtId=-1，isFriend=true，point=0）、num_stock_chara。关闭说明及友情点窗口，回到活动列表。见 artifacts/duo19/server21.log、B21clear.png 和 B21return.png。

加载固定生命修正后，生存战第二、第三关分别显示 200/200 和 300/300，截图 B23second.png 和 B23third.png。本轮强敌和妖魔同一公式仅做签名回归。

## 本阵强敌入口及难度编号

6.3.0 的 MyPageHomeMenuTop 在 0x59F310 按 home_param.btn 的 iNo 取按钮。0x598684 的 5 对应 home_button_kyoteki，0x59F8B0 绑定 ToughEnemy，0x5A5B3C 进入强敌主页。0x59F408 把 szLable 代入 mypage_msg.txt 第 793 行「{0}まで」。据用户确认，完成教学且强敌可用时显示这一按钮，取生存战本周最后一天。日期只控制显示，周界不重置进度，不新增限时奖励。无需改动底栏的活动优先级。

旧实测 A24tough.png 首档标为中级，实发 difficulty=1、area_id=63001，只有 500 HP。MyPageToughEnemyTop 在 0x69D760 取 em_difficulty，0x69D768 加 1 索引图像，0x69D8B4 和 0x69D990 传给按钮时仍使用原值。按 0、1、2、3 返回初、中、上、超四档，内部等级、关卡号、奖励与存档键保留原序号。[原服玩家记录](https://note.com/4ramak1/n/n3738307aaa79)可核对四档选项，问卷 02:55:56 和 08:04:59 涉及续战，不能据此确定数值。

用 6.3.0 桥接测试包、临时 MySQL 教学完成账号复验。旧种子初次测试的妖魔出现 Character 9051。随后按正式服只读快照同步 7547 条身份与模型，重新建档。ID 9051、图鉴 6309、模型 9051 对应新・高橋彌七郎＋。72 条保留占位的记录均不在可玩候选内。下列复验截图位于 artifacts/duo19，日志为 server25.log。

- 本阵右上「強敵戦」→ 中級，tough_enemy_ready 和 tough_enemy_event_start 分别发送 difficulty=1 和 em_difficulty=1，关卡 63002。进入战斗后 tough_enemy_useBp。准备页 B25mid.png 和棋盘 B25start.png 均为 1500/1500。3 斗志上报 damage=1556，接着 battle_clr、任务、余额和主页刷新。B25result.png 显示 55 両、11 经验，确认友情点后 B25end.png 回到强敌主页。
- 妖魔在第 1、2 只分别生成后仅推进隔离服时钟各 3601 秒。第 3 只用 3 斗志开战，A25proper.png、A25real.png 均为 1500/1500。上报 4200，按有效 1500 计算，A25result.png 显示日文名、400 両、20 经验、发现 10 点及伤害 150 点。
- 同步前另测加护初级 65001 通关，重进显示中级（B24medium.png）。生存中级全通获得铜钥匙（B24keys.png），开门后进入 63201 三波，B24keyr3.png 显示 150 両、25 经验和三名足轻。限时内返回活动再入只重新读取关卡，没有第二次 unlock_keybattle（B24reenter.png、server24.log）。
