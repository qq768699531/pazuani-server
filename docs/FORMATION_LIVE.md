# Android 6.3.0 编队、好友与助战

正式签名入口已接通 009、021、032 和 054–061。复核范围为用户提供的 Android 6.3.0，代码定位沿用 [v63000 测试设计](V63000_TDD.md#009-战斗编队)。服务端验收见 [test_formation_live.py](../tests/test_formation_live.py)，用隔离 MySQL 和真实签名分派。

## 九位玩家编号

6.3.0 的 NetworkManager.onLoginComplete 保存 SDK 返回的字符串，MyPageFriendSearchID.InitSearchIDWin 直接展示它。输入时 0x56B688 转成 Int32。问卷 J05 只提到最长九位。起始值和发号顺序为现服指定规则。MySQL 自增主键负责并发发号，SDK 及 bigboss_ready.userID 保持字符串，好友、队伍查询、邀请、助战和妖魔发现者使用相同数值的整数。内置助战没有 SDK 账号，使用独立八位别名，单人助战仍为 -1。

PazuB 隔离服使用九位新号和预置已通教学存档。B56search 本人 100000000，B56found 搜索第二个新号 100000001，B56sent 发出申请。完全关闭游戏再登录，B56relogin 编号不变，B56pending 仍有该申请。签名回归另验收审批、助战列表、队伍资料、妖魔准备和最大编号合战。

## 队伍保存与出战

- 原包 ARM64 `MyPageCharaFormation` 0x553C88–0x553CA8 先比对队伍，再检查选中表，二者都没变就不请求。0x553CF8–0x553D04、0x554AA0–0x554AC0 在选中表未变时把 -1 传给构造器。`INetSetEquip.req` 0x6A5AFC–0x6A5B38 此时省略 `equip_tbl_id`，不会发送 -1。只切队时则仅提交新表号。`MyPageEquip.CreateTransmissionList` 0x5CC75C–0x5CC80C 按变更位选择表，将每槽实例的 `char_id` 和 `serial_no` 成对写入待发列表。
- 两个不同玩家同时保存队伍时，隔离 MySQL 的死锁报告显示，校验编队消耗的 `formation_instances` 查询可能锁到对方的武将。现从本人编队中去重后的实例出发，按主键关联武将及其节点，保留写事务的行锁。回归用例 `test_two_players_can_save_changed_presets_and_switch_active_teams` 各自读取五槽、另存队伍、单独切队并复核队长。
- MyPageCharaFormation 第 155–178 行比较队伍并构造变更表。MyPageEquip 第 7–34、411–416 行按首页 `numEquipTable` 创建可用表，再按 `tbl_id` 填充已有队伍。只返回已保存的队数会使新档只能选择第一队。[Famitsu 2013 年更新记录](https://app.famitsu.com/20130219_131331/)确认可保存多队。暂按[玩家记录 G02](V63000_PLAYER_FEEDBACK.md)取 15 支，表号 0–14，尚无同版本原服数量证据。
- INetSetEquip 第 7–58 行及 callback 使用 `equip_tbl_id`、`tbl_id{表}_id{槽}`、`tbl_id{表}_sn{槽}`，成功不读取正文。支持仅切队、只提交变更表和同时切换。每张变更表按完整槽序列替换，空位为 (-1, 0)，不足五个补空。每队核对实例序号、持有权、仓库分区和重复实例。项目规则允许未选队为空，活动队必须有人，整批失败回滚第一队换将引起的饭屋状态变更。
- UICommonCharaList.SetStatus 第 1066–1087 行和 MyPageUIBusyou 第 889–900 行读取统帅 `pl_maxcost` 和角色 `param.cost`。结合 G02，保存时按当前目录逐队计算变更队及活动队的总 COST。沿用已有统帅成长配置，初始上限 100。
- 初选 0、1、2 分别映射到武将 ID 1、5、9。根据已有立绘索引和详情图逐项核对 [No.001 慶次郎](https://truth.bahamut.com.tw/s01/201402/5e153149418b49f0acde3802698b54ca.JPG)、[No.005 弁丸](https://truth.bahamut.com.tw/s01/201402/bccd6ff4bc6ca7a460f815a3e75f02e2.JPG)、[No.009 五右衛門](https://truth.bahamut.com.tw/s01/201402/57accf59c09b7e0d4de7b8e6852e55fb.JPG)，对应模型 1、5、9。[Famitsu 2013 年 3 月报道](https://app.famitsu.com/20130311_138354/)与 [FC2 图鉴](https://puzani.wiki.fc2.com/wiki/武将No.001～060)一致。三位 COST 均为 3，属性依次为炎、氷、嵐。仅修正空库初始化模板的编队消耗与属性，保留既有数据库中的编辑和独立觉醒费用，不按星级推算其他角色。新档仍只发所选一位，测试额外授予的实例仅用于验证一级统帅可以组队。
- INetReqBattleCompo 写两个 Int32 `help`、`discovery` 和布尔 `big_boss`。009 读取本队五个实际位置，跨队饭屋加成仅影响第一队队长同一实例的战斗副本。教程未完成时仅发五槽，由 GameDirector 0x78EC70–0x78ED24 自行追加教程助战。教程后普通战与首领战均发六槽。借将时重读助战资格和当前队长，返回双方统帅等级。仅成功借入登记相遇，不写库存，不按未经证实的 `discovery` 任意登记。
- GameDirector 0x78EC58 遇到空助战会跳过第六槽赋值。GameCockpit.Load 0x7B62D8 和 GameDirector.SetGameBattleData 0x78C594 都会先检查列表长度，但随后 0x78F1D4 调用 GamePause.Init。后者在 0x538630–0x53867C 和 0x5389B0–0x5389B8 直接读取下标 0、5，取到对象才检查 `char_id=-1`。因此教程后无助战也须发完整的第六个空槽，沿用本队空位结构，助战等级为 0。该槽只存在于战斗响应中，保存的队伍仍为五槽。验证见 [test_battle_composition.py](../tests/test_battle_composition.py)。

## 好友申请与助战候选

双向同时申请的处理遵循已有的单向申请规则。Android 6.3.0 的 MyPageFriendRequestTask 第 46–108 行先检查上限，再把对方的数字 ID 交给 INetReqFriendRequest，等待结果并刷新好友资料。[玩家反馈 G04、G08](V63000_PLAYER_FEEDBACK.md)提及刷新好友，未说明同时申请的原服裁决方式。项目中对同一对玩家的申请、审批、拒绝、撤回与解除关系按统一账号顺序锁定双方存档，再复核目标编号和人数。双方互发时只有先完成的一个申请待审批，不自动互加。见[双账号签名测试](../tests/test_formation_live.py)及[互看候选测试](../tests/test_support_live.py)。

- MyPageFriendTop 第 252–272 行读取收到申请数。INetReqFriend 反序列化 FriendsResponse，MyPageFriendApproval 第 121–209 行区分收到的申请和已确认关系，分别通过 INetReqFriendApproval、INetReqFriendDelete 处理批准和拒绝。MyPageFriendList 第 161 行也使用删除。MyPageFriendPendingList 第 148、489 行读取已发申请并撤回，INetReqFriendPendingDelete 第 21–31 行传 `friend_id`，其余查找、申请、批准和删除传 `tgt_id`。
- MyPageFriendSearchID 第 503–547 行读取队长。MyPageFriendRequestTask 第 46–108 行比较容量并读取 `full`，响应字段参考 dump.cs 第 70975–71047、73679–73702 行。项目沿用双方已确认人数判断满员，同向重复申请只保留一份，撤回后批准失败。缺统帅或显示名拒绝返回伪造资料。不触发平台外发邀请。
- INetReqBattleFriendList 第 25–57 行发送布尔 `big_boss` 并读取 `drawList`。MyPageBattle 第 447–456、720–722 行按选中项取助战。dump.cs 第 71034–71102 行给出候选字段。021 从已确认好友和已登记内置助战取队长，不自动创建助战账号，未审批的申请不授予资格。仅进入列表不会登记发现。
- [2012 年玩家记录](https://apk.tw/forum.php?mod=viewthread&tid=123515)描述了流浪人、获胜时获得友情点和逐渐恢复点数。现有服务端不生成随机陌生人。按[普通合战助战规则](SUPPORT_NOTICE.md)，普通候选显示当前可得点数，首领战候选显示 0。普通战胜利后经 066 为双方入账，006 向被借用者报告实际入账。好友 10 点、流浪人 5 点及每小时恢复 1 点为本项目推断。

## 空服单人出战

6.3.0 在单人战斗中有一处已复现的限制。银钥匙 63301，助战 -1，五名队员齐全。休战菜单可打开，但点击「必殺技の確認」后，Unity 每帧在 GamePause.startSpecialKakuninInit 抛出 NullReferenceException，返回按钮失效。重启后 request_battle_return_check 恢复战斗，没有第二次 request_useStamina。见隔离档 B72paused、B72skill、B72restart、server72d.log。

GamePause.Init 在 0x53866C–0x53867C 取得队长或助战，char_id 为 -1 就跳到 0x5389B0，跳过 0x538684–0x5386CC 对必杀面板对象的构造。startSpecialKakuninInit 在 0x53BD30–0x53BD38 直接取第六格的面板并读取对象，空引用进入 0x53BF50。补齐网络响应的第六格只能保证 Init 能读到角色，无法令空位拥有面板。删除第六格会更早失败。不得把空位改成虚构的参战武将。

Android 6.3.0 的普通合战在 `MyPageBattle.Update` 0x5B8084、0x5B811C 请求预览和剧情，0x5B85CC 请求 021。客户端不会补选项。`MyPageBattleFriendListTask.setPanel` 0x65B694 在列表为空时跳过所有按钮。0x5B7474–0x5B74F4 仅在选择成功后读取 `drawList[选中下标].param.friend_id`。0x5B7510、0x5B9150 对非正 ID 清空 `m_friendChara`，保留所选行。GameDirector 0x78F850、0x78EB90 分别向编队与战斗序列传递所选 ID。

战后 `MyPageResultFriendRequest.Update` 0x5F7490–0x5F74EC 先发 066，再检查武将持有量。0x5F7804 仅对**负数** ID 跳过查询好友，转入 `CONFIRM_DUMMY_INIT`，在 0x5F74F8–0x5F7578 读取所选行的名称、武将、统帅上限和登录时间。ID 为 0 仍会查询好友。

在 Android 6.3.0 上实测，单人战斗的候选若标记为流浪人，结果页仍弹出给「助っ人無し」发送好友申请的确认窗。`MyPageResultFriendRequest` 0x5F78C0 根据 `wanderer` 决定是否提供申请，0x5F753C–0x5F7578 把 `!wanderer` 传给确认窗。现将单人选项标为非流浪人，保持 `approval=0`。原客户端的战前编队确认将其归到「フレンド」，战后显示零点结算并可直接确认。首次通关仍可能显示客户端的通用好友教学。无新增好友关系、库存实例或好友点。

实测无月奖励表时曾显示「999日前」。`UICommonFriendPanel.CreatePickUpPanel` 0x7626FC–0x76273C 用当前 Unix 秒数减去 `last_login`，最多显示 999 天。按项目约定，以完成教程后 [004 登录](LOGIN_BONUS.md) 的 `rmode=0` 记录服务端登录时间，未配置当月奖励时仍记录时间，不计签到或发奖。原版 MyPageLoginEventWinTask 0x67A1C4 发送 0，MyPageOtherLoginBonus 0x605A5C 发送 1。后者仅查看，不刷新时间。验证见 [test_login_rewards.py](../tests/test_login_rewards.py)。

没有任何可用助战时，021 提供一项 `friend_id=-1`。MyPageRaidHelper 同样依赖列表选择，构造 INetReqBattleFriendList(true)，首领战沿用这项选择且不写普通助战计时。已有候选时保持候选和顺序。列表及结算面板使用本人活动队长展示，009 的第六槽为空，队长不会重复参战。此项不占好友名额，不注册账号或公开号。只有普通战已支付并通关才可消费一次零点 066 收据。

[法米通攻略](https://app.famitsu.com/20130214_128894/)可确认所选助战武将的战斗作用，未查到原服空名单截图或回包。负数分支由客户端确认，选用 -1、显示本人队长、`wanderer=false` 与零点为项目推断。显示名「助っ人無し」拼自原版日文 `mypage_msg.txt` 第 34、706 行。隔离服务端签名测试见 [test_campaign_protocol.py](../tests/test_campaign_protocol.py)。

### 首次好友编号登记
签名请求并发回归在 MySQL 8 复现了两个首次登记事务在 friend_ids 主键和 public_id 唯一索引空区间互等。先用快照查映射，已有目标映射用当前读复核。保留存档锁和唯一约束，插入冲突后读取已登记结果。数字账号只能使用自身编号。tests.test_formation_live 覆盖不同账号首次取号、同时首次搜索不同目标和同一账号同时首次取号。
隔离服 6.3.0 从空映射开始，连续两次搜索只登记目标，发送申请后才登记双方。目标删档后撤回，剩余映射只有申请人。并发由双请求回归验证，模拟器验证单客户端顺序。
