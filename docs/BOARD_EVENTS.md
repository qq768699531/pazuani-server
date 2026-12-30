# v63000 觉醒、双六与探索活动

本轮开放 110–116、128–150 的 30 条签名 POST。客户端字段与调用点来自用户提供的 Android 6.3.0 的 `dump/dump.cs`、同版 `method_dumps` 和 ARM64 `libil2cpp.so`。下文分别记录玩家资料、客户端证据和按本轮授权推定的服务端规则。线上公告和攻略只能说明对应版本的玩法。关卡、数值、日程和文案均未取得原服完整定义。

## 入口和结算

- `MyPageArmyStart` 的 0x543EB4–0x543ED8 在活动模式为 2 时走特殊线路。`MyPageSugorokuStart` 98–108 和 `MyPageArmyStart` 以区域、助战及 `cam_mode` 发起。`GamePuzzle` 2760、3514 在开战后请求各自的 `use_bp`。`INetReqAwakeEventUseBp` 与 `INetReqSugorokuUseBp` 读取 `m_bp_rec_all`（dump 67935、68386）。
- [服务端](../src/game/event_battles.py)只接受已完成教学的存档。主页按已发布武将及可用地图显示入口，分别使用 `insessionAwakeEvent`、`sugoroku_id`、`quest_id`。开战检查当前队伍及正编号助战身份。觉醒用 `battleSeq`，双六和探索用 `m_battle_sequence`。探索、觉醒和双六在生成战斗时读取实际借入队长的生效技能，与本队一起计算[両和经验倍率](HELPER_REWARDS.md)。此计法沿用项目推定，固定的首胜品、赠礼和圈奖不放大。保存应答、返回键和入场时技能倍率，断线重试同场。双六、觉醒每场扣 1 斗志，同场重发不重复扣。探索战消耗进入格子的步数，士气确认只校验当前遭遇且不另收费。
- 项目给上述玩法划定 62001–62004 四个区域。签名 `battle_clr` 校验账号、当前区域、已付费状态和活动标志。胜利的基础收益为 50 两、10 经验，再应用入场倍率。奖励、进度和单场回执在同一事务中提交。没有可证明的逐步战斗回放，服务端不能单独验证每步伤害与胜负。已开始另一场时，以当前存档内的场次为准。周末时刻用于界面显示，现有棋盘与地图不会在跨周后自动清除。

## 觉醒

