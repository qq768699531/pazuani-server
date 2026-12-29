# 006 助战通知与 066 普通合战助战积分

006 `request_support_notice.php` 与 066 `request_support_bonus.php` 已随普通合战结算开放。借用者通关后提出 066 请求，服务端同一事务给双方入账，被借用者再通过 006 读取通知。仅查看候选、借入队长、获取战斗序列或扣士气均不会发点。

## Android v63000 依据

以下方法文件位于 Pazuani-6.3.0/evidence/unity-recovery/cpp2il-recovery/types/Assembly-CSharp/method_dumps。

- `MyPageNews_methods.txt` 第 212–226 行在主页发起请求，等待结束并检查错误。`INetReqSupportNotice_methods.txt` 第 9–46 行使用通用会话、用户和设备参数，回调解析 SupportNoticeResponse。没有通知编号或已读回执。
- `MyPageNews_methods.txt` 第 93–106、295–367 行结合 unity-export/ExportedProject/Assets/Resources/message/japanese/mypage/mypage_msg.txt 第 494–501 行，确认弹窗显示自己帮助过的好友数 friendNum、流浪人数 wandererNum，分别有两类都有和仅一类的文案。getPoint 是获得的友情点，nowPoint 是当前余额并写回主页 friend_p。gachaPoint 表示距离抽卡还差的点数，点数足够时另有提示。
- `INetReqBattleFriendList_methods.txt` 第 25–57 行发送 big_boss 并接收 drawList。原版 ARM64 `MyPageBattleFriendListTask.setPanel` 0x65B8A8–0x65B99C 分别使用 wanderer、point 显示身份和点数，point 不足 1 不显示，1–9 用 SMALL，10 以上用 LARGE。阈值只证实显示分组。
- `MyPageResultFriendRequest_methods.txt` 第 106–131、176–192 行和 `INetReqSupportBonus_methods.txt` 第 27–45 行显示战后另发 myId、tgtId、isFriend、point。原版 0x5F7470–0x5F74EC 将登录用户数字 ID、选中的好友 ID、wanderer 取反和所选候选的 point 传入请求。回包含 friend_p_add、friend_p_new、friend_p_max。协议没有场次 ID 或独立收据。
- [2012 年玩家记录](https://apk.tw/forum.php?mod=viewthread&tid=123515)记载客座武将胜利后可获得名单显示的点数，随后归零并逐渐恢复。另提及流浪人与好友可申请建立关系。未找到 Android 6.3.0 的具体数额、恢复曲线、被借用者到账时点或人数去重规则。

## 结算规则

用户指定两条规则。

- 服务端在同一事务内读取并消费一批通知，并发请求至多一次取到该批。提交后断线可能错过弹窗，重试不补发点数，已到账余额保留。事务回滚则通知仍可领取。
- 免费次数与点数独立。gachaPoint 取[普通友情单抽点数单价](../src/database/gacha.py)减实际余额，最低为 0。当前单价 100 点。

其余采用用户授权的推断，待原版资料补足后复核。

1. [普通候选](FORMATION_LIVE.md)只包括已审批好友和已登记的内置流浪人。每对借用者与助战者分别计时，好友最多 10 点，流浪人最多 5 点。使用后每满一小时恢复 1 点，`use_timer` 为恢复至上限的剩余秒数，`useCount` 为尚未恢复满时的 1 或已恢复满时的 0。首领战显示 0 点。重复借用 0 点候选不会重置恢复时间。
2. 取普通战序列时绑定账户、公开助战 ID、关系与点数。跨过整小时仍采用最近一次显示的点数。已扣士气的战斗成功结算后，将本场资格写入账号唯一待领取记录。[空服单人出战](FORMATION_LIVE.md#空服单人出战)的 -1 选项只允许一次 `tgtId=-1, isFriend=true, point=0` 确认，返回实际余额，不写积分、冷却或通知。其他非正 ID 清空记录。探索、双六、觉醒、强敌和生存也在首次付费胜利结算时写入。妖魔讨伐按已选择的助战行在收到战果后记录零点确认。物语与教程不创建此记录。
3. 正点数的 066 请求必须与存档和当前有效助战关系一致，伪造点数、借用自己、无通关记录或重复领取均返回业务码 400。服务端按双方账号固定顺序锁定存档，再读取待领取记录。实发金额不能高于已绑定点数，也不能高于当前可用点数。该限制避免上一场尚未领取时提前取下一场战斗序列而重复得点。
4. 交易提交时双方分别最多持有 99,999 点，066 返回借用者实际增加值、余额及上限。仅将被借用者实际增加的点数计入其待通知总额。同批次内相同借用者按首次领取时的身份计一人，多次到账的积分累加。读取通知只消耗该批次的计数，不改变余额。

066 未携带战斗返回键，同一账号仅保留最近一次助战确认资格。若客户端未发出 066 便完成下一场有助战确认的战斗，上一场未领取的资格会被替换。成功提交 066 后断线不影响双方余额，重复请求不会再次增加点数。

## 验证

`tests.test_support_live` 通过签名接口和临时 MySQL 验证好友与流浪人、扣费与通关顺序、无效身份、删除好友、双方独立上限、候选点数恢复、并发双向结算、重复领取、通知消费与事务回滚。`tests.test_wire_protocol` 另覆盖 006 的 HTTP 会话与初始友情单抽差额。

## 活动战后回调

`MyPageResult.Update` 在 0x5EEDF4 和 0x5F0A68 可进入 `MoveResultFriendRequest`。Android 6.3.0 实机验证探索遇敌战胜利后先发送 `battle_clr`，再上报 `quest_user_update_for_result`，离开奖励页时发送 `support_bonus`。即使选择单人选项，这一步也不能省略。缺少凭据会报 `DATABASE_NO_RESOURCE` 并要求返回标题。服务端在创建活动序列时固定助战状态，首次付费胜利才写可领取凭据。重复结算返回已保存的结果，不能再签发一次。双六和觉醒共用这条结算路径。

## 刷新候选与领取同时发生

Android 6.3.0 的候选显示与战后 066 请求见上文。G04、G08 问卷提及反复刷新候选，未说明断线重发策略。同步签名请求复现领取时刷新候选有一方收不到响应。读取候选前先锁本人存档，候选队伍使用同事务只读快照，正式借入时仍重验资格。

按用户本轮确认，友情点单独入账。领取成功后该资格已消费，原样重发 066 沿用已消费时的业务拒绝。重读战果只返回首次通关结果，不恢复已消费资格，不新增点数、通知或冷却。下一场开战不负责清理友情点。验证见 [双账号回归](../tests/test_support_live.py)。

## 战后零点确认

原服玩家记录和[问卷](V63000_PLAYER_FEEDBACK.md)没有说明借出者删档的行为。依据原包先确认再查询好友的顺序，零点时只锁本人存档，逐项核对未消费的出战记录，不向任何人写积分、通知或冷却。解除好友和删档在旧版签名测试中均触发 400。正点数仍检查当前关系。

PazuB 6.3.0 启动桥接包，隔离 MySQL。预置好友和剩余 10 HP 的妖魔，实际借用 100000001 出战，上报伤害 343。战果出现后删除借出者测试存档，再点 OK。实际顺序 mypage → support_bonus(myId=100000000,tgtId=100000001,isFriend=true,point=0) → num_stock_chara → check_friend → mypage → user_item → bigboss_top。余额仍为 37，确认记录已清空，讨伐点及幻玉各 11，底栏武将触发 mypage_chara。解除好友分支仅有签名测试。证据 artifacts/duo19/server60.log、B60helper、B60win、B60notice、B60bottom。
