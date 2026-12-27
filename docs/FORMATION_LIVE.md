# Android 6.3.0 编队、好友与助战

正式签名入口已接通 009、021、032 和 054–061。复核范围为用户提供的 Android 6.3.0，代码定位沿用 [v63000 测试设计](V63000_TDD.md#009-战斗编队)。服务端验收见 [test_formation_live.py](../tests/test_formation_live.py)，用隔离 MySQL 和真实签名分派。

## 队伍保存与出战

- MyPageCharaFormation 第 155–178 行比较队伍并构造变更表。MyPageEquip 第 7–34、411–416 行按首页 `numEquipTable` 创建可用表，再按 `tbl_id` 填充已有队伍。只返回已保存的队数会使新档只能选择第一队。[Famitsu 2013 年更新记录](https://app.famitsu.com/20130219_131331/)确认可保存多队。暂按[玩家记录 G02](V63000_PLAYER_FEEDBACK.md)取 15 支，表号 0–14，尚无同版本原服数量证据。
- INetSetEquip 第 7–58 行及 callback 使用 `equip_tbl_id`、`tbl_id{表}_id{槽}`、`tbl_id{表}_sn{槽}`，成功不读取正文。支持仅切队、只提交变更表和同时切换。每张变更表按完整槽序列替换，空位为 (-1, 0)，不足五个补空。每队核对实例序号、持有权、仓库分区和重复实例。项目规则允许未选队为空，活动队必须有人，整批失败回滚第一队换将引起的饭屋状态变更。
- UICommonCharaList.SetStatus 第 1066–1087 行和 MyPageUIBusyou 第 889–900 行读取统帅 `pl_maxcost` 和角色 `param.cost`。结合 G02，保存时按当前目录逐队计算变更队及活动队的总 COST。沿用已有统帅成长配置，初始上限 100。
- 初选 0、1、2 分别映射到武将 ID 1、5、9。根据已有立绘索引和详情图逐项核对 [No.001 慶次郎](https://truth.bahamut.com.tw/s01/201402/5e153149418b49f0acde3802698b54ca.JPG)、[No.005 弁丸](https://truth.bahamut.com.tw/s01/201402/bccd6ff4bc6ca7a460f815a3e75f02e2.JPG)、[No.009 五右衛門](https://truth.bahamut.com.tw/s01/201402/57accf59c09b7e0d4de7b8e6852e55fb.JPG)，对应模型 1、5、9。[Famitsu 2013 年 3 月报道](https://app.famitsu.com/20130311_138354/)与 [FC2 图鉴](https://puzani.wiki.fc2.com/wiki/武将No.001～060)一致。三位 COST 均为 3，属性依次为炎、氷、嵐。仅修正空库初始化模板的编队消耗与属性，保留既有数据库中的编辑和独立觉醒费用，不按星级推算其他角色。新档仍只发所选一位，测试额外授予的实例仅用于验证一级统帅可以组队。
- INetReqBattleCompo 写两个 Int32 `help`、`discovery` 和布尔 `big_boss`。GameDirector 0x78C594、0x78C5E8 检查槽位数和空位，0x78EC70 教程自行加支援。009 读取五个实际位置，跨队饭屋加成仅影响第一队队长同一实例的战斗副本。教程不借将。教程后普通战与首领战重读助战资格和当前队长，追加第六槽，返回双方统帅等级。沿用项目规则，无助战时等级为 0。仅成功借入登记相遇，不写库存，不按未经证实的 `discovery` 任意登记。

## 好友申请与助战候选

- MyPageFriendTop 第 252–272 行读取收到申请数。INetReqFriend 反序列化 FriendsResponse，MyPageFriendApproval 第 121–209 行区分收到的申请和已确认关系，分别通过 INetReqFriendApproval、INetReqFriendDelete 处理批准和拒绝。MyPageFriendList 第 161 行也使用删除。MyPageFriendPendingList 第 148、489 行读取已发申请并撤回，INetReqFriendPendingDelete 第 21–31 行传 `friend_id`，其余查找、申请、批准和删除传 `tgt_id`。
- MyPageFriendSearchID 第 503–547 行读取队长。MyPageFriendRequestTask 第 46–108 行比较容量并读取 `full`，响应字段参考 dump.cs 第 70975–71047、73679–73702 行。项目沿用双方已确认人数判断满员，同向重复申请只保留一份，撤回后批准失败。缺统帅或显示名拒绝返回伪造资料。不触发平台外发邀请。
- INetReqBattleFriendList 第 25–57 行发送布尔 `big_boss` 并读取 `drawList`。MyPageBattle 第 447–456、720–722 行按选中项取助战。dump.cs 第 71034–71102 行给出候选字段。021 从已确认好友和已登记内置助战取队长，不自动创建助战账号，未审批的申请不授予资格。仅进入列表不会登记发现。
- [2012 年玩家记录](https://apk.tw/forum.php?mod=viewthread&tid=123515)描述了流浪人、获胜时获得友情点和逐渐恢复点数。未查到 6.3.0 刷新公式、奖励量或加成条件。现有服务器不生成随机陌生人。按 [006 与 066 的决定](SUPPORT_NOTICE.md)，待有实际结算后再开放助战奖励。当前候选显示可发放点数 0，不发放旧模拟线路的固定点数。
