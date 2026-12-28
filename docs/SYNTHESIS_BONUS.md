# 武将强化的大成功和费用折扣

普通强化一次可使用一到五个素材。每次提交整批判定一次大成功。命中时新增经验乘 1.5，向下取整，已有经验不变。强化折扣活动单独影响费用，按整批总价打折并向上取整。两者可以同时发生。觉醒和加护合成不参与。

## 依据

- [2012 年 Mobile01 玩家攻略](https://www.mobile01.com/topicdetail.php?f=676&t=3005028)将同属性加成与大成功分别记为 1.5 倍。[第三页实测讨论](https://www.mobile01.com/topicdetail.php?f=676&p=3&t=3005028)说明一次投入五个素材只有一次大成功机会，分批强化可分别判定。未查到 Android 6.3.0 的原服概率和折扣排期。
- 用户提供的 6.3.0 客户端中，INetReqCharaSynthesis.req 发送 synth_json。dump.cs 第 72011 行的 SynthesisResponse 依次包含 new_param、bonus_id、new_ryo。ARM64 MyPageCharaPowerUp.Update 在 0x562050–0x562068 保存新武将并把 bonus_id 与 1 比较，相等时才设置 m_demoBigWin。MyPageCharaPowerUpResultTask_methods.txt 第 100–107 行按该标志调用 SetBigSuccess，MyPageCharaPowerUp_methods.txt 第 783–790 行用 new_ryo 刷新余额。
- MyPageChara 在 0x549A34–0x549A54 读取 synCamData.enableFlag 和 rate，传给 0x549B60 的 SetPowerUpSaleCampaign。MaterialList 在 0x75103C–0x751048 保存开关和倍率。CalcCompositionMoney 在 0x7510F8–0x75113C 按基础费用、主将等级和材料数量求总价。0x751140–0x7511A4 在开启活动时把总价和倍率转换为单精度，相乘后向上取整。CalcCompositionExp 在 0x751340–0x751398 逐个调用 Rarity.CalcPowerUpExp 累加经验，没有读取折扣字段。

## 项目推定

大成功概率暂定 10%。强化费用倍率在[曜日活动](WEEKDAY_BATTLES.md#强化活动)开启时暂定 0.5，平时 1.0。开关与倍率由服务端提供。确认强化时按服务器当前活动判定，过期后即使此前已打开选择页也会恢复原价。大成功倍率沿用早期玩家记录，普通强化的等级上限和溢出处理见[强化经验上限](GROWTH_LIVE.md#强化经验上限)。

## 验证

[签名测试](../tests/test_synthesis_bonus.py)固定随机边界分别验证命中与未命中。五名同属性足轻各计 150 经验，大成功时合计 1125，下一次普通强化后为 1275。相同材料不能重复提交。三份单价 101 两的材料打半价后整批扣 152 两，过期复核原价。[曜日测试](../tests/test_weekday_battles.py)通过三场实际合战解锁折扣，分别核对普通强化和大成功时的库存经验、响应余额与实际余额。
