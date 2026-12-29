# 商店、抽取与首领捕获

本页记录 Android 6.3.0 的请求与服务端采用的项目规则。数值、概率和未确认的文案均按本次允许推断的范围处理。无自动充值、免费代付或开服赠券。

## 商店和使用道具

### 战败时的复活药询价

6.3.0 的 GameGameOver.Update（0x537ACC–0x537AD8）用 -1 构造 INetReqShopItem。initWindow 在 0x5374CC–0x537508 无条件读取 shop_items[0].price，然后在 0x537588–0x537590 查询 REVIVAL（道具 1）持有数。battle_msg.txt 的「不屈の薬」价格与持有数是两段独立文案。即使只想放弃，空数组也会令 List.get_Item 越界，界面停在暗幕。

原服资料和问卷未核实售价。现服按用户指定显示 100，仅对已扣士气且尚保有 normal.battle 的本人、item_id=-1 的询价返回价格。无商品编号，不开通下单、扣款或复活。MyPageShopItemDataTask 在 0x68C740 也用 -1，请求本身不能唯一识别界面。普通主页商品列表保持为空。原包没有独立放弃请求，未结算的战斗记录可能继续存在，故价格不能用作购买凭据。

PazuB 桥接包、隔离 MySQL 8。修复前 63302 末波战败，request_shop_item 返回 200 后 GameGameOver.initWindow 持续抛 ArgumentOutOfRangeException。修复后用 Lv1 弁丸在同关首波战败，显示 100 モバコイン、持有 0。选择「購入しない」→「はい」后回到本阵，士气 80 → 45，钱包仍为 1000 両，经验、库存和通关计数不变。菜单及「よろず屋」能打开，商品列表为空。见 artifacts/duo19 下 B74lost、B75die、B75decline、B75out、B75items 和 server75d.log。拒绝下单由签名测试验证，未在模拟器发起购买。

### 商品与库存

