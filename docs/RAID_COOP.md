# 妖魔讨伐的好友协战结算

[官方玩法说明](https://www.racjin.co.jp/pazani/howto/index.html)确认妖魔讨伐支持多人合作。以下请求和显示顺序来自用户提供的 Android 6.3.0 客户端，活动数值沿用[讨伐设定](CHALLENGE_BATTLES.md)。

## 个人上报与整场讨伐

[2013 年《ファミ通App》实测](https://app.famitsu.com/20130213_128457/)记录了限时内再次出战、向好友求援、累计讨伐点和排名奖励。[2015 年 CC2 活动公告](https://www.cc2.co.jp/chu/?p=86)将击败活动妖魔与累计讨伐点关联。这些资料没有列出每位参与者的分配公式，也没有说明具体的数据库入账时点。

Android 6.3.0 的 MyPageDirector 在 0x5C8AC8–0x5C8B58 提交本次战斗 m_totalDamage，MyPageRaidResult_methods.txt 第 128–146 行优先复用已收到的响应。INetReqBigBossResult_methods.txt 第 23–46 行的业务参数只有 damage、medal_boost_rate。MyPageRaidResult.responseGetInit 在 0x6319AC–0x6319EC 将 findPoint 与 damagePoint 相加，显示在当前玩家的 beforeTotalPoint 之上。这里不能填入全队总分。mypage_msg.txt 第 619–632、674–685 行区分他人先击杀、个人履历和逃跑无讨伐点。未发现独立的全员领奖请求。

复核[安卓问卷](https://tally.so/r/xVZ2Er)时有 1 份完整提交、0 份部分提交。[T07–T11](V63000_PLAYER_QUESTIONS.md#L499) 未作答。A07 提到妖魔种类和等级可能影响积分、普通战后有钱币，没有妖魔伤害折算表或发奖时点。[早期玩家转述](V63000_PLAYER_FEEDBACK.md#L14)提到同一妖魔可能有多名击杀者，并可查看个人伤害。列表顺位、是否计入超出剩余生命的伤害、迟到者能否领额外奖励均未确认。A07 与早期转述有重合，不作独立交叉验证。

## 个人战果之后的任务上报

原版 6.3.0 的 MyPageRaidResult 在 0x6308EC 复用已收到的战果，若没有战果则在 0x63094C 构造 INetReqBigBossResult。两路都在 0x630970 构造 INetReqMissionUpdateBattleParam。MyPageRaidResult_methods.txt 第 252–272 行先检查任务请求结束，再检查战果请求。INetReqMissionUpdateBattleParam_methods.txt 第 24–123 行提交连锁、必杀技、击败数、六种消除次数和整数数组 defeat_enemy_array，未携带场次号。callback 直接返回 true，不读取正文。

原服攻略和上述问卷未明确讨伐对普通任务的贡献，沿用其他活动的任务上报规则。新出击清除前一场的任务回执，每次个人战果在同一事务登记本场返回键和区域号。任务上报只保存一次，重复战果不能重置回执，冲突上报拒绝，普通任务进度和讨伐奖励都不因任务上报改变。[个人战签名回归](../tests/test_raid_live.py)覆盖未击败、击败、逃跑，[协战回归](../tests/test_raid_coop.py)覆盖迟到上报。

## 战果页关闭后的助战确认

Android 6.3.0 桥接包在隔离服实测，本阵「メニュー」内的「妖魔討伐戦」可以在底栏显示探索时进入。个人讨伐依次请求 bigboss_top、bigboss_list、bigboss_ready、battle_friend_list、chara_boost_data、bigboss_battleSeq、battle_compo、user_item、chara_boost_data、useBp。回到战果页前先读取 mypage、my_friend_data、equip_data 和 chara_boost_data，再上报 bigboss_result（本次 damage=516、medal_boost_rate=1.0）和 mission_update_battle_param。按 OK 后还有 mypage 与 support_bonus。原实现到最后这一步返回业务码 400。

MyPageRaidHelper_methods.txt 第 309–311 行保存所选助战和用户编号。MyPageRaidResult 在 0x6311A0 进入 MoveResultFriendRequest。非教程且未重播教学时，MyPageResultFriendRequest 在 0x5F7228–0x5F72AC 从步骤 0 开始，0x5F7490–0x5F74EC 取本人编号、助战编号、wanderer 的反值及所选条目的 point 创建 INetReqSupportBonus。无助战也会发送。

战斗序列创建时绑定所选条目，沿用项目首领战助战列表的 0 点，原服资料和问卷未提供其他点数。首次个人战果写入一次确认资格，重读战果不重建。单人和借将都须匹配原选择，不消耗普通助战冷却，不给双方增加友情点或通知。此确认与击败后全员讨伐奖励分开。[签名回归](../tests/test_raid_live.py)分别覆盖单人和好友。

## 讨伐角标

MyPageRaidResult_methods.txt 第 830–843 行读取 BigBossResultResponse。第 487–498 行把 `activeBoss` 直接写回 `campaign.bigBoss` 并要求刷新显示。MyPageCockpit_methods.txt 第 852–854、1259–1261、2100 行起将该数值传给 SetActiveBigbossDisp 并更新底栏的 `txt_youma_number`。

服务端按发起攻击的玩家计数。仅存活且未逃走的个人目标占一个名额，每个还活着、未逃跑、已向好友求援的妖魔各占一个名额。击杀好友妖魔后应减去该目标，本人的存活目标仍然保留。首页、战果、讨伐主页与列表均不开始计时。讨伐主页只预选下一只的立绘。未发现位不计入数量。

## 战斗中发现者切换目标

INetReqBigBossResult_methods.txt 第 19–39、56–67 行只发送伤害和幻玉倍率，回读 BigBossResultResponse。dump.cs 第 73102–73110 行将讨伐成功、失败和逃跑定义为 1、2、3。MyPageRaidResult_methods.txt 第 1514–1535 行从响应中的 `bossParam` 读取妖魔等级、名称和属性。服务端据已扣斗志的开战记录识别原目标。

在场中的每次出击登记返回键。首次击败或逃跑后召唤新目标时，把最终妖魔状态留给尚未上报且返回键一致的出击。即使发现者连续召唤多只新妖魔，迟到者仍看到原目标的击败或逃跑结果，迟到的这一击没有额外伤害和奖励。履历仍只保留上一代目标。新出击会替换个人回执，原版上报不携带场次号，开启下一战后无法区分同参旧包和新上报。

Android 6.3.0 的 BigBossResultResponse.cs 第 73–86 行定义 ESCAPED 为 3，MyPageRaidResult_methods.txt 第 500–505 行将 resultType 写回全局，第 1056–1063 行读取逃跑提示。原服说明和问卷没有提及连续换目标时如何保存旧战果。服务端沿用已确认的逃跑规则，在替换过期目标前按账号顺序锁定发现者与仍在战斗者，复核各自返回键后保存逃跑目标。签名回归让发现者在协战者上报前击败下一只并再次刷新，原先返回 2008 的请求现返回原目标和 ESCAPED，重发不影响余额及新目标。

## 项目暂定的发放规则

以下由用户核对资料后指定。每战上报按剩余血量截断有效伤害。正伤害未击败时给 25 両、5 经验，击败时给 100 両、20 经验，按出击时自己的技能倍率计算。零伤害没有收入。逃跑只保留已经到账的个人战斗收入。

每次有效伤害按每 10 点向上取整，暂记在该妖魔的个人贡献中。只有血量首次从正数降到零时才汇总。所有有正伤害的玩家获得各自的累计点数，发现者有正伤害时另加 10 点。按击败时的项目周榜期间入账，给等额幻玉，累计分每跨过 50 点再给 100 両。无须在线或单独领取。最后上报者的响应只显示其个人本次到账的总分、战斗收入和本人的里程碑奖励。其余玩家可重读首页、讨伐面板和履历。先前个人战斗的回执不追改。

## 避免并发写入

单进程游戏服务在申请数据库连接前串行处理讨伐请求。锁的范围是一条请求，战斗期间不持锁。列表、排名使用只读快照。伤害上报先读取出击与目标，可能击败时把贡献者及仍在战斗者纳入存档锁，按账号顺序获取，再核对出击返回键、发现者、妖魔编号与剩余血量。击败状态、履历、所有人的奖励、迟到者的目标状态和最后一击的回执在同一事务提交。任一发奖失败，最后一击整体回滚，已提交的早先战斗不受影响。重发已完成的出击直接返回原回执。

[签名回归](../tests/test_raid_coop.py)覆盖双人上报、同一最后一击重发、第二人发放失败回滚后重试、不同战斗间的贡献者、离线发现者、逃跑与连续换目标。500 生命的妖魔收到两次 350 伤害，履历只记 350 和 150。两次攻击都可取得各自的両和经验，统一积分只在第二次上报发生。

## 协战履历头像

MyPageRaidHistory--NestedType--Panel_methods.txt 第 175–191 行的 setIcon 直接读取 leaderModelID 创建头像。履历与展开的当前队伍共用 StockChara.getModelId（0x6D750C）的显示选择顺序，优先换装，其次为已生效的觉醒模型，最后为基础模型。[签名测试](../tests/test_raid_live.py)在隔离定义中指定换装，核对求援、好友出手、换会话重读履历和取消换装后的头像与伤害。

## 击败期间检查续战资格

Android 6.3.0 的 TitleDirector_methods.txt 第 428–448 行读取存档返回键并构造 INetReqBattleReturnCheck，第 159–178 行检查 battle 和 bigboss。读档只需查询。旧实现锁住协战者的 raid_run 再查询发现者的 raid，另一人的击败结算先锁 raid 再关闭未上报的 raid_run。临时 MySQL 的 InnoDB 日志证实双方会相互等待。

所有模式的续战检查现共用一次非锁定一致性读取，返回键、目标和未扣费阵容都取自同一数据库快照。[双请求测试](../tests/test_raid_coop.py)让协战者先读取个人战斗，再让发现者击败妖魔。先开始读取的请求看到当时仍可续战，提交后再次检查即不可续战。两条请求都返回，未上报者不额外获奖。

## 6.3.0 桥接包单人实测

本阵菜单第三项可达妖魔讨伐。首次对 500 HP 目标上报 516 伤害，战果页显示发现 10 点、伤害 50 点。点 OK 后请求 mypage 和 support_bonus，后者业务码 400 导致退回标题。修复后在另一隔离档用 1 斗志、无助战击败 500 HP 目标，实发 damage=567、medal_boost_rate=1.0。bigboss_result 后依次请求 mail_num、mission_update_battle_param，确认后 mypage、support_bonus、num_stock_chara。实发 myId=1、tgtId=-1、isFriend=true、point=0，出现友情点确认界面并正常返回。该次单端验证未覆盖好友助战。

## 旧列表与出战锁顺序

好友停在确认页时，发现者召唤下一只会把目标转入上一场记录。Android 6.3.0 MyPageRaidConfirmation.connectError 在 0x622D2C–0x622D58 将 2009 交给 SetEscapeString，2008 交给 SetDeadString。MyPageDirector 的 0x5C8658–0x5C868C 和 0x5C93FC–0x5C9428 对出战失败也区分二者。ready 和 battleSeq 使用原 uid 核对上一场的共享权限与实际终态。逃跑和击败都不允许重新开战，不扣斗志。见[旧列表回归](../tests/test_raid_late.py)。

个人战后确认助战与好友借将出战是两条独立请求。前者按存档账号顺序锁定两人，后者原来先读取本人教学状态，再读取对方队伍，临时 MySQL 8 的死锁记录显示双方各持一行等待对方。出战现在先按同一顺序锁定参与者，再读取教学和编队。不会在战斗操作期间持有事务。[签名并发测试](../tests/test_raid_coop.py)把这两条路径交错到同一存档行，验证双方正常返回。

## 双端实测记录

两台 6.3.0 启动桥接测试包连接隔离 MySQL。预置完成教学的存档，通过服务端好友申请和同意建立关系。求援、参战、消珠和战果均由游戏界面触发。发现者 A 的 bigboss_help 只传 uid。好友 B 返回讨伐主页刷新列表后能看到同一目标。双方按 ready、battle_friend_list、battleSeq、useBp、result 顺序操作，互借武将。result 只上报个人 damage 和 medal_boost_rate（实测 1.0）。确认战果后两人各自发出 support_bonus，目标互为对方，isFriend 为真，point 为 0，均正常返回。

- 第 1 只，双方各用 1 斗志。A 上报 198，余血 302，先收 25 両和 5 经验。A 停在战果页时 B 上报 1021，实际计 302。B 的请求完成时 A 已有 30 点和 30 幻玉，B 有 31 点和 31 幻玉，另收 100 両和 20 经验。只恢复 B 的旧出战快照，提示讨伐済，未重复入账。
- 第 2 只，推进隔离服时间 3601 秒，A 刷新。B 从旧编队出战和恢复列表快照后选择旧目标均得到 2009，画面提示妖魔逃走。
- 第 3 只，双方各用 2 斗志并先进入棋盘。A 上报 3796，计 1500，新增 160 点、160 幻玉、400 両（含三档奖励）、20 经验。B 随后上报 1700，看到讨伐成功但本次新增为零。两份账在迟到请求前后及回到主页后均为 A 1425 両、25 经验、190 点、190 幻玉，B 1100 両、20 经验、31 点、31 幻玉。

上述数值验证项目已选规则，不作为原服奖励表依据。本地证据在 artifacts/duo19 下的 server5.log、Apoints.png、Bafter.png、Bstale.png、BexpiredReady.png、B2expired.png、A3result.png 和 B3result.png。

## 旧确认页的应援请求

6.3.0 的 INetReqBigBossHelp 只带选中妖魔的 uid。MyPageRaidConfirmation.connectError 与 ready 共用逃走、击败分支。用符召唤下一只会把刚结束的妖魔移到 raid_previous。求援时只用本人的上一场记录识别逃走，不向上一场或替换后的目标发送求援。更早且无法匹配的请求维持 2008。

旧自动补位版隔离实测时在 Lv2 确认页保存模拟器快照，推进服务端时钟 3601 秒，返回列表生成 Lv3，仅恢复模拟器。点击「応援要請」实际发送 bigboss_help(uid=1-2)，修复前签名测试得到 2008，修复后实机界面显示「妖魔が逃走したので討伐できません。」并自动重读 bigboss_list。随后点武将，收到 mypage_chara、mypage、equip_data、evo_item_stock。截图 B49help、B49refresh、B49old、B49recovered。

## 妖魔符与未发现位

- [法米通 2013 年 2 月报道图 08–09](https://app.famitsu.com/20130213_128457/)说明合战等途径获得妖魔符，用符召唤，出战耗闘志。限时内可再战、求援。该资料早于本项目的 6.3.0，未给关卡或概率。[玩家问卷](V63000_PLAYER_FEEDBACK.md) G04、G09、T07–T09 涵盖刷新和多人击杀，没有妖魔符掉率。
- 6.3.0 GlobalWork 的 BIG_BOSS_TICKET 在道具枚举为 10，ItemIconType 为 54。GameCockpit 0x7B38C4–0x7B38D0 按敌方 slot 命中 drop_array，0x7B3D8C–0x7B3DC0 在 type 54 时对 ResultData+0x18 的 m_getYoumaTkt 加一。前面的 0x7B36F4–0x7B3728 只累加両和经验。不能把伪代码中的 em_exp 当作符数。MyPageResult.ApplyYoumaHudaNum 显示战果。探索地面物品另用对象号 21。
- INetReqBigBossList.callback 解析 bossList。MyPageRaidList 0x62A2A8–0x62A34C 逐项构造 PanelData。0x62A4A0 接受空引用，PanelManager.start 检查首格，0x62AC3C–0x62AD04 在未发现位检查道具 10。空列表会禁用面板，和含一个 null 的列表含义不同。
- 隔离模拟器 PazuB，6.3.0 启动桥接包。测试夹具仅给 1 张符，首格设 null，bossNum=0、pageNum=1。实际顺序 user_item → bigboss_top → bigboss_list(page_no=1)。显示未发现，点问号弹出「妖魔符」数量 1 的确认框，点「はい」才发送 use_item(item_id=10,num=1)。原服务端误回 2002，原包停留列表，底栏武将正常请求 mypage_chara。截图 B50list、B50summon、B50result、B50bottom。该组只验证入口和错误分支。

### 现服规则与验收

用户确认普通合战每次末波主敌固定 1 张，通关事务才发放。原掉落排在符前面，保留原有动画和武将、素材结算。符的 type=54、slot=0，原包不依赖 val1 或 val2 计数。教程、剧情和独立活动不额外添加。道具 10 的说明根据法米通用途撰写，分类沿用现服道具约定。探索仅接收配置的对象 21。

玩家已有存活目标继续保留。使用 1 张符时，扣符、上次终态保存、创建个人妖魔在同一事务完成。沿用妖魔请求串行队列，已有存活目标的重试只让原包重读列表，不再扣符。好友可直接选共享目标。待机和出战沿用原先斗志与结算规则。原请求没有流水号，这项保护只覆盖同一只仍然存活时的重试。

隔离测试夹具 B51outside 验证 2010 后重读列表。B52 为新版业务代码和临时 MySQL，未替换接口响应。PazuB 进入普通合战 2001，useStamina 后 0 张，battle_clr 后 1 张，武将 7 → 8，战果保留两份素材，両 10900 → 11000。战后原包发送 support_bonus，返回合战列表。进入妖魔讨伐后 user_item → bigboss_top → bigboss_list → use_item → bigboss_list，符 1 → 0，Lv1 为 500/500。B52got、select、summon、spawn。签名回归见 [用符](../tests/test_raid_ticket.py) 和 [普通合战](../tests/test_normal_campaign.py)。

## 协战者删档后的击败与再次召唤

[原服攻略](https://app.famitsu.com/20130213_128457/)说明用符召唤、时限内再战和好友求援。[问卷](V63000_PLAYER_FEEDBACK.md) 02:59:20 提到多人参与和个人伤害。两者都没有说明删档行为。本项目沿用已经确认的有效伤害和一次结算规则。保留按账号排序的存档锁，发现者和当前上报者仍须存在。缺失的其他存档没有可入账的对象，不转发其份额，不撤销已计伤害。逃走时仅对仍有匹配出击记录的人保存终态。

签名测试 test_raid_coop 新增两例，旧实现均返回 2008。用实际协战请求建立状态，删档后分别验证致命伤重发和逃走换目标。6.3.0 启动桥接包 PazuB、隔离 MySQL 单端实测使用预置的删档进度。第一只已过期，曾参战的存档已删除。客户端 use_item(item_id=10,num=1) → bigboss_list，库存 1 → 0。第二只预置另一名已删档协战者造成 990 点伤害。ready 显示 10/1000，选择 1 斗志、无助战，battleSeq → useBp → result(damage=151,medal_boost_rate=1.0)。结算 100 両、20 经验、发现 10 点、伤害 1 点。战后 support_bonus 为 0，bigboss_top 和账本复核 11 点、11 幻玉、11100 両。底栏武将发起 mypage_chara 并成功进入。证据 artifacts/duo19/server59.log、B59confirm、B59ready、B59win、B59back、B59bottom。本次未复现异常重登后的持续失灵。

## 双端再战与迟报复验

6.3.0 启动桥接包，服务端 20139b4，PazuA、PazuB 共用隔离 MySQL 8。两名教学完成的测试玩家预先互为好友，各有一张符、6 斗志、1000 両，讨伐点和幻玉均为零。双方各选对方为助战。助战确认 support_bonus 为 0，实际参战仍需各自进入同一 uid 的 bigboss_battleSeq 和 useBp。

1. A 召唤并求援。B 从未发现位下方看见共享目标。A 先造成伤害，从休战菜单选「諦める」并确认，原包仍发 bigboss_result，伤害 296。A 得 25 両和 5 经验，双方讨伐点、幻玉仍为零。B 所停留的列表显示 500，点击后重新请求 ready。A 和 B 的准备页与棋盘均为 204/500。
2. A 再战用 1 斗志，B 用 3 斗志，B 先上报 4424。只计有效 204，B 得 21 点，A 既有贡献得 30 点和发现 10 点。A 尚在战斗时已查到两人分别有 40、21 点及等量幻玉。A 迟报 337，显示击败、增量为零、累计 40。两份账和有效伤害未再变化。B 的符仍有一张。
3. B 用自己的符召唤下一只并求援，首战上报 178。A 用 3 斗志上报 773，只计 322。B 在「戦闘履歴」停留时完成结算。返回时 ready 得 2008，自动刷新列表，未回标题。A 从 40 到 73，获击败 100 両和里程碑 100 両。B 从 21 到 49，未触发里程碑。最终 A、B 的両为 1225、1125，经验均增加 25，斗志剩 1、2，幻玉为 73、49。双方均在讨伐主页读回各自累计点数与排名。

证据在 artifacts/duo19 的 server79d.log、A79again、B79join、B79victory、A79late、B79history、A79win2、B79after。首轮已加入[签名回归](../tests/test_raid_coop.py)，另测最后一击原样重发。设备按上述顺序提交，数据库并发与回滚由隔离测试覆盖。

## 妖魔再战血条与击败结算

### 双端战历与参战者部队

1. 6.3.0 双端隔离实测，PazuB 用符并求援，PazuA 借用 B 的队长消耗 1 斗志。server98d.log 的首次上报为 284，战败个人获得 25 両和 5 经验，A 返回准备页与 B 在「戦闘履歴」看到的均为 216/500。B 上报 18768，计入剩余的 216，发现奖 10、伤害奖 22。A 回讨伐主页显示 29 点，B 显示 32 点。见 A98lossok、B98history、B98killdone、A98raidcredited、B98raidsuccess。
2. 原包 MyPageRaidHistory 选择战历记录后，MyPageRaidUIBushou.getConnectParam 0x63790C 用所选记录的 user_id 请求 `teaminfo(tgt_user_id)`。start 0x637A4C–0x637B64、SetDataResponse 0x637E8C–0x637E98 和 0x638040–0x6380B4 遍历原位队列，读 StockChara.char_id（0x14）。-1 关闭长按并隐藏该格等级和 COST。原先过滤空位会造成后排前移、空位显示 Lv99 和 Cost 99，见 B98teaminfo。
3. B99teamcheck 和 server99d.log 确认同一入口回传 [5, -1, -1, -1, -1] 后只显示一名 Lv1 武将、四格留空，HP 148、冰属性攻击 128、回复 127。复用当前编成五个原始槽位，不含助战，不创建补位库存。好友选择和协战伤害计算继续只读实际成员。[签名回归](../tests/test_formation_live.py)另验第 15 队中间留空时第三人仍处于第三格。

4. server99d.log 再验一只 500 血的妖魔。A 打 179 后，A 加 25 両，双方当周讨伐点、普通幻玉和强敌幻玉均为 0。B 最后一击上报 10708，按剩余 321 结算。A 进行探索战时到账 18 讨伐点和 18 普通幻玉，B 到账 43 点（33 加发现者 10）和 43 普通幻玉。B 另加 100 両，两人强敌幻玉均为 0。两轮余额均从同一账号的活动账核对，当期强敌幻抽不能扣普通幻玉。

### 单端历史实测

[原服报道图 09](https://app.famitsu.com/20130213_128457/)确认时限内战败可再挑战。[问卷](V63000_PLAYER_FEEDBACK.md)记录个人伤害，血条字段取自[原包战斗槽](CHALLENGE_BATTLES.md)。6.3.0 桥接包 PazuB 隔离新档，用 1 张符召唤，单人花 1 斗志打出 138，战败入账 25 両、5 经验、0 讨伐点。确认助战页后直接收到同一目标的 bigboss_ready 请求，无需先回列表。准备页与花 3 斗志后的战斗页均为 362/500。

第二次 bigboss_result 上报 2150，按原有规则只计剩余的 362。两场伤害点 14 + 37，发现点 10，战果和讨伐主页均为 61。第二战含里程碑共 200 両、20 经验，余额从 1000 到 1025 再到 1225，斗志从 4 到 3 再到 0。见 artifacts/duo19 下 B78raidRetry、B78raidBoard、B78kill、B78raidEnd、server78d.log。此次未重测双端。