[2015 年联动活动记录](https://applion.jp/event/13389/)有按对象累计觉醒领取奖励的玩法。[Famitsu 的早期介绍](https://app.famitsu.com/20130419_154266/)提及同武将觉醒。`MyPageArmy` 266、270，`MyPageCharaAwake` 843、864 和 `MyPageCharaGrace` 796、817 在战斗外单独检查奖励。`AwakeEventSpecialResponse` 继承普通活动结构，读取字段见 dump 73707–73798。

[本项目配置](../src/game/event_views.py)让普通活动 62001 必掉武将 21，特殊活动 62002 先掉 25，再掉 29。每个目标独立计算当前持有和寄存副本的 `awake_param.lv` 总和。通过合成提升后，首次超过已领奖的最高等级时，每新增一级发 100 两。卖掉副本后重新合成到同一高度不会重复发奖。主页在普通目标第一次领奖后改推特殊入口。特殊目标 25 首次领奖后推进至 29。合成、胜利和奖励检查可分别重试。目标定义不可用、入场或确认时库存不足会拒绝，结算时也检查入库条件。

## 双六

[第 71 回玩家记录](https://note.com/4ramak1/n/nafc99a29647f)提到每次 1 斗志、两波战斗、骰子点数 1–6、圈数奖励以及好友同格互动。`MyPageSugorokuDiceThrowTask.GetPlayerMoveNum`（0x68F748–0x68F79C）会加总全部骰子，故一次普通投掷仅返回一个已确定点数。`MyPageSugorokuTop` 420–434 及 0x640E1C–0x640E48 涉及剩余移动量与通过起点加圈。格子和回包见 dump 57205–57234、74147–74341。

[项目棋盘](../src/game/event_boards.py)用 8 格环线。区域 62003 依次面对武将 21、29。胜利后保存一个等概率点数，未走完不能开下一战。服务端复算落点、格子种类、剩余步数和过圈数。支持在起点分两段走完。6.3.0 的 `mypage_msg.txt` 第 892–893 行说明过圈奖励通过邮件发放。

[第 71 回双六的圈数奖励表](https://note.com/4ramak1/n/nafc99a29647f)记录第 2 圈送铜钥匙、第 5 与 20 圈送银钥匙、第 40 与 55 圈送金钥匙，各 1 把。本项目直接采用这些圈数，其他圈暂发 100 两。地图预览与过圈结果均显示对应奖励。达成后投递[道具附件邮件](MAIL_LIVE.md)，在打开邮件时将钥匙放入道具库存，单领、批领共用一次领取凭据。它们与探索地图内的临时开门钥匙分别记账。

原版 6.3.0 的 `GlobalWork.UserItemType` 第 83512–83514 行列出编号 25、26、27。`MyPageBattle` 在 0x5B86BC–0x5B89D0 根据 `used_key_type` 的三组掩码 0x12、0x24、0x48 分别查铜、银、金钥匙。日文名称根据 `mypage_msg.txt` 第 799–806、920–922 行，图标 180–182 已核对 `UI_icon_item.prefab` 第 1647–1686 行和同名图集。银、金钥匙的物品说明为项目拟定。以上资料可以确认取得途径和颜色所需的道具，无法单独证明具体活动要求哪种颜色。相关测试见[钥匙取得与领取](../tests/test_board_keys.py)。

2 和 8 格分别恢复 1 点斗志与全部斗志。效果类型来自 `MyPageSugorokuTop.MassKind` 8、9 和 `mypage_msg.txt` 第 868–869 行。先结算自然恢复，斗志已达到或超过自然上限时不覆盖玩家余额。3、5、7 格分别给 20、40、60 两。4 格可以重掷，再次请求读同一个点数。6 格可赠礼。格子位置及恢复量均为项目配置，未还原历史路线、特殊多骰或全部格子效果。重掷前可直接请求新点数，详见[好友同格与免费重掷](BOARD_FRIEND_STEPS.md)。

## 探索与赠礼

[探索地图](QUEST_V63000.md)说明 62004 的普通遭遇、符号战、收集与败退。两种玩法均以 `INetReq…UserGetPresent` 写出的 JSON 字符串读取 `uid_list`，逐项检查收件人和领取状态。双六赠礼格保留现有一份 20 两。两个玩法的好友赠礼各按赠受双方和 UTC 日期限一次，箱容量沿用 100。客户端不能决定发放金额，重复领取和无效批次均不会发钱。

### 探索宝箱的请求顺序

原包 Android 6.3.0 ARM64 的 MyPageQuestPresentForFriendTask.Update 在 0x6874D8 调用好友赠礼，0x687500 检查 is_stock_max，成功后 0x687BDC–0x687BE8 进入状态 11。未选好友也能直接进入此状态。0x687198 起读取本人 ID，0x6872C4 调用同一个 INetReqQuestUserAddPresent。0x6872EC 检查 is_not_add，0x687310 跳到 0x687AF4 后才构造 INetReqQuestUserUpdate，0x687BC8 保存该请求。GetQuestPresent 和 GetItemNum 读取本人响应。移动完成后才授权赠礼会让前两条请求被拒绝。

用户指定每箱本人入箱一次，可以另赠真实好友一次，保留好友每日限制。按当前地图定义各 20 两，领取时到账。问卷 X16、Y07 未明确份数，不能据此认定原服分配规则。仅允许当前地图相邻可达、未用且有剩余步数的宝箱，核对五项参数和 UID。双方按账号顺序锁存档。本人领取资格使用 activity_gifts 唯一键中的 day 位存放全活动唯一宝箱 UID（当前 50 图分别为 6、16、…、496）。本人和好友的收发账号组合不同，好友的 day 仍是 UTC 日序号，另按宝箱记录已送出。跨日和断线重发不能重复入箱。最终移动才扣步并清除地图对象。

[签名接口回归](../tests/test_board_events.py)使用临时 MySQL、实际教学初选武将、原版第 1 张地图和双账号。覆盖未付费结算、重复扣点、断线恢复、合成后领奖、落点校验、重掷、斗志恢复、过圈邮件、开门、遭遇与败退、跨账号赠礼和重复领取。[探索路线回归](../tests/test_quest_campaign.py)连续通关全部 50 张随包地图。上述用例均在服务端执行。

[第 40 圈到花道](../tests/test_board_keys.py)以教学完成后的新存档开始，测试中固定骰子点数为 6 并推进时间恢复斗志。完成 54 场双六合战和落点后达到第 40 圈。此时尚未领信，不能解锁花道。批领后得到铜钥匙 1 把、银钥匙 2 把和金钥匙 1 把，扣除金钥匙后可以查看花道区域 65101。测试未直接修改玩家的圈数或钥匙库存。花道选用金钥匙属于项目推定。

## 扣斗志前换队与战斗恢复

Android 6.3.0 的 MyPageArmyStart 方法转储第 100–107 行、MyPageSugorokuStart 第 101–108 行在进场时传区域和助战。INetReqToughEnemyEventStart 第 29–53 行另传倍率和难度。GamePuzzle 第 2760、3498、3514 行随后创建各自的斗志扣除请求。INetReqBattleReturnCheck 第 25–28、55–56 行用 return_key 查询战斗是否仍可恢复。奖励读取依据见[助战收益](HELPER_REWARDS.md)。

双六、普通与特殊觉醒、强敌战沿用项目普通合战的编队校验。尚未扣斗志时，战斗绑定本人参战实例、位置、等级、觉醒与加护。更换编队后，旧返回键不能恢复，旧场次不得扣斗志。再次开战按当前队伍生成序列和收益倍率。已经扣除斗志的战斗保留入场快照，重复扣费请求不再扣除。助战方之后换队不影响已选队长。探索和生存分别在进场时消耗步数或门票，不走待扣斗志流程。这是服务端对账规则，原服的存档策略未知。

## 双六落点回包与同时出战

[第 71 回双六的玩家记录](https://note.com/4ramak1/n/nafc99a29647f)可核对赠礼及同格效果，问卷 Y07 提到活动礼物箱，两者均未说明断线重发。Android 6.3.0 的 MyPageSugorokuTop 在 0x642090 创建赠礼任务，同一分支 0x642114 构造 INetReqSugorokuUserUpdate，进入状态 15 等玩家选好友。赠礼任务在 0x694EBC 才用选中的好友和格子参数构造 INetReqSugorokuUserAddPresent。双六仍按先登记落点再赠礼处理。

DirectorBase 第 817–821 行和 NetworkManager.retryNetRequest（0x6CDD60）会重发失败的请求。INetReqSugorokuUserUpdate 写出棋盘号、位置、格子、圈数增量、余步数、同格奖励列表。上一次落点回包丢失时，服务端逐项比对这六个值并返回同一份结果。继续移动成功后替换回执，生成新骰子时清除。重复请求不会累计圈数、发第二封邮件、重置赠礼或恢复额外斗志。这是项目的重试处理，原服存档形式未知。

MyPageSugorokuStart.getCommunicationClass 取当前活动号、选中队长的玩家号及区域，INetReqSugorokuEventStart 写入 cam_mode=true。双账号签名测试分别复现互借队长开战、独立玩家开战和结算时一方无响应。开战先按账号顺序锁双方存档，活动战取序列、斗志扣费及结算复用普通战的同进程写锁。取得连接前排队，事务结束时释放。读档、掷骰后的移动、选择赠礼好友以及实际战斗期间不持有该锁。[并发回归](../tests/test_event_lineup.py)验证两个不同返回键、扣费后可续战、各自结算后不可续战、重复提交不会换骰。

## 双六地图、周回与网页实测

### 探索与双六的好友赠礼

[第 71 回双六玩家记录](https://note.com/4ramak1/n/nafc99a29647f)说明存在赠好友両的格子。[问卷](V63000_PLAYER_FEEDBACK.md)没有给出逐格数值。两项活动仍使用现服每份 20 両。原包对金额直接显示 `name`（0x6827D0、0x6900E4），赠送前另显示格子的 `item_name`。两处都要带金额。探索收件列表按协议原拼写 `is_from_tresure_box` 选择 958 宝箱文字或 957 好友文字（0x682838–0x682880），按赠受双方是否同一人投影。双六不带这个字段。普通金币格的文案不变。

双端记录见 `artifacts/duo19/server98d.log`。PazuB 先进入双六，PazuA 借用 B 的队长，两波通关并结算友情点。仅隔离环境把本次骰值固定为 5，起点到第 6 格。实发 `sugoroku_user_update`（pos_id 6、mass_id 10、move_cnt 0），随后才有赠送资格。A98present、A98send 显示赠品和发送结果。原包确认后发 `sugoroku_user_add_present`，字段为活动号、好友号及 (0,0,20,0,0) 五项物品参数。B 再进地图看到 Player 赠送的「20両」，点击后发 `sugoroku_user_get_present`，`uid_list` 为字符串 "[3]"。B98sugobox、B98sugoclaim 及数据库核对均为 50001040 → 50001060，未领数 1 → 0。另见[探索实测](QUEST_V63000.md)。

### 先前的地图、周回和网页验证

本轮使用 Android 6.3.0 桥接包和临时 MySQL。两次启动均从同一七列快照核对 7547 条武将身份及模型。未改 APK。下列文件在 artifacts/duo19。

- 本阵「メニュー」→「すごろく」→ 点本人头像。MyPageSugorokuTop 在 0x6423D8–642420 判断玩家棋子回调与斗志。实发 sugoroku、user_item、battle_friend_list、chara_boost_data、sugoroku_event_start（area_id=62003）、battle_compo、user_item、chara_boost_data、use_bp_sugoroku。两波胜利后 battle_clr、任务和余额更新，确认战果与友情点后自动投骰。B26land.png 验证投到再投格时自动请求 sugoroku_dice_throw_again，再到第 7 格获得 60 両。第二场过起点，B26lap.png 确认后先上报 pos_id=1、add_lap_num=1，再到第 5 格上报 add_lap_num=0 并得 40 両。开信后 11200→11300 両。见 server26.log。
- UI_sugoroku.unity 中背景宽 1088、中心右偏 4，画面宽 640。格距 94（0x645860），UpdateBG 在 0x642584–642638 把棋盘位移乘 map_move_rate_x。原值 1.0 时到第 7 格平移 564，右侧露底。现服用背景右侧余量减 1 个取整单位除以全程宽度，只调整服务器横向比例，未改拖动边界。此比例根据项目当前八格路线推导，未证实为原服值。按上一轮实际位置预置第 7 格，A27map.png 显示右侧已覆盖。
- MyPageMail 的 Mail_methods.txt 第 197–199 行直接将正文赋给文本。B26reward.png 显示字面量 #n，故仅对新周回邮件使用真实换行。A27mail.png 及 A27paid.png 验证新一轮收到两行正文且 11050→11150 両。旧邮件保留原内容。
- 经用户确认，help.php 与 reward.php 以现服配置编写日文说明并注明来源，非原服原文。CButtonHelp、CButtonReward 使用 /~app03/HTML/sugoroku/ 下两条路径。实测原包和桥接包的活动链接指向 www.pazuani.net，测试包从游戏内打开时旧站 TLS 校验失败，测试服未收到请求。模拟器浏览器直连测试服两个 GET 均成功，见 B27guide.png 和 B27table.png。不将其记为游戏内网页通过。

## 6.3.0 普通与特殊觉醒实测

见[业务码和分场景验收](V63000_RESPONSE_IDS.md)及[完整签名回归](../tests/test_awakening_route.py)。测试使用 PazuB 原包逻辑的隔离桥接包，界面与余额从同一账号读取。资料来源包括 MyPageArmyStart、MyPageCharaAwake、MyPageArmyGiftTask、mypage_msg.txt 第 750、754 行。未找到完整原服分配表。以下数值与满仓处理均为现服规则。

- server32.log 从一张初始武将、11000 両、教学已完成开始。两次 62001 各得热血足轻 21 一张，序号 0 和 1。消耗 100 両后活动返还 100 両，觉醒 +1 时回到列表余额 11100。随后自然转入 62002 并打两次，获得两张 25。第三战后仅将隔离时钟快进 10803 秒以恢复闘志。
- 原包实际为 grace_synth → awake_event_reward 或 awake_event_special_reward。动画中的両尚未刷新。特殊提升时 next=true，确认获得下一张武将后再发 adv_part_chara_get。该请求仅检查剧情，不承担发卡。修复前出现赠将弹窗但没有入库，见 B32next、B32gift。
- server33.log 从预置两张 25 和普通已领奖的存档复验。切换至 29 时在同一玩家事务内发一张 Lv1、觉醒 0 武将，保留原有両奖励。确认后库存含 29 序号 0，下一战掉落序号 1。两张合成后重复进活动，库存与両未再次增加。最后一名仍可按觉醒增量领取両。nextPoint 是剩余合成数量，B32windEnd 的 2 修正为 B32point37 的 1，后者用预置觉醒进度核对。
- 从 100/100 与 300 封未读开始验证。用户确认满仓转邮件，赠将邮件需要一格空位。原包 mypage_msg 第 687 行、问卷 03:05:28 与用户确认邮箱最多 300 封，新邮件挤掉最旧一封及未领附件。仅影响同一收件人的游戏邮箱。活动礼物箱不受影响。
- server37.log、server38.log 记录容量检查。满仓单领和批量均验证签名头 id 2005，未改库存。使用重复测试武将合成至 99/100，打开邮件后为 100/100。证据目录 artifacts/duo19，截图 B32box38、B32one38、B32batch38、B32ack38、B32s37、B32open37。最终版 B32s38、B32open38、B32received38 确认邮件换行与空位提示。APK 未修改逻辑。

### 满仓赠将预览与补领

用户确认查看与领取可以分开，批量跳过放不下的赠将。以上 2005 为旧实验。6.3.0 隔离服 server39.log 和 artifacts/duo19/B39 系列截图记录实际顺序。

- 100/100、11000 両，mail_open 只显示未领正文（preview）。mail_all_open → num_stock_chara 后 11007 両、100/100（batch）。回本阵再进邮箱，赠将恢复未读，7 両邮件已读（again）。
- 进入武将页，grace_synth 消耗一张重复武将和 100 両，剩 99/100、10907 両（room）。再次 mail_open 收到旋風足軽 29（open），库存 100/100。重复打开（repeat）仍只有一张，余额未变。客户端逻辑未修改。

## 活动连续验收与显示值

PazuB 6.3.0 桥接测试包，隔离 MySQL，7547 条身份快照回读无差异。证据在 artifacts/duo19。查阅[强敌记录](https://note.com/4ramak1/n/n3738307aaa79)、[第 71 回双六](https://note.com/4ramak1/n/nafc99a29647f)和[问卷](V63000_PLAYER_FEEDBACK.md)，没有据此推定逐敌发奖数值。

- server65.log 从教学完成、只有弁丸的档开始，仅为恢复斗志推进隔离时钟。强敌初级从 500 降至 241 后强停，battle_return_check 恢复相同血量和棋盘，击败后余额 1050、经验 10，只扣一次斗志。普通 62001 和特殊 62002 各胜两场，分别消耗重复武将完成 +1，两次合成都扣 100 両、奖励 100 両，库存保留 21、25 和新发的 29。生存中级连续上报区域 0、1、2，前两关后余额 1250，末关结算 1415，明细 50、55、60，第二页见 B65svKey。
- B65gift25 中 MyPageArmyGiftTask 把 nowChara 和 nextChara 的 rarity 原样显示在 ★ 后。特殊奖励回包改用 star_level，不改武将参数 rarity_id。server66.log 使用独立预置两张 25 的档重测，B66gift 中冷血足軽和旋風足軽均为 ★1，库存 25 为 +1，新增一张 29 为 Lv1、觉醒 0。
- 双六 62003 首波结束后 B65dicePause 显示已得 100 両、100 经验，B65dWin 整场实际 50 両、10 经验。GameCockpit 逐敌累计与[普通合战](NORMAL_CAMPAIGN.md#休战菜单的両和经验)相同。沿用末波主敌携带整场基础奖励的规则，技能倍率由客户端显示时计算，结算继续使用原有倍率和金额。
- 修复后 B66pause 第二波开始时已得 0 両、0 经验，B66win 战果 50 両、10 经验，余额从 1000 到 1050。再投骰后客户端先上报起点 1 加一圈，再上报位置 2 不加圈。B66land3、B66goal、B66mail、B66claim、B66claim2 对应首圈达成到重复读信。两次 mail_open 同一个 sugoroku-1-1，最终 1150 両。
