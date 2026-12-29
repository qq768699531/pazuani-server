# Android 6.3.0 武将养成

本轮开放 `request_mypage_chara`、`request_synth`、`request_awake_synth`、`request_grace_synth`、`request_evo_chara`、`request_evo_chara_id`、`request_evo_compo` 和 `request_sell_evo_item`。沿用 `request_lvup_param`、`request_evo_item_stock` 和 `request_update_money`。早期测试使用独立 MySQL 8 和签名请求，未操作客户端。

## 客户端依据

- 原版 `MyPageChara` 把 `stockCharaList`、`awakeRaccoonDog` 和 `synCamData` 传入武将页面。强化、觉醒、加护分别经 `INetReqCharaSynthesis`、`INetReqAwakeSynthesis`、`INetReqGraceSynthesis` 发送 `synth_json`。主将和每份材料都按 `char_id`、`serial_no` 定位，`MyPageCharaPowerUp` 读取 `new_param` 和 `new_ryo`。同属性经验倍率、素材选择与费用见 `UICommonCharaList.MaterialList`。强化经验曲线和觉醒增长值继续使用项目配置。
- `MyPageCharaEvolution` 经 `INetGetEvoChara` 获取候选，经 `INetGetEvoCharaParam` 用 `em_id`、`awake_lv` 请求预览。ARM64 `MyPageUICharaEvolutionConfirm.SetStatus` 在 0x601698–0x601728 区分武将材料和道具材料。类型 2 使用道具图标，按同 ID 出现次数和 `num` 比较库存。0x601ca4–0x601cbc 从星级表读取偏移 0x30 的 `em_needmoneyev`，故升级参数也下发进化费用。
- 0x552a78–0x552b24 把进化前后 ID 和主将序号交给 `INetEvoCompo.Param`，逐项把 `item_type`、`item_id`、`sn` 送入 `add_material`。请求 `material_array` 是 JSON 字符串，重复材料保持多项。响应 `ryo` 直接覆盖用户余额。出售经 `MyPageCharaEvoItem`、`INetReqSellEvoItem` 传道具 ID 与数量，再刷新素材和余额。

## 来源和适用范围

