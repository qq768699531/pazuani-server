# 妖魔討伐、強敵戦、生き残り戦与首领招募

本页适用于用户提供的 Android 6.3.0。下列地址为 libil2cpp.so 的 RVA，字段名保留 dump.cs 的拼法。原客户端能确认请求顺序与数据类型。未找到同版原服排期、掉率表和完整奖励曲线，按本轮授权先采用下述推断值，供新库游玩。

## 妖魔討伐

[官方玩法说明](https://www.racjin.co.jp/pazani/howto/index.html)确认多人合作讨伐。客户端 MyPageRaidTop、MyPageRaidList、MyPageRaidConfirmation、MyPageRaidHelper、MyPageDirector、GamePuzzle、MyPageRaidResult 与 MyPageRaidHistory 分别读取首页、分页、准备及求援、助战、序列、斗志确认、伤害结算及历史。GameDirector 0x78D6C0、0x78E0D4 与 0x78F830 对单个敌人的 em_race 同 1 比较，再决定是否走首领路线。GamePuzzle 0x524170 走 useBp。

沿用[原有项目规则](V63000_ROUTES.md)的一小时、每级 500 体力上限 50000、斗志 1/2/3 对应倍率 1/2.5/4，在公开武将中生成战斗副本，用 em_race=2 区分妖魔。列表每页十只。只有发现者可发出求援，审批好友方可加入。开战按 uid、finder_id、lv 校验，序列扣斗志，重发序列及 useBp 不重扣。教程继续走专用入口。

每次命中的有效伤害封顶为剩余体力，每 10 向上取整为一点。发现者亲自击杀加 10 点，每过 50 点另给 100 両。击杀或非致命命中分别基础奖励 100 両与 20 经验、25 両与 5 经验。按周累计排名，暂按积分等量发幻玉，使用项目卡池材料 18。回包以最后一个结算收据重放，不重复发放。已逃跑的妖魔不发奖励。

## 強敵戦

[2024 年玩家记录](https://note.com/4ramak1/n/n3738307aaa79)记有四档难度及对应 200、1000、8000、16000 个强敌幻玉。活动采用已有伊達政宗 156，未确认为报道中的「極」形态。初、中、上、超级体力暂定 500、1500、4000、8000。随难度分别独立保存剩余体力和击杀数。以服务端配置结算击杀奖励，原请求 medal_log10、medal_boost_rate 不决定发放量。强敌幻玉写库存 19，击杀另按项目战斗奖励曲线给钱和经验。

MyPageToughEnemyTop 0x69EB88 按 em_difficulty 查找 em_area_id。0x6994E8 请求准备，0x69C53C 创建战斗序列，attack_rate 只接受本次列出的倍率。GameDirector 0x78E034 进入强敌分支。GamePuzzle 0x524ED0 再发 useBp 确认所选点数并扣费。MyPageDirector 0x5C93CC 发送 Int64 伤害，只有已扣费的当前场次可受理。相同结算重发不增加掉落。

## 生き残り戦

MyPageSurvivalTop 0x64FE54 取 em_need_morale 和 stage_data[0]，0x64D5FC 首战发送 del_item=1、last_area=0。GameDirector 0x78FDC8 续战发送 del_item=0，0x7A7BE0 比较关卡下标和长度减一来确定 last_area。GamePuzzle 0x523318 发送本关 area_index 和 reward_id。CGameSurvivalContinue 0x53E960–0x53EB34 以当前完成周数和区域下标加一查找奖励，em_item_type=3 且 em_id=9 为両。MyPageResult.updateItem 0x5F2410–0x5F27F4 把 m_area_reward 加一显示。最终列表使用原拼写 survivla_get_item。0x5F1820–0x5F1840 将末关完成后的 times 加一，stage_num 归零。

目前由炎、氷、嵐足轻组成三关，首战扣 3 士气，续战与 useStamina 确认不重扣。每关一次发放 50、55、60 両，末关另发铜钥匙和小型说服道具。结算以 10 经验为基础，应用首战队伍及[助战收益倍率](HELPER_REWARDS.md#独立活动)，并显示已取得奖励。每次完成后可重新挑战。原版仅发现 survival_stage 和 survival_reward 的 URL、回调枚举和数据类型，未发现单独请求入口，因此提供与顶层活动一致的 SurvivalStage、SurvivalReward 只读视图。

强敌和生存活动各用 ID 1，生存横幅与加护横幅按项目 UTC 周期显示，结束时自动进入下一期。每场允许恢复 24 小时，生存续关继承第一关时间。过期无法续战或领未发奖励，之前已入账的奖励和有效伤害保留。MyPageSurvivalHelper 0x64D1F4、MyPageToughEnemyHelper 0x69C0E8 均取普通助战列表。暂按强敌击杀和生存战果结算各签发一次原 066 资格，含[生存战中途退出](SURVIVAL_EXIT.md)，沿用[编队与助战规则](FORMATION_LIVE.md)。

## 钥匙合战和首领捕获

[2024 年すごろく玩家记录](https://note.com/4ramak1/n/nafc99a29647f)可确认銅ダルマの鍵存在。MyPageBattle 0x5B86BC–0x5B89D0 的 used_key_type=1 读取道具 25，0x5B8694 以 stage_id 发 val00。INetUnlockKeyBattle 0x6CB3B8 判 iResultNo 为零时解锁成功。暂定活动 632 用一把钥匙开 30 分钟，重复请求不消耗。关卡 63201 可重复花 2 士气挑战三支足轻，胜利发三名对应武将、150 両和 25 经验。开打扣费后过期仍可结算。

[银钥匙狸狩](SILVER_BATTLE.md)可用一把銀ダルマの鍵开启 60 分钟，重复挑战 25 或 35 士气关，获得强化猫和觉醒用狸。金钥匙开[加护花道](GRACE_ROAD.md)。

普通区域 2026、2056、2061 的末波首领分别为 142、149、156。只有当前首领卡池可抽取该目标才下发 BossGetInfo.get_flag。第一次挑战暂定必出现，重玩 20%，使用队伍的首领获取加成。预览和未付费重取序列保留抽选，真正完成付费战斗才保存 battle.capture。MyPageBossGet 在 0x5BDAAC 请求抽取面板，抽取及首次免费规则见[服务端说明](SERVER.md)。

INetReqBossGetPersuasion 0x6BB78C 发送 itemNo、charId、charLv，读取 success。未找到 v63000 直接调用这个构造函数的界面入口。暂按说服物品 5、6、7 的成功率分别为 25%、50%、100%，仅可尝试最近一次付费普通通关捕获的首领，验证武将 ID、等级、卡池和库存容量。道具扣除、资格消费及成功时发放库存实例在同一事务内。

## 验证边界

见 [test_raid_live.py](../tests/test_raid_live.py)、[test_challenge_live.py](../tests/test_challenge_live.py) 及 [test_campaign_protocol.py](../tests/test_campaign_protocol.py)。测试使用隔离 MySQL、服务端签名入口和库存断言。未操作客户端。战斗伤害仍由原客户端上报，服务端封顶扣血并核对付费和前后状态，未重演每一步棋盘。原请求不带战斗键的场合，服务器只能根据当前场次和最后一次收据处理重试。
