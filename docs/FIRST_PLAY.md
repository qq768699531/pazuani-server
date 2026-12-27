# Android 6.3.0 新档与教程

## 服务端验收

从创档进入首战，在重建服务后领取教程黑卷，使用该卷抽取已配置武将并进入物语 101。对应 [启动到抽取](../tests/test_update_mobaname.py)、[首战和重播](../tests/test_tutorial_live.py)、[黑卷并发](../tests/test_black_scroll.py)。三者都使用正式签名分派和临时 MySQL，测试名单只在隔离库启用。

| 阶段 | 客户端证据与服务端行为 |
| --- | --- |
| 初选 | [创档事务](ARCHITECTURE.md)按选择保存 1、5、9 中的一人。重试初始化不重新授予。 |
| 重播 | FirstPlayDirector 0x789C58 新建空队伍，0x789D08、0x789D30 依次按相同下标读取 firstTeamList 和 stockCharaList，0x789D48 调用 List.Insert。首人位置只能是 0。重播另选武将只用于本次演示，0x78A208–0x78A244 区分重播和首次初选。两者都取新教程序列，助战沿用存档初选。 |
| 进度 | INetReqTutorialProgress.callback 写入 progress、new_tutorial。GlobalWork.isNewTutorial 0x730B3C–0x730B84 检查重播、教程标志和完成值 9。首页和进度口都按待教程状态返回标志。MyPageBattle 0x5B75C8–0x5B75D4 仅提交 FORMATION_1。其他枚举存在于 dump.cs 第 83526–83540 行，没有找到逐级写入请求。011 只接受整数 1，拒绝直接写入 8、9。 |
| 重进 | TitleDirector 第 836–850 行可调用 FirstPlayDirector.SetInitStepTutorial。后者第 17–21 行设置步骤 23，对应 dump.cs 第 27976 行 INIT_SAVEDATA。第 516–533 行从初始化进入 INetNewTutorial。若首战已结算但未领奖，允许重复确认该场免费士气和上报结果，不恢复已失效的战斗返回键。 |
| 出战 | request_new_tutorial 的单波配置沿用[用户指定规则](ARCHITECTURE.md)。读取序列时保存个人返回键。GameDirector 0x78D6C0–0x78D6E0、0x78E0D4–0x78E104 将单敌末波分流。战斗副本使用普通敌军类型 1，避免误走讨伐。GamePuzzle 0x524170–0x5241A0 检查 BIG_BOSS=2 才发 useBp，普通路径 0x525130–0x525144 写 use_stamina=-1。 |
| 结果 | MyPageResult 0x5EB8A8 判断教程是否完成，未完成跳至 0x5EEBE8。0x5EEBF4–0x5EEC10 构造 INetReqBattleClr，传 b_survival=2、b_sugoroku=0，跳过 0x5EFC64 的 026。按 btlclr_json 的 area_id 匹配已生成的首战。MyPageDirector 0x5C8AC8–0x5C8AF0 仅在结果有效且 m_resultBigBoss 为真时走讨伐结算。028、108 保留关闭。 |
| 领奖 | MyPageResultFriendRequest.Start 0x5F7240–0x5F72A4 写 GIFT=8，MyPageBattle.Start 0x5B65CC–0x5B6600 进入领奖窗口。0x5B754C 识别重播并跳过领取，首次于 0x5B8888 调用 INetReqTutorialClear。请求只含身份，成功不读取正文。 |
| 物品 | MyPageBattle 0x5B8CE8 取 itm_id=22。0x5B7CEC 取教程消息 79 作为标题，0x5B7D04、0x5B7D28 取首页消息 539、540。0x5B7DAC 使用道具图标。零起算对应 tutorial_msg.txt 第 80 行及 mypage_msg.txt 第 540、541 行，实际奖品为黒の巻物。旧的第 514 行召集令状没有被该处引用。[抽取消耗规则](GUIDE_030.md#075078-黑卷抽取)与库存 22 对齐。 |

原版定位取自所提供的 Pazuani-6.3.0 ARM64 libil2cpp.so、dump/dump.cs 和 unity-export 下 Resources/message/japanese。未运行游戏客户端。

## 推断和缺口

[官方玩法页](https://www.racjin.co.jp/pazani/howto/index.html)、[原服帮助](https://www.racjin.co.jp/pazani/help/c.html)和[法米通早期实测](https://app.famitsu.com/20130213_128457/)可区分普通合战士气与妖魔讨伐斗志。未查到同版新手发放表或重试规则。下列为本次按用户要求推断的项目行为。

- 采用一次性免费首战。存档初选与重播选将分离，符合[玩家回忆 A10](V63000_PLAYER_FEEDBACK.md)。同一场重试复用返回键，确认士气时不扣费，不发未证实的金币、经验和掉落。重播与普通关区域号相同时按最近取到的序列区分士气确认，协议没有传单场编号。
- 首战结算保存 8，重试不再推进。要求有对应教程的 START 和 END 回执、已结算首战和领奖进度后才可完成。回执表明客户端上报了事件，无法独立证明完整播放或战斗胜负。若战后回执丢失，仍须补交该回执。重播不改变已完成进度。
- 完成和发放一张黑卷由同一事务处理。原版窗口证明道具种类，单张数量按指南一次单抽推定。缺定义、使用类型冲突或余额溢出时不能完成。重复提交已完成状态不重新发放。未证实的扩容券和额外武将不发放。
- 普通关卡、活动排期和正式奖励表不能由教程推导。物语按[项目排期](STORY_V63000.md)开放。普通合战须有[独立关卡配置](BATTLE_LIVE.md)，活动和未核实付费线路保持关闭。
