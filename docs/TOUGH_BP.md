# 强敌战的斗志恢复回包

## 中断后重新选择

Android 6.3.0 的 MyPageToughEnemyTop_methods.txt 第 1020 行保存难度，MyPageToughEnemyConfirmation_methods.txt 第 849–854 行选定斗志档位。MyPageToughEnemyStart_methods.txt 第 113–122 行取当前区域、助战和攻击倍率，INetReqToughEnemyEventStart_methods.txt 第 27–55 行写入请求。GamePuzzle_methods.txt 第 3498 行另行创建扣斗志请求。TitleDirector_methods.txt 第 159–170 行按返回键检查结果决定是否可恢复。

按项目既有的[未扣斗志战斗规则](BOARD_EVENTS.md)，同一选择重发复用序列。未扣斗志时重新选择难度、倍率或助战，成功创建的新序列替换旧场次，旧返回键随之失效。已经扣斗志时只能恢复原场次，重复确认不再扣费。原服保留场次的策略未核实。扣斗志请求只有点数，没有场次键，服务端只能按当前选择校验点数。

[签名测试](../tests/test_tough_bp.py)复现初级未扣斗志时改选中级返回 2500 的问题，覆盖再次调整倍率、旧键失效、扣费后换关拒绝、恢复与幂等扣费、结算后各难度血量独立。

[2024 年强敌战玩家记录](https://note.com/4ramak1/n/n3738307aaa79)记载了四种难度和击杀奖励。[法米通 2013 年试玩](https://app.famitsu.com/20130213_128457/)记载妖魔讨伐的斗志每小时恢复一点。该记录早于 Android 6.3.0，未说明强敌战的协议。强敌战沿用项目已有的共用斗志和恢复配置。

## Android 6.3.0 客户端

1. MyPageToughEnemyConfirmation_methods.txt 第 715、848–854 行从准备响应的 `m_bpRates` 中选择档位，写入 `GlobalWork.m_toughEnemyBpRate`。INetReqToughEnemyEventStart 发送所选攻击倍率。GamePuzzle 在 0x524ED0 发起斗志确认，INetReqToughEnemyUseBp_methods.txt 第 24–32 行写入整数字段 `useBp`，值为所选档位的 `m_point`。
2. dump_project/Assembly-CSharp/INetReqToughEnemyUseBp.cs 声明了仅含一个整数 `m_bp_rec_all` 的 CUseBattlePointResponse。原生回调在 0x6C41EC 检查响应正文，0x6C4220–0x6C4228 判断 `m_recoverFlag` 是否等于 1，0x6C4254 调用 JsonMapper.ToObject&lt;INetReqToughEnemyUseBp.CUseBattlePointResponse&gt;（dump.cs 第 82616–82617 行）。返回值大于零时，0x6C4278–0x6C4298 读取系统消息 133–135。该分支能确认字段与正值条件，不能单独证明秒数单位或通知实际送达。

## 服务端

与讨伐、双六和觉醒使用相同的恢复规则。首次确认按选择的档位扣斗志，返回距离回满还需的秒数。当前场次未结算时，重发相同确认只更新自然恢复并重新计算剩余时间。已满返回零。请求档位与开战档位不符则拒绝，余额保持不变。

[签名测试](../tests/test_tough_bp.py)从准备页选择两点斗志，以固定时间验证首次确认、重发、恢复一点和全部回满，并从首页复查余额。
