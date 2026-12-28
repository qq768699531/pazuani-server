# Android 6.3.0 普通合战掉落

适用于[普通合战](BATTLE_LIVE.md)。区域列表来自 `src/game/normal_campaign.json` 或运行目录的 `battle_v63000.json`。物语、教程、讨伐、生存战及总大将捕获有各自的流程，不通过这里发奖。

## 原版证据

- [Racjin 官方问答](https://www.racjin.co.jp/pazani/help/c.html)确认各合战场可取得进化素材，并推荐周一到周五分属性的活动战。没有给出普通战逐关掉率。
- [2012 年 APK.TW 玩家实测](https://apk.tw/thread-123515-1-1.html)记载三人坊主、冬之军势和岚之军势曾掉落银达摩，分别获得僧正、冰武士、岚武士。玩家把银色对应到四星，红色对应到三星以下。[Mobile01 同期讨论](https://www.mobile01.com/topicdetail.php?f=676&p=3&t=3005028)将丸、木、枝列为较常见的进化素材。[法米通 2013 年觉醒合成说明](https://app.famitsu.com/20130419_154266/)确认足轻、弓兵等普通武将也可用于觉醒。早期资料不能证明 6.3.0 的精确概率。
- 以下行号来自本地提供的 `Pazuani-6.3.0/dump/dump.cs` 与 `evidence/unity-recovery/cpp2il-recovery/types/Assembly-CSharp/method_dumps`，地址来自同版 ARM64 `libil2cpp.so`。只做静态核对。

| 环节 | 客户端如何处理 |
| --- | --- |
| 生成序列 | `NetworkManager_methods.txt` 第 366–391 行提交区域、助战与模式。`INetReqBattleSequence_methods.txt` 第 49–67 行读回 `BattleSequence` 及返回键。`dump.cs` 第 72330–72364 行给出 `BattleParam.drop_array` 偏移 0x28，普通战每项为 `DropInfo(type, slot, val1, val2)`。 |
| 击破与记录 | `GameCockpit` 0x7B384C–0x7B39DC 按敌军槽位匹配，分派图标类型。普通战分支 0x7B3BA0–0x7B3BE8 调用 `ResultData.AddItem(type, itemNo, charId, charLv)` 并创建掉落表现。0x734238–0x734280 在已有十项时拒绝继续写入。 |
| 武将 | `type` 为 1、2、3 时传入 `(type, -1, val1, val2)`，后两项为武将 ID、等级。`GlobalWork.ItemIconType` 第 83274 行起给出普通、稀有、超稀有达摩。 |
| 素材 | 0x7B39E0–0x7B3A6C 及跳表 0xDEDB2A 将 5–44、66–138、148–179、184–188、190、201–207 分到素材路径。普通战传入 `(type, val1, -1, -1)`。`type` 是素材图标，`val1` 是物品编号，服务端以 -1 填写未使用的 `val2`。 |
| 通关 | `INetReqBattleClr_methods.txt` 第 19–68 行写入 `btlclr_json` 内的区域及外层模式字段，未上报掉落清单。`dump.cs` 第 71986、72517 行给出响应和素材字段。`MyPageResult_methods.txt` 第 5013–5086、5240–5244 行分别处理武将与进化素材。 |

`UICommonCharaListIconItem_methods.txt` 第 561 行起用图标号构造 `item_编号`。对照同版 Unity 导出目录 `Assets/GameObject/UI_icon_item.prefab` 与 `Assets/Texture2D/UI_icon_item.png`，1、2、3 为红、银、金达摩。炎、岚、冰的图标分别从 5、13、21 起，每组八个依次为丸状物、枝、树、鬼面、家纹、魂、印笼、酒壶。名称与图像的配对参考了仓库武将资料中的进化配方。服务端的素材 ID 与图标号分开维护，详见 `src/database/evolution_materials.py`。

## 当前配置和推断

6.3.0 的 `MyPageBattle_methods.txt` 第 925–945 行并行启动区域预览与剧情请求，`INetReqMyPageBattleStart_methods.txt` 第 57–70 行将预览解析为 MyPageBattleResponse。进入战斗后另取 023 序列。为避免预览给出无法生成的素材掉落，新预览和新序列都用同一份素材定义及上述图标范围校验。素材未发布或图标不适用时，两个请求均返回协议错误 400。提前拒绝是项目的配置校验规则。预览不抽取掉落，已建立的场次继续复用快照。

用户授权在原版资料不足时先推断可玩的行为。以下概率、等级、防重试和容量规则采用项目方案。首个区域 2001 的配置如下。

```json
{
  "drops": [
    {"wave": 1, "slot": 0, "char_id": 21, "chance": 100},
    {"wave": 2, "slot": 0, "material_id": 1001, "chance": 100},
    {"wave": 3, "slot": 0, "material_id": 1011, "chance": 100}
  ]
}
```

- `drops` 可省略，省略或空数组均无掉落。波次从 1 起，主将槽位为 0，随军槽位按该波 `companions` 顺序从 1 起。GameCockpit 在 0x7B384C 读取 DropInfo.slot，0x7B38CC–0x7B38DC 对照当前敌位，未匹配时继续遍历。每波每个实际敌位至多配置一项，每场最多配置十项。两种 ID 只写一种，所有值均须为整数。`chance` 取 0 至 100。
- 原服同波多敌的概率算法未查到。项目按每个敌位独立判定，预览 `drop_drm` 与 `drop_item` 分别显示本波至少掉一个达摩或一份素材的概率。例如两名敌军各 50% 掉达摩，同波另有一名敌军必掉素材，预览分别为 0.75 与 1.0。见[同波随军签名测试](../tests/test_battle_drop_slots.py)。未配置的随军不会增加掉落。
- 默认首关每次掉落 1 级熱血足軽、炎丸薬和嵐丸薬。其他武将的配置概率为每波 33%，按先前玩家记录显示红、银达摩。显式配置五星以上武将时推断使用金达摩。没有按敌军列表自动生成奖励，也没有把捕获总大将转换成直接发卡。
- 每个账号、区域、波次和敌位独立判定。首次取序列时保存判定值，切换区域再回来不会免费重抽。首次扣士气时消费判定记录，已扣费的战斗保留原序列。只按服务端已扣费场次中的 `drop_array` 结算，每项只发一件。重复请求和并发通关均不能多领。
- 生成序列时核对武将可用性及已发布的 `gift_materials` 定义。扣士气前和结算时复查图标、武将定义、武将总容量与逐种素材的合计上限。定义缺失、库存属性冲突或容量不足时报业务码 400。结算失败时本次事务整体回滚，保留已扣费场次，清理库存或恢复定义后可重试。
- 武将使用正式库存序号、首次获得标记及历史发现记录，素材进入进化素材库存。结算按波次分别返回 `chara_array`、`first_flag` 与 `evo_item_array`。客户端没有提交可独立证明每波已击破的战斗记录，服务端依赖已扣费场次与同区域通关请求。

## 普通合战武将的自动处理

Android 6.3.0 的 `StockChara.auto_sell_awake_ret` 位于 0x10。`MyPageResult.init_get_item_icon` 在 0x5F19CC–0x5F19E0 读取该标志并传给 `add_chara_icon`（方法转储第 5096 行），0x5F4A98–0x5F4AA8 将它设置到武将图标。`MyPageCommonDarumaResult.SetData` 在 0x5C5A84–0x5C5A98 同样传给 `SetChara`，后者在 0x5C69E0、0x5C69F8 据此切换显示。客户端由此可确认结算仍须包含被自动处理的武将。

未查到同版本的服务端处理顺序，沿用项目召唤规则。普通合战仍按完整掉落检查容量，已扣士气的场次在通关时按波次创建实例，再读取该玩家此武将的当前设置。自动出售按实例售价和魂玉值分别入账，`get_money` 只列战斗奖励。自动觉醒按序号选择据点内首个可觉醒的同形态实例，免手续费。无可用目标时保留掉落。同一场第一次获得的武将可成为后续同款掉落的觉醒目标。实际消耗的实例才返回 `auto_sell_awake_ret=true`，保留序号、首次获得和图鉴发现记录。掉落、消费、入账和场次核销共用事务。觉醒活动、邮件、剧情奖励和总大将捕获不套用这条规则。

“登用の達人”对达摩概率的增量可叠加。“訓練の達人”影响进化素材，仍按编队中当前生效的最高倍率处理。取整及生效时点为项目推定，见[曜日合战](WEEKDAY_BATTLES.md)。

### 登用の達人

[2012 年玩家整理](https://www.mobile01.com/topicdetail.php?f=676&t=3005028)分别列出上杉謙信、石田三成的登用能力和武田信玄等人的训练能力。[2013 年法米通攻略摘录](FAMITSU.md)记载多个登用能力可以叠加，[2024 年第 71 回双六记录](https://note.com/4ramak1/n/nafc99a29647f)再次提到同时使用 Lv5 与 Lv6 后，上级猫仍偶有空掉。

Android 6.3.0 的 dump.cs 第 30864、71591 行给出 PuzzleSkillType.DARUMA_DROP_UP 索引 7 和 em_cnat_dropdaruma。GameDirector.getAbilityParam 从出战对象的 StockChara.skill 读取生效技能，见[加护资料](GRACE_LIVE.md)。服务端仅在已有达摩概率的玩法按开战时的实际编队计算，未将这一规则扩展到总大将抽选、素材、加护掉落或未配置达摩的活动。

原服各等级倍率、叠加算法和助战范围无法查证。按用户授权暂沿用项目普通能力每级增加 5% 的估值，限资料明确的 Lv1–5，已内置的武将技能 Lv1、2、3 分别为 1.05、1.10、1.15。加护仍按自身等级每级 1% 计算。出战编队内这种能力的增量相加，包括[实际借用的助战队长](HELPER_REWARDS.md)。例见[强化猫合战测试](../tests/test_cat_battles.py)，長尾景虎、上杉謙信、石田三成同时出战，50% 基础概率乘 1.30 后为 65%。最终向下取整并封顶 100%。

## 验证

临时 MySQL 的 `tests.test_battle_drops` 覆盖签名请求、排期变更、伪造清单、换区、容量、定义撤下、并发、素材出售、武将合成及合成后图鉴状态。`tests.test_normal_campaign` 使用新库的默认区域和素材，验证重复开战及逐关解锁。测试均在服务器完成。
