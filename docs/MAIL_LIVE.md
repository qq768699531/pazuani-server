# Android 6.3.0 邮件单领与批领

069、070 通过签名入口领取当前账号的已投递邮件。支持文字、HTML、两、魂玉及一种库存道具。登录与礼包溢出邮件复用原有投递和余额记录。[双六过圈奖励](BOARD_EVENTS.md)可投递铜、银、金钥匙。未接入武将、进化素材或额外抽奖权益的邮件发放。

## 原版依据

- MyPageMail.connect 第 579–624 行选择打开单封、刷新库存、打开全部或翻页。INetReqMailOpen 第 17–58 行从选中 MailPackage 写字符串 `uid`，读取 MailOpenResponse。INetReqMailAllOpen 第 16–48 行只提交身份字段，读取 MailAllOpenResponse。字段布局见 dump.cs 第 73197–73230 行。
- MyPageMail.reduceNewMail 第 631–698 行仅对未读信减计数，调用 ReqMoneyAdd、ReqAnitamaAdd，然后按标志更新武将、物品、素材、抽卡提示和余额。
- ARM64 MyPageMail.openAllMail 在 0x5D1F58 清未读数，0x5D1FC4–0x5D1FF8 从响应 +0x10、+0x14 取两项增量，分别传给 0x5C4CF4 和 0x5C4FF4，再检查 +0x18 的抽卡提示。因此单领和批领只返回本次实际入账量，重读仍能看正文。更新余额请求单独返回当前总额。

## 服务器规则和未知项

每次按存档和邮件 UID 共同核对未读邮件及未领取附件。不同账号同号邮件、已读邮件或缺失正文的附件不会混入本次结算。领取凭据、已读标记与余额在同一事务保存。批领覆盖全部页。暂按一次提交的方式处理超限，任一余额放不下时整批保持未读，可先单领其他邮件，腾出余额后重试。

道具附件在领取时校验库存定义、用途与合并后的持有量。批领期间只要有道具溢出或货币超限，整批道具和货币一起回滚。单领成功时只有本次实际取得道具才返回 `updateItem=true`。原版批领响应没有这个字段。管理员玩家详情可查看 `item_id` 和 `item_num`，正文编辑不得改写道具和领取状态。

单领和批领都只检查未读邮件。为避免未领取的附件失去领取入口，后台不能把仍有两、魂玉或库存道具待领取的邮件标为已读。纯文本邮件与已领取邮件仍可调整已读标记，更改标记不会重置领取凭据。

**本版需要新建 MySQL 8 数据库与全新存档。** `mail_rewards` 保持 `(user_id,uid)` 主键并增加 `item_id`、`item_num`。没有道具时分别为 NULL 和 0。现有表不会因 `CREATE TABLE IF NOT EXISTS` 增加字段，未实现旧表迁移或旧库兼容。[显式结构检查](../src/database/mysql_store.py)会验证这两列的类型、可空性与默认值，拒绝仅支持货币附件的旧版表。新库初始化后，正式服务器启动时的 `database.player.initialize_saves` 会登记适用的 `item_master` 定义。双六物品附件的发放与并发领取见[独立签名回归](../tests/test_board_keys.py)。

[官方帮助](https://www.racjin.co.jp/pazani/help/c.html)可确认月度签到，未找到 6.3.0 邮件批领失败时是否部分成功的可靠资料。以上事务策略是项目推断。[玩家记录 C05](V63000_PLAYER_FEEDBACK.md)提及 300 封与无期限领取，未确认会顶掉哪类未读附件，暂不自动删除邮件。

[正式入口验收](../tests/test_mail_live.py)覆盖重新登录、跨账号、请求参数、跨页单领与批领竞争、余额超限后重试和孤立附件。[登录溢出](../tests/test_login_rewards.py)另验收投递与余额上限。
