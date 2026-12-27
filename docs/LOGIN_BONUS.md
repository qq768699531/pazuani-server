# 004 登录奖励

[官方问答](https://www.racjin.co.jp/pazani/help/c.html)说明每月 1 日零点重置，未说明时区、逐日奖励、溢出或累计档位。以下日程与发放规则由用户指定。没有恢复原服奖品表。

## 配置与领取

后台「登录奖励」按 UTC 自然月独立维护。初始无配置。每月需完整填写 28 至 31 项，按当月实际签到次数领取，漏登不重置。保存校验整月版本，清空停发，修改不会补发或重置签到。独立表 login_rewards 保存奖励，玩家活动记录保存当日、月次数和累计次数。

仅完成教程后可领取。未配置、教程未完成或同日重复登录时，领取入口返回无更新，绝不发奖。未配置或教程未完成时查看返回 503。登录和查看均不发累计奖励。首次领取与当日记录在一个事务中完成。友情点最多发至已有上限，满额也计签到。两和魂玉超出钱包范围时整份投递未读邮件，登录响应不再声明直发，仍计签到。余额足够容纳附件后可通过[邮件单领和批领](MAIL_LIVE.md)入账。未找到原服登录溢出转邮件的公开依据。

## v63000 ARM64 核对

- MyPageLoginEventWinTask 在 0x67A1C4 传 0，MyPageOtherLoginBonus 在 0x605A5C 传 1。INetLoginBonusItemGetParam.req 在 0x6C8DF0 读取 rmode。登录在 0x67A310 读取次日秒数，再于 0x67A334 判断 usedSheetNo 非负。负数跳过更新，0 表示新手页。普通页按项目规则从 1 编号。
- MyPageLoginBonusUI 只有六个格子。0x67A418 使用 countLogin 减一盖章，0x67A6FC 和 0x67A71C 按相同下标读取数量和图标。查看在 0x605F64 比较盖章数。服务端把月次数换算为当前六格内次数，尾页不足时取当月最后六项。countLoginTotal 保留跨月总次数。
- 0x67A900 检查奖励对象，空对象跳过弹窗。0x67A918 的分支表只接受 1 至 6。4 在 0x67ACE8 取图标 4，0x67AD20 调 ReqMoneyAdd。5 在 0x67ADE4 取 commonVar00 交给 SetFriendPointBonusParams 显示当前点数。6 在 0x67AEA0 取图标 183，0x67AED8 调 ReqAnitamaAdd。登录格按 UI_icon_item 图集使用钱箱 4、绿色 F 标记 1000、魂玉 183。F 标记为项目配图选择，未取得原服返回值。
- 单封请求在 0x6BE5FC 读取 MailPackage.uid，0x6BE6F4 存放响应，reduceNewMail 在 0x5D2790、0x5D27AC 按正增量更新两和魂玉。批量请求在 0x6BE890 存放响应，openAllMail 在 0x5D1FDC、0x5D1FF0 更新同两项。两个分支更新 MAIL 标志，均未确认友情点附件或对应余额更新。
