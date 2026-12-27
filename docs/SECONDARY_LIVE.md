# 6.3.0 首页、任务、武将操作与邀请

## 首页

MyPageResponse 和 MyPageCampaignResponse（dump.cs 第 71783 行起）、MyPageDirector 的活动入口和 MyPageCockpit.SetActiveBigbossDisp 决定活动编号和可见讨伐数。读取首页时在同一存档快照中取友情点、已发布卡池、活动资格和好友求援。读取不会生成首领或开始计时。首次点开讨伐列表才创建个人遭遇。教程中不展示这些活动，缺失探索地图时不报探索入口。详见[讨伐与挑战](CHALLENGE_BATTLES.md)和[棋盘活动](BOARD_EVENTS.md)。

## 任务表

- MyPageHomeMission.missionInit（0x598F68）、MyPageUIMission.setMissionData（0x59C00C）处理位置 0–8。dump.cs 第 74677–74728 行的 MissionUserData 和 MissionUserMissionElementData 对应页和单格。INetReqMissionUserDataUpdate 第 25 行起逐项发送八个 `em_mission_line_status_N`。INetReqMissionElementDataUpdate 第 37–69 行发送编号、进度、配额和领取状态。
- [任务实现](../src/game/missions.py)只接受服务端扣士气并结算的关卡记录。战后接口没有场次编号，按该存档最近的结算记录接收一次。相同上报重试不会重复计算，冲突数据拒绝。教程和剧情不会推进任务。格子确认必须匹配当前页，客户端不能通过回写达成数取得额外奖励。战斗过程仍由客户端运行，服务端无法独立核实连锁、击破与消珠次数。
- 客户端 `mypage_msg.txt` 第 777–791 行说明 1、3、5 列和全达成后通过邮件领取。暂定单张三乘三任务表，以三连锁、一次必杀、一次击破、六色各五颗为目标。最大连锁取最高值，其余累计至配额。按第一关 100 两为单位，四档各发 100、200、200、300 两。进度和邮件在同一事务中提交。全达成换表后更换任务编号，不能用旧确认更新新表。以上配额、金额、任务名及换表规则是项目推断。

## 武将与外观

- INetReqUserStockCharaSettingUpdate 保存武将种类级别设置。`mypage_msg.txt` 第 907–912 行说明自动出售与自动觉醒互斥。MyPageCommonDarumaResult.Obj.SetChara 和 MyPageResult.add_chara_icon 读取 `auto_sell_awake_ret`。普通抽取和合战掉落仅处理刚发放的实例。按已有项目规则，自动出售按单卡售价入账，觉醒按实例序号选首个可用同款目标，免手续费，无目标保留新卡。设置不触发批量清库存。
- MyPageCharaCostumeChangeTask 第 230、239、544、889、929、987 行和 INetReqCharaCostumeList 确认模型列表及当前外观。仅有实际持有的实例可操作，模型列表限基础和已配对的外观，协议序号按客户端下标处理。取消恢复默认。未接换装支付。
- MyPageCharaKagoHouju 第 2645–2700 行、INetReqGraceEquip 第 37–45 行和 INetReqGraceHojuSynthesis 第 31–69 行按武将实例和 JSON 字符串传入加护列表。[玩家加护资料](https://www.taptap.cn/moment/294808331845896209)可辅助理解属性效果，不能确定全部配方。暂只对实际具有槽位和加护的实例开放排序。合成要求两个不同且可消耗的素材，校验效果来源、保护状态与槽位，失败整笔回滚。未取得合法素材定义时不会自动创建宝珠。新服仍缺完整宝珠来源及效果表。
- 独立合成活动查询与武将页使用[同一周期和倍率](WEEKDAY_BATTLES.md)。`request_CharaParameter` 读取已发布定义，不创建武将。

## 社交与不可达分支

[原服帮助](https://www.racjin.co.jp/pazani/help/c.html)记录邀请 ID。NetworkManager.RequestInviteCode、INetChkInviteCode 和 INetReqAddInviteMobatomoList 第 16–69 行提供协议依据。使用存档公开号查找邀请对象，不接受本人。SDK 上报 `mobafriend` 是 JSON 整数数组字符串。项目暂按 UTC 日对最多 100 个编号去重计数，不向外部用户发送邀请，不直接建立好友关系或发奖励。队伍查询复用[真实队伍数据](FORMATION_LIVE.md)。

`request_stock_add` 属于旧教程。MyPageChara.isGetTutorialBoss 在 0x549CE4 只对 POWER_UP（进度 4）检查武将 381 是否已持有。缺少时 0x549C2C–0x549C3C 才请求等级 13。MyPageCharaEvolution.Start 在 0x5519C8–0x5519D8 将初始 Step 设为 41，未进入 Step 0 的旧发放。当前[新版教程](FIRST_PLAY.md)从 1 进入 8、9，且模型与图鉴资料无法确证 381 的对应形态。关闭该入口，不把固定参数作为发放授权。

测试入口为 `tests.test_activity_home`、`tests.test_secondary_live` 和 `tests.test_weekday_battles`，使用签名请求、临时 MySQL 及隔离存档。
