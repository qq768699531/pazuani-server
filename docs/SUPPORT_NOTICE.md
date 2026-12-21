# 006 助战通知（暂缓）

用户决定等 066 `request_support_bonus.php` 有真实结算来源后，再一起开放 `request_support_notice.php`。两条线路均保持关闭。

## Android v63000 依据

以下方法文件位于 Pazuani-6.3.0/evidence/unity-recovery/cpp2il-recovery/types/Assembly-CSharp/method_dumps。

- `MyPageNews_methods.txt` 第 212–226 行在主页发起请求，等待结束并检查错误。`INetReqSupportNotice_methods.txt` 第 9–46 行使用通用会话、用户和设备参数，回调解析 SupportNoticeResponse。没有通知编号或已读回执。
- `MyPageNews_methods.txt` 第 93–106、295–367 行结合 unity-export/ExportedProject/Assets/Resources/message/japanese/mypage/mypage_msg.txt 第 494–501 行，确认弹窗显示自己帮助过的好友数 friendNum、流浪人数 wandererNum，分别有两类都有和仅一类的文案。getPoint 是获得的友情点，nowPoint 是当前余额并写回主页 friend_p。gachaPoint 表示距离抽卡还差的点数，点数足够时另有提示。
- `MyPageResultFriendRequest_methods.txt` 第 127–131、176–192 行和 `INetReqSupportBonus_methods.txt` 第 27–45 行显示战后另发 myId、tgtId、isFriend、point 并读取 friend_p_add。仅凭借用方的回包无法确定被借用方何时入账、奖励数值、重复助战限制或人数去重方式。

## 与 066 联调时执行的项目规则

- [旧模拟逻辑](../backend/account/game_views.py)把 helpers、wanderers 和 support_pending 累计在借用者名下。不能把这些计数当作武将被别人借用的依据。先核实战斗与双方身份，确认发奖及计数规则，再为被借用者生成真实已入账通知。
- 用户指定在同一事务中读取并消费一批通知，并发请求至多一次取到该批。提交后断线可能漏看弹窗，重试不补发点数，已到账余额不丢。事务回滚须保留通知。[旧处理](../backend/account/signed_player_routes.py)在响应前清零三个计数，没有客户端送达确认。
- 用户指定免费次数与点数独立。gachaPoint 按普通友情单抽点数单价减实际余额计算，最低为 0。使用[单价配置](../backend/database/gacha.py)，不抵扣免费次数。旧处理固定返回 0，开放前须替换。
