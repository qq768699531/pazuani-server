# 妖魔讨伐的好友协战结算

[官方玩法说明](https://www.racjin.co.jp/pazani/howto/index.html)确认妖魔讨伐支持多人合作。以下请求和显示顺序来自用户提供的 Android 6.3.0 客户端，活动数值沿用[讨伐设定](CHALLENGE_BATTLES.md)。

## 讨伐角标

MyPageRaidResult_methods.txt 第 830–843 行读取 BigBossResultResponse。第 487–498 行把 `activeBoss` 直接写回 `campaign.bigBoss` 并要求刷新显示。MyPageCockpit_methods.txt 第 852–854、1259–1261、2100 行起将该数值传给 SetActiveBigbossDisp 并更新底栏的 `txt_youma_number`。

服务端按发起攻击的玩家计数。个人目标占一个名额，每个还活着、未逃跑、已向好友求援的妖魔各占一个名额。击杀好友妖魔后应减去该目标，玩家自己的名额仍然保留。首页和结算读数均不触发个人妖魔生成，打开讨伐面板时才开始计时。个人目标自动补位是项目规则。

## 战斗中发现者切换目标

INetReqBigBossResult_methods.txt 第 19–39、56–67 行只发送伤害和幻玉倍率，回读 BigBossResultResponse。dump.cs 第 73102–73110 行将讨伐成功、失败和逃跑定义为 1、2、3。MyPageRaidResult_methods.txt 第 1514–1535 行从响应中的 `bossParam` 读取妖魔等级、名称和属性。服务端据已扣斗志的开战记录识别原目标。

发现者在好友提交结果前可能已击杀妖魔，或妖魔已逃跑。发现者刷新列表生成新目标时，上一只妖魔的最终状态保存在讨伐履历中。协战结果按原编号核对这条记录，沿用尚未刷新时的结算规则。已被击杀时回成功，已逃跑时回逃跑，迟到的攻击不增加伤害、积分、钱和经验，也不影响新的妖魔。只保留上一只目标。超过这个范围且无法核对编号时，继续拒绝结算。未找到原服这一时序下的奖励资料。

[双存档签名测试](../tests/test_raid_coop.py)验证角标、发现者击杀后刷新、逃跑后刷新、好友重发结算及新妖魔体力。

## 同时提交伤害

MyPageRaidResult_methods.txt 第 120–145 行在尚无结算回包时，以当前战斗的累计伤害发起结算。请求没有妖魔编号，因此仍须按已扣斗志的场次定位目标。两名玩家同时提交时，临时 MySQL 的死锁记录显示，一方正锁定妖魔节点，另一方在重写这些节点时等候相邻记录的间隙锁。现在先通过只读快照查出发现者，按账号顺序锁住双方存档，再重新读取场次，核对发现者和返回键后结算。重发已结算场次仍使用原收据。

[双人并发测试](../tests/test_raid_coop.py)让发现者和好友同时对 500 体力的妖魔各提交 350 伤害。履历只计 350 和 150，双方重发各自收到原回包，两个返回键均失效。

## 协战履历头像

MyPageRaidHistory--NestedType--Panel_methods.txt 第 175–191 行的 setIcon 直接读取 leaderModelID 创建头像。履历与展开的当前队伍共用 StockChara.getModelId（0x6D750C）的显示选择顺序，优先换装，其次为已生效的觉醒模型，最后为基础模型。[签名测试](../tests/test_raid_live.py)在隔离定义中指定换装，核对求援、好友出手、换会话重读履历和取消换装后的头像与伤害。