- [2013 年初评测](https://app.famitsu.com/20130213_128457/)记载满级武将使用指定素材进化。[觉醒合成报道](https://app.famitsu.com/20130419_154266/)说明同款觉醒、等级转移和进化后保留部分觉醒值。[官方 FAQ](https://www.racjin.co.jp/pazani/help/c.html)说明按属性取得进化素材。后期的觉醒继承按 [FC2 的分星级记录](FC2.md) 处理。已取消以同款武将替代进化道具的旧试验配方。
- 按[御三家报道](https://app.famitsu.com/20130311_138354/)、[FC2 图鉴](https://puzani.wiki.fc2.com/wiki/武将No.001～060)、仓库已核对截图及纪念版映射，补全新库 1–12 和本轮普通合战掉落的 13 名武将。No.2 按已核定的纪念版名「修業中の慶次郎」显示，早期资料「修行中の慶次郎」也能匹配进化。名称、模型号、图鉴号和星级均匹配且双方互指才进入候选，再按当前发布的素材逐项过滤。
- 初选三系分别为炎、氷、嵐。[法米通的编号和进化关系](https://app.famitsu.com/20130311_138354/)同时列出 No.013–016 的聖系「茶々 → 光佐 → 本願寺・顕如 → 救世済民・顕如」及 No.017–020 的魔系「風魔忍者 → 風魔頭領 → 風魔小太郎 → 五代目風魔小太郎」。本轮对照 FC2、详情截图及纪念版模型，补上四个中间形态。光佐与本願寺・顕如的满级生命、攻击、回复使用[既有成长估算](../src/game/character_growth.py)，分别为 653、456、304 和 1307、808、474。光与闇的刀二级、三级分别对应同色增伤 10%、15%。[曜日初级关](../src/game/weekday_battles.py)可掉落两系起始武将，获取途径为项目推定。
- 五系升四星用同属性丸薬和枝各一，升五星用般若仮面两件及家紋一件，升六星用魂、印籠各两件及神酒一件。熱血足軽升为熱血隊長用炎丸薬一件。新库共匹配 16 条。详情见[素材和编号](STOCK_LIVE.md)及[六条新增配方的扣料测试](../tests/test_growth_live.py)。暂用项目道具主键、售价和统一 100 两进化费。材料没有武将序号，预览及回传约定为 -1。没有完整映射的配方不展示。
- 已知必杀按名称绑定。常时和各觉醒位按 `restore_fc2.slots` 分别写入，技能效果按既有 `ability` 和 `skill_effect` 映射，门槛沿用运行时规则。武将满级三围缺失时按同星级同等级上限的 FC2 成长倍率中位数推算，无样本则按初值。部分兵种必杀没有记录，仍沿用库内定义。以上估值和映射均为项目规则。

## 服务端约束

`UICommonCharaList.MATERIAL_NUM` 限定一次合成最多五个材料。寄存、收藏、带加护、在队的武将和初选实例均不可当作材料。加护合成必须配置槽位，未配置时拒绝。进化仅消耗匹配的道具和主将，保留收藏标记。[加护继承](GRACE_LIVE.md)按进化目标配置保留槽数和已装备效果。可能丢失槽位的进化会拒绝结算。

更新所有引用进化主将的队伍并校验编队费用。初选和教程记录不变。武将设置检查是否实际取得过初选，当前持有按所查询的武将与序号单独判断。进化只按存档实际觉醒值结算。历史发现、武将变化、素材扣除、队伍与余额同事务提交。重复请求缺少原实例时拒绝。素材出售按持有记录的价格结算。

### 同一武将的进化与出售

Android 6.3.0 的 MyPageCharaEvolution 第 602–694 行和 INetEvoCompo.req 通过 src_id、src_sn 选主将，带上目标编号和序列化材料列表，完成后用回包 ryo 刷新余额。MyPageCharaSell 第 338–457 行和 INetReqCharaSell.req 通过 chara_list 中的 chara_id、serial_no 选择出售实例，完成后读取 new_anitama。两条请求可能引用同一实例。[法米通的觉醒与进化介绍](https://app.famitsu.com/20130419_154266/)和玩家问卷没有说明这种请求重叠时原服的处理方式。

临时 MySQL 的[签名回归](../tests/test_growth_live.py)在进化选中主将、尚未扣料时提交同一实例的出售。此前进化先锁武将再锁存档，出售顺序相反，出售有时收不到响应。现在两种写请求都先锁本人存档。进化成功后，出售请求按原有实例不存在规则拒绝，余额只扣一次，材料和武将库存按进化结果更新。进化预览不占用这把存档锁。

### 强化经验上限

Android 6.3.0 的 `UICommonCharaList.MaterialList.CalcCompositionExp` 调用 `Rarity.CalcPowerUpExp`（ARM64 0x6D6C70–0x6D6CC4）。素材累计经验乘 `em_getexprate` 后截断，加上 `em_base_exp`。同属性再乘 1.5 并截断。[2012 年玩家攻略](https://apk.tw/thread-123515-1-1.html)也记载同属性合成效果更好。`MyPageUICharaPowerUpConfirm.SetStatus` 在 0x603688–0x603708 按当前经验和新增经验预览等级，最高显示到 `em_maxlv`。[法米通的早期评测](https://app.famitsu.com/20130213_128457/)说明满级后可用指定素材进化。上述资料没有说明原服是否保存超出满级门槛的经验。

项目据此推断，强化达到等级上限时，回包和库存只保留升至该级所需的累计经验。旧行为会让溢出部分在下次作为同属性素材时再放大。`SynthesisLimitTests` 通过区域 2001 获得七名熱血足軽，逐次将前一名作为后一名的材料。按新库规则，10 级上限为 1464 点。修正前最后两次累计经验为 1977、3115，修正后均为 1464。再作为慶次郎的材料时提供 2346 点。

`tests.test_campaign_evolution` 从建档和教程开始，通关 2001 共 15 次。将必掉的熱血足軽分为三组，每组五名依次强化出一名累计 1218 点经验的素材，再一次投入三名素材，使慶次郎达到 20 级、5719 点经验。继续通关 2002 和 2003 后完成首次进化。全程使用签名请求，无需额外发放资源。

回归入口为 `tests.test_growth_live`、`tests.test_character_synthesis`、`tests.test_evolution_inventory` 和 `tests.test_formation_live`。

## 强化和进化共用库存

Android 6.3.0 的 MyPageCharaPowerUp 第 478–502 行从所选素材组装 SynthesisChara。INetReqCharaSynthesis 第 25–60 行使用字符串 synth_json，结果页按 new_param 与 new_ryo 刷新武将和余额。MyPageCharaEvolution 第 602–624 行从进化预览组装请求，INetEvoCompo 写出 src_id、dst_id、src_sn 和字符串 material_array。两条路径都使用武将编号和持有序号定位实例。

[原服觉醒合成介绍](https://app.famitsu.com/20130419_154266/)和[玩家问卷](V63000_PLAYER_FEEDBACK.md)没有说明同时提交时的执行顺序。以下属于服务端事务处理，客户端不需要传新字段。强化、觉醒和加护合成先锁本人存档，再以共享锁读规则，与进化的存档优先顺序一致。签名测试 `test_evolution_and_powerup_competing_for_one_instance_settle_once` 让进化先取得存档锁，再提交以同一实例为材料的强化。修复前强化没有正常响应。修复后进化扣一次费用，强化收到材料不可用的业务错误，原强化目标的经验、等级和其他属性均未改变。

## 玩家武将的等级成长

Android 6.3.0 ARM64 的 StockChara.getHp、getAt、getRe（0x6D7280、0x6D72E0、0x6D7340）读取 param 的初值和成长率、实例等级及 awake_param 对应加成。结果为初值 + 截断到整数的 `float32(float32(lv - 1) * float32(rate))` + 觉醒加成。最大值不参与客户端计算。

按用户确认的现服规则，保留现有初值，包括 196 名仍使用 100/100/100 的武将。等级上限大于 1 且至少一项上下限不同的武将，模板成长率 1 按对应属性的差值除以等级上限减一计算。单精度乘回后若少一点，上调到相邻的较大单精度数。非 1 配置优先。显式填写 1 与模板值无法区分。三项上下限都相同的武将沿用原配置。此规则不证明原服初值或成长率。

校准用于新武将、库存、编队、强化、图鉴、进化预览和 CharaParameter。共享资料、敌方参数和玩家原有存档不批量改写。正式服只读预检在 7547 名中命中 806 名，2418 个满级端点全部相符。

模拟器 6.3.0 桥接包在隔离服银钥匙 63301 单人战，依次编入 5176、604、501、5357、5345，等级 100、85、90、100、100。校准前生命 2670，校准后 13272，等于满级生命 12772 加各 100 的现有加成。后一次按满级累计经验配档。证据见本地 artifacts/duo19 下 B71now、B72board 和 server72d.log。
