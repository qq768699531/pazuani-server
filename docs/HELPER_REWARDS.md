# 合战的助战收益

在助战选择中借用带有「登用の達人」的队长，可以增加达摩掉落概率。可用的加护与觉醒技能也按借入实例计算。好友队伍里其他四个位置的武将不参与。单人出战不计助战增益。

## 证据和边界

- [2012 年玩家攻略](https://www.mobile01.com/topicdetail.php?f=676&t=3005028)建议玩家选择有达摩掉落能力的高等级队友刷猫，也提及选择有进化素材掉落能力的队长。关于登用能力的叠加记录见[普通合战掉落](BATTLE_DROPS.md#登用の達人)。资料年代早于 Android 6.3.0。
- 6.3.0 的 MyPageBattle.Update 在 0x5B8084 请求区域预览，在 0x5B85CC 请求助战名单。MyPageBattle_methods.txt 第 447–456 行按选中下标读取 drawList。0x5B7510 对非正 ID 清空助战武将。GameDirector_methods.txt 第 1750–1754 行读取 m_userFriendId 并创建战斗序列请求。NetworkManager_methods.txt 第 366–391 行传 area_id、help_user_id 与 cam_mode。详见[第六槽判定](FORMATION_LIVE.md#好友申请与助战候选)和[开战与掉落](BATTLE_DROPS.md#原版证据)。
- GameDirector.getAbilityParam（0x78BB74）读取参战武将的技能。战果请求没有独立的助战倍率。未找到原服完整的收益计算规则。沿用项目推定，助战采用与本人队伍相同的倍率和叠加方式。达摩按增量叠加，素材、总大将捕获、加护、両、经验各取最高倍率。只作用于关卡本身已有的奖励。

## 独立活动

[官方玩法页](https://www.racjin.co.jp/pazani/howto/index.html)确认多人讨伐，[玩家记录](https://note.com/4ramak1/n/n3738307aaa79)记录强敌幻玉分档。以下协议细节取自 6.3.0 的方法转储。助战对战斗両和经验的适用范围为项目推断。

- 讨伐的 MyPageRaidHelper 第 311–319 行写入所选好友 ID 和队长。INetReqBigBossBattleSequence 第 51–54 行发送 helper_id，MyPageRaidResult 第 873–878 行读回 ryo 和 exp。结算对有效伤害的基础両和经验应用开战倍率。伤害点、发现点、幻玉、积分里程和助战友情点均不因借将改变，讨伐没有普通战的友情点收据。
- 强敌战的 MyPageToughEnemyHelper 第 41–49 行设置借将，MyPageToughEnemyStart 第 118–122 行读取该 ID，INetReqToughEnemyEventStart 第 34–37 行发送 help_user_id。MyPageDirector 在 0x5C93CC 上报伤害。仅击杀时按开战倍率结算战斗奖励，保留各档既定的强敌幻玉数。
- 生存战的 MyPageSurvivalHelper 第 41–49 行设置借将，MyPageSurvivalStart 第 110–114 行读取 ID，INetReqSurvivalEventStart 第 33–36 行发送 help_user_id。GameDirector 第 2316–2328 行续关沿用同一 ID。CGameSurvivalContinue 第 908 行读取分关奖励。首关扣费时锁定全程收益倍率，只在终战结算一次统帅经验，不改变逐关预告的両和道具。
- [探索、觉醒和双六](BOARD_EVENTS.md)按开战时的借入队长计算经验和両。走格与补步另核对[探索助战](QUEST_ABILITIES.md#借入的探索武将)的武将编号和觉醒等级。
- 物语的推进与发奖依赖[剧情回执](STORY_V63000.md)。没有可放大的合战両和经验。助战不增加剧情礼物，不额外发放战果。

## 服务端验证

预览时尚未选择助战，因此只计算本队。首次生成普通战序列时核对好友或流浪人资格，按与 battle_compo 相同的规则读取出借账号当前队长。协议没有提交借将的武将序号，若对方恰好在两个请求之间换将，收益以取序列时为准。同一区域重试复用已生成的记录。之后对方更改编队不改变本场结果。助战积分仍按[单独的结算请求](SUPPORT_NOTICE.md)办理。

[双账号签名请求](../tests/test_helper_rewards.py)覆盖普通战和独立活动。

- 猫合战基础 50%，本队加 5% 得 52%，选择加 10% 的助战后得 57%。助战方另一个加 15% 的队员不应计入。固定同一组判定，旧实现只掉一只，修正后掉三只。检查对方换将、重发、改选和通关入库。
- 魔属性曜日初级的助战装备十段训练和十段武者修行，素材率从 75% 提升至 82%，经验从 20 提升至 22。相同判定下取得两件素材，下一场单人出战恢复为一件、20 经验。
- 借用十段武者修行后，讨伐击杀得到 22 经验，强敌初级击杀与生存终战各得 11 经验。核对换将、重发、累计经验和原有固定奖励。
