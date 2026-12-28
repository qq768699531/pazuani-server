# Android 6.3.0 武将库存和进化素材

## 客户端和存档

- 只读核对 6.3.0 的 `INetReqCharaSell`、`CharaSellResponse`（dump.cs 第 72025 行附近）、`MyPageCharaSell` 的选择与回包处理。出售提交序列化的 `chara_list`，每份按武将 ID 和序号定位。响应的 `ryo`、`anitama` 是本批所得，`new_ryo`、`new_anitama` 为到账余额。両暂按项目配置 `em_money`，あに玉按[觉醒出售规则](AWAKENED_SALE.md)逐名计价。
- `MyPageCharaStorageRoom` 第 318–339、573–586 行和 dump.cs 第 66326、66358、66386 行附近分别对应选择、存放、取回。存放与出售按 `chara_id`、`serial_no` 读取，取回同时核对客户端传入的 `uid`。保留原拼写 `request_return_chara_wating_room`。主页持有上限取玩家当前扩容值，待机室上限 100 沿用项目规则，未找到原服上限的可靠资料。
- 存放、取回和出售在同一玩家写事务内校验存档、位置、重复实例和容量，再整批写入。已编队及初始武将不能存放或出售，收藏或已加护武将不能出售。消耗最后一份后保留图鉴发现记录。保护条件是项目防误操作规则。

## 普通合战和曜日素材

[官方问答](https://www.racjin.co.jp/pazani/help/c.html)说明合战获得进化素材及不同属性的获取方式。[法米通评测](https://app.famitsu.com/20130213_128457/)和[已核对的 FC2 资料](FC2.md)用于确认满级进化和素材名称。具体配方见[养成](GROWTH_LIVE.md)，获得途径见[普通合战](NORMAL_CAMPAIGN.md)和[掉落](BATTLE_DROPS.md)。

在 Android 6.3.0 的 `UICommonCharaListIconItem_methods.txt` 第 561 行起，客户端以图标号拼接 `item_编号`。逐项读取 `Assets/GameObject/UI_icon_item.prefab` 中的 `outer` 坐标并对照 `Assets/Texture2D/UI_icon_item.png`。每组八个图标的顺序相同。紫色的 29 和黄色的 37 分别位于 (1592, 320) 和 (638, 320)，最后两个黄色图标 43、44 位于 (1910, 214) 和 (1804, 214)。名称按仓库留存的 [FC2 配方](../src/game/character_sources.json)与图形比对。这次未能直接打开 [FC2 原页](https://puzani.wiki.fc2.com/wiki/武将No.001～060)，已有资料中 013–015 和 017–019 分别列出聖、魔七种名称。每组第三个图标为树形，不在这六个配方中。

| 属性 | [官方问答列出的星期](https://www.racjin.co.jp/pazani/help/c.html) | 丸薬、枝、般若仮面、家紋、魂、印籠、神酒的图标号 | 项目素材编号 | 项目分类 |
| --- | --- | --- | --- | --- |
| 炎 | 二 | 5、6、8、9、10、11、12 | 1001–1007 | 1 |
| 嵐 | 四 | 13、14、16、17、18、19、20 | 1011–1017 | 2 |
| 氷 | 三 | 21、22、24、25、26、27、28 | 1021–1027 | 3 |
| 魔 | 一 | 29、30、32、33、34、35、36 | 1031–1037 | 4 |
| 聖 | 五 | 37、38、40、41、42、43、44 | 1041–1047 | 5 |

新库初始化写入[35 个素材定义](../src/database/evolution_materials.py)。图标与业务编号分别维护。星期与属性有官方说明，编号、分类、每份卖价 1 两和 0 魂玉为项目推定。未补写旧库，启动时不会恢复运营者已删除的定义。[商城测试](../tests/test_shop_live.py)用签名请求核对十四个新增素材的名称和图标，再兑换魔の家紋与聖の魂，验证入库后的编号、分类和显示。

## 验收

[库存请求测试](../tests/test_stock_live.py)覆盖存取、满仓、批次回滚、出售和并发。[合战到强化](../tests/test_campaign_inventory.py)核对普通战掉落被消耗后，持有和发现两个标记分别变化。

## 收藏副本存取

6.3.0 MyPageCharaStorageRoom 的发送和取回均检查 2017（0x5640F0、0x564754）。原包允许选中已收藏武将存入。隔离实测 chara_id 21、serial_no 1，发送只传这两项，取回再携带待机所返回的 uid。两次都会刷新库存，拠点数量 7 → 6 → 7，10900 両不变，取回后星标仍在。签名回归再验证卖却仍被 2017 拦截。