- `MyPageShopItemDataTask.SetShopData`（0x68C76C）及 `MyPageShopBuyItem.InitItemPanel`（0x5F9860）读取商品列表。普通商店、福袋列表返回空集合，未知福袋详情报错。物品、Unity、抽取和阶梯的七条收费订单线路缺少可信验单服务，保持关闭。不能用任意字符串换取道具、武将或货币。
- `INetReqUseItem`（0x6A22FC）默认数量 1，0x69A73C 写出 `item_id` 和 `num`。使用前核实存档持有的使用类型和数量。道具 0 恢复士气至自然上限，11 每份补 1 斗志，12 补满斗志。已满、超量和库存不足回滚。
- `MyPageShopWaitingRoomEx.Update`（0x5FC17C、0x5FC6DC）传库存道具和选定数量，`MyPageShopAddEvoItemMax.Update`（0x5F8370）使用 37。按 `mypage_msg.txt` 187、191、213，道具 2 每个扩 5 个武将位置，37 每次扩 1 个进化素材位置。初始 100、99，上限 1200、999，沿用项目配置。扩容和扣减同一事务。
- 道具使用类型来自 `dump.cs` 的 `UserItemType` 与 `ItemIconType`，名称与说明据 `mypage_msg.txt` 176、187、191、210–213、290–298、467–485、920 等条拟定。图标核对 `UI_icon_item.prefab` 和同名图集，包括铜钥匙 180 与神符 140。幻玉 18、19 对应的券图 61、62 在图集中缺失，暂用 195、196，素材扩容 37 暂用 47。玩家记录可参照[强敌幻玉](https://note.com/4ramak1/n/n3738307aaa79)和[铜钥匙](https://note.com/4ramak1/n/nafc99a29647f)。
- [魂玉交换](EXCHANGE_ANITAMA.md)按服务端商品号查价和发货，不接受请求自定的奖品。

## 抽取请求和新库配置

对照 `MyPageGachaTop.EGachaId` 与 `GACHA_TYPE`。两组枚举不能混用。下表中的名单为项目配置，初始化等权，管理后台可改。正式启动仅对首次创建且无版本、权重、已启用配置或自定义首领报价的池写入，经后台相同的事务检查启用。角色缺失或星级冲突会跳过整池。抽取时复查开放时间、可用定义和持有量，旧凭据优先重放。

| 请求 | 参数和消耗 | 首次启动 |
| --- | --- | --- |
| `request_friend_gacha` | 1，友情点或每日免费 | [友情五人](FRIEND_DRAW_LIVE.md) |
| 同上 | 3、5，`use_item=1`，使用道具 3、4，发 1、10 人 | 稀有 14 人 |
| 同上 | 28、30，`use_item=1`，使用道具 24、29，发 3、10 人 | 各用稀有候选 |
| `request_campaign_gacha` | 16、17、24 分别用 14、15、22 | 金卷 142、149、156、163、179，银卷 152、175、474，黑卷 4、8、12、16、20 |
| 同上 | 25 神符，33 限定友情，32 共用箱抽、幻玉、强敌幻玉面板 | 名单由管理员开放，共用面板互斥 |
| `request_stepup_gacha` | 选定组，`isUseItem=true`，`select_stepup=true`，消耗道具 3 | 第一组采用稀有候选。每组三次中第三次按该池最高稀有度及权重抽取 |

战国单券按 `SengokuGacha.GetCommunicaParam`（0x58CD80）发 `num=1`，按 `mypage_msg.txt` 305–312 给三人。十连按项目规则给十人。阶梯按 `StepUpGacha.GetCommunicaParam`（0x589528–0x589574）及 `NetworkManager.RequestBilllStepUpGacha`（0x6D0BAC–0x6D0E34）校验选择与实际组编号。箱抽不放回，开启后可重置。稀有名单详见 [GUIDE_POOLS](../src/game/gacha.py)。真实支付抽取不开放。

## 捕获

Android 6.3.0 的 MyPageResult 第 952–970 行读取捕获与免费标记。INetReqBossGachaParam 第 26–34 行只发关卡、目标两项业务参数，MyPageBossGet 第 1179–1201 行读报价并构造请求。NetworkManager.RequestBillBossGacha 第 1345–1364 行写入整数 `chara_id`、`chara_lv`、`area_id`，不附加抽取请求键。MyPageBossGet 第 1326–1330、1726–1737 行区分是否命中总大将并读取首获标记和实际武将。

[普通合战捕获回归](../tests/test_challenge_live.py) 在隔离存档预置前一关通关记录，再从 2026、2056、2061 各自的预览、出战、士气扣除和结算取得资格。只固定抽选结果，核对新服四人等权名单、错误等级拒绝、命中与未命中时的库存等级和经验、无请求键重发不增卡、再次进入同关不再标记免费。163 在本用例是未命中目标时抽得的武将，不代表新增 163 的捕获关。

[官网合战说明](https://www.racjin.co.jp/pazani/help/c.html)明确总大将首次抽取免费，之后收费。客户端 `mypage_msg.txt` 487–490 有对应提示。计次范围未明确，暂按玩家和目标分开记录。新库将主线 142、149、156、163 加入目标名单。参数页和下单要求本次合战产生了匹配的捕获资格，直接抽还核实关卡和等级。每份资格只能结算一次，换战后旧订单失效，已领取订单仍可重放。

沿用项目首领专用的不扣款订单约定，后续报价 120、面板库存参数 0。该报价及目标权重无原服确认。此订单只适用于已核实的首领池和对应目标，不能用于任何其他商品。后台自定义的非主线首领沿用原报价和开关。

## 编号与属性证据

图鉴以项目截图和增量索引为先，参见[信长原图](https://app.famitsu.com/wp-content/uploads/2013/02/04_21.jpg)、[进化攻略](https://app.famitsu.com/20130305_136113/)和[早期介绍](https://app.famitsu.com/20130213_128457/)。无截图的条目采用 `character_sources.json` 的 FC2 正文号与已比对模型。模型 121–185、226–247 对应图鉴 121–207，这组互占编号同步校正图鉴字段与名称。模型 143 采用 No.123 甲斐の虎・武田信玄，162 采用 No.142 吉法師，旧模板分别写作「飯富」「信長」。未将全组作为可抽名单。

只对抽取所需条目及上述两处订正补充属性、费用和独立技能槽。159 的费用 14 和月煌斬、163 的等级上限 65 采用卡片报告。151、159、168、185 的缺失上限按现有成长推算和同星级样本的倍率中位数补齐。已核对数据以来源文件为准，估算值不能视作原服实测。

隔离签名验收见 [商店](../tests/test_shop_live.py)、[首服及捕获](../tests/test_friend_draw_live.py)、[交换](../tests/test_exchange_anitama.py) 和 [订单](../tests/test_mobage_bank.py)。
